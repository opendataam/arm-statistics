"""Crawl the publication catalog of armstat.am ("Publications" section).

Sources crawled (for each site language am/ru/en):

* ``?nid=82``                       — publications by year (list of years)
* ``?nid=82&year=YYYY``             — publication list for a year (id, title, publish date)
* ``?nid=82&id=N``                  — publication page with the table of downloadable files
* ``?nid=80&ptid=T&year=0``         — publication list by type (all years)
* ``?nid=81&pthid=CODE&year=``      — publication list by theme (all years)

Population census results published only in the census section of the site (``CENSUS_RESULTS``):

* ``?nid=22`` / ``?nid=187`` / ``?nid=944`` — the volumes of the 2001 / 2011 / 2022 census
* ``?nid=N``                        — a volume (marz, Yerevan, whole country): a list of file links

Each volume becomes a publication with ``pub_id = CENSUS_PUB_ID_BASE + N`` and each file link an
item; the Armenian page is the base, the labels of the Russian and English pages (when they link
the same files) are matched to it by the order of the links.

Output (JSON Lines in ``data/catalog``):

* ``publications.jsonl``   — one record per publication with titles in hy/ru/en
* ``items.jsonl``          — rows of the publication content table (sections/chapters)
* ``resources.jsonl``      — links to files: one record per (item, language column, link)
* ``types.jsonl`` / ``themes.jsonl`` / ``publication_themes.jsonl`` — classifications
"""

from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

from selectolax.lexbor import LexborHTMLParser as HTMLParser
from tqdm import tqdm

from .config import (
    BASE_URL,
    CENSUS_IN_CATALOG,
    CENSUS_PUB_ID_BASE,
    CENSUS_RESULTS,
    PUBLICATIONS_BY_THEME_NID,
    PUBLICATIONS_BY_TYPE_NID,
    PUBLICATIONS_BY_YEAR_NID,
    SITE_LANGS,
    TABLE_LANG_ORDER,
    Paths,
)
from .extract.textfix import fix_homoglyphs
from .http import Http

log = logging.getLogger(__name__)

ICON_FORMATS = {
    "pdf.gif": "pdf",
    "word.gif": "word",
    "doc.gif": "word",
    "excel.gif": "excel",
    "xls.gif": "excel",
    "zip.gif": "archive",
    "rar.gif": "archive",
    "ppt.gif": "powerpoint",
}


def page_url(site_lang: str, **params: object) -> str:
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return f"{BASE_URL}/{site_lang}/?{query}"


def _clean(text: str | None) -> str:
    """Collapse whitespace and fix mixed Latin/Cyrillic look-alike letters."""
    if text is None:
        return ""
    return fix_homoglyphs(re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()) or ""


def _content(html: str) -> str:
    """Return only the main content block of a page (skips the huge navigation tree)."""
    start = html.find("<!-- Content -->")
    end = html.find('<div id="footer">')
    if start == -1:
        return html
    return html[start : end if end != -1 else None]


# ----------------------------------------------------------------------------- parsers


def parse_years(html: str) -> list[int]:
    content = _content(html)
    years = {int(y) for y in re.findall(r"nid=82&amp;year=(\d{4})", content)}
    years |= {int(y) for y in re.findall(r"<li[^>]*><b>(\d{4})</b></li>", content)}
    return sorted(years)


_LISTING_RE = re.compile(
    r'<h4[^>]*>\s*<a href="\./\?nid=(\d+)&amp;id=(\d+)"[^>]*>(.*?)</a>\s*</h4>\s*<div[^>]*>(.*?)</div>',
    re.S,
)


def parse_listing(html: str) -> list[dict]:
    """Parse a list of publications (year, type or theme listing)."""
    out = []
    for _nid, pub_id, title, published in _LISTING_RE.findall(_content(html)):
        title = _clean(HTMLParser(f"<p>{title}</p>").text())
        out.append({"pub_id": int(pub_id), "title": title, "published_raw": _clean(published)})
    return out


def parse_en_date(text: str) -> str | None:
    """'published: 05 November 2026' -> '2026-11-05'."""
    m = re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", text)
    if not m:
        return None
    try:
        return datetime.strptime(" ".join(m.groups()), "%d %B %Y").date().isoformat()
    except ValueError:
        return None


def parse_select_options(html: str, name: str) -> list[tuple[str, str]]:
    tree = HTMLParser(_content(html))
    sel = tree.css_first(f'select[name="{name}"]')
    if sel is None:
        return []
    out = []
    for opt in sel.css("option"):
        value = opt.attributes.get("value") or ""
        if value in ("", "0"):
            continue
        out.append((value, _clean(opt.text())))
    return out


def parse_publication(html: str, page_url_: str) -> dict:
    """Parse a publication page: title and its table of contents with file links."""
    tree = HTMLParser(_content(html))
    h2 = tree.css_first("h2.black") or tree.css_first("h2")
    title = _clean(h2.text()) if h2 else ""
    rows = []
    table = tree.css_first("table.articles")
    if table is not None:
        for tr in table.css("tr"):
            if tr.css_first("th") is not None:
                continue  # language header row
            tds = tr.css("td")
            if not tds:
                continue
            label = _clean(tds[0].text())
            cells = []
            for lang, td in zip(TABLE_LANG_ORDER, tds[1:4], strict=False):
                for a in td.css("a"):
                    href = a.attributes.get("href")
                    if not href:
                        continue
                    img = a.css_first("img")
                    icon = Path(img.attributes.get("src") or "").name if img else ""
                    cells.append(
                        {
                            "lang": lang,
                            "url": urljoin(page_url_, href.strip()),
                            "icon": icon,
                            "icon_format": ICON_FORMATS.get(icon.lower()),
                        }
                    )
            rows.append({"label": label, "links": cells})
    return {"title": title, "rows": rows}


# ----------------------------------------------------------------------------- census section parsers

# File formats of links on census pages (they have no format icons): by the file extension.
EXTENSION_FORMATS = {
    "pdf": "pdf", "doc": "word", "docx": "word", "rtf": "word", "xls": "excel", "xlsx": "excel",
    "zip": "archive", "rar": "archive", "7z": "archive", "ppt": "powerpoint", "pptx": "powerpoint",
}
_CENSUS_WORD = re.compile(r"census|перепис|մարդահամար", re.I)
_CENSUS_SECTION = re.compile(
    r"^(?:աղյուսակ|բաժին|table|chapter|таблица|часть|глава|раздел)?\s*(\d+(?:\.\d+)*(?:-\d+)?)\.?(?:\s|$)", re.I)


def census_pub_id(nid: int) -> int:
    """Publication id of a census section page: far above the ids of the publications catalog."""
    return CENSUS_PUB_ID_BASE + nid


def _without_breadcrumb(html: str) -> tuple[HTMLParser, str]:
    """Parse the content block; return it without the breadcrumb and the breadcrumb's last link."""
    tree = HTMLParser(_content(html))
    last = ""
    for crumbs in tree.css("div#centers"):
        links = crumbs.css("a")
        if links:
            last = _clean(links[-1].text(separator=" "))
        crumbs.decompose()
    return tree, last


def parse_census_index(html: str, index_nid: int) -> dict:
    """A census results page: the pages of its volumes (``?nid=N``, also from image maps) in site
    order, and the publications of the catalog it links to (``?nid=82&id=N``)."""
    tree, _ = _without_breadcrumb(html)
    pages: list[int] = []
    catalog: list[int] = []
    for node in tree.css("[href]"):
        if node.tag not in ("a", "area"):
            continue
        query = parse_qs(urlparse((node.attributes.get("href") or "").strip()).query)
        nids = [int(v) for v in query.get("nid", []) if v.isdigit()]
        if not nids:
            continue
        nid = nids[0]
        if nid == PUBLICATIONS_BY_YEAR_NID:
            ids = [int(v) for v in query.get("id", []) if v.isdigit()]
            catalog += [i for i in ids if i not in catalog]
        elif nid != index_nid and nid not in pages:
            pages.append(nid)
    return {"pages": pages, "catalog": catalog}


def parse_census_page(html: str, page_url_: str) -> dict:
    """A census volume page: heading, the last breadcrumb link and the file links in site order."""
    tree, crumb = _without_breadcrumb(html)
    h1 = tree.css_first("h1")
    links = []
    for a in tree.css("a"):
        href = (a.attributes.get("href") or "").strip()
        url = urljoin(page_url_, href)
        ext = Path(urlparse(url).path).suffix.lower().lstrip(".")
        label = _clean(a.text(separator=" "))
        if ext in EXTENSION_FORMATS and label:  # the English 2001 pages have empty duplicate links
            links.append({"label": label, "url": url, "format": EXTENSION_FORMATS[ext]})
    return {"title": _clean(h1.text(separator=" ")) if h1 else "", "breadcrumb": crumb, "links": links}


def align_links(base: list[dict], other: list[dict]) -> list[int | None]:
    """For each link of ``base``, the index of the same link on another language version of the page
    (matched by the sequence of URLs; the versions may lack or merge some links)."""
    out: list[int | None] = [None] * len(base)
    sm = SequenceMatcher(None, [x["url"] for x in base], [x["url"] for x in other], autojunk=False)
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            out[a + k] = b + k
    return out


def census_section_code(label: str) -> str | None:
    """'Աղյուսակ 5.2-1 Բնակչությունն ...' -> '5.2-1', 'ԲԱԺԻՆ 5. ...' -> '5', 'Բովանդակություն' -> None."""
    m = _CENSUS_SECTION.match(label or "")
    return m.group(1) if m else None


def census_title(results: str, page: str) -> str:
    """Title of a volume: the results title with the page heading ("... (Figures of marz of Lori)"),
    or the page heading alone when it already names the census."""
    if not page or not results:
        return page or results
    if _CENSUS_WORD.search(page):
        return page
    return f"{results} ({page})"


# ----------------------------------------------------------------------------- crawler


class CatalogCrawler:
    def __init__(self, paths: Paths, http: Http, workers: int = 4, refresh: bool = False):
        self.paths = paths
        self.http = http
        self.workers = workers
        self.refresh = refresh

    def _fetch(self, site_lang: str, cache_name: str, refresh: bool | None = None, **params) -> str:
        url = page_url(site_lang, **params)
        cache = self.paths.raw_html / site_lang / f"{cache_name}.html"
        return self.http.get_text_cached(url, cache, refresh=self.refresh if refresh is None else refresh)

    # Listing pages change when new publications appear, so they are always re-fetched
    # unless explicitly disabled; publication pages are cached (they rarely change).
    def crawl(self, refresh_listings: bool = True, limit: int | None = None) -> dict:
        nid = PUBLICATIONS_BY_YEAR_NID
        root = self._fetch("en", f"nid{nid}", refresh=refresh_listings, nid=nid)
        years = parse_years(root)
        log.info("years: %s..%s (%d)", years[0], years[-1], len(years))

        publications: dict[int, dict] = {}
        jobs = [(sl, y) for y in years for sl in SITE_LANGS]
        with ThreadPoolExecutor(self.workers) as ex:
            futs = {
                ex.submit(self._fetch, sl, f"nid{nid}_year{y}", refresh_listings, nid=nid, year=y): (sl, y)
                for sl, y in jobs
            }
            for fut in tqdm(as_completed(futs), total=len(futs), desc="year listings"):
                sl, y = futs[fut]
                lang = SITE_LANGS[sl]
                for order, rec in enumerate(parse_listing(fut.result())):
                    pub = publications.setdefault(rec["pub_id"], {"pub_id": rec["pub_id"], "year": y})
                    pub[f"title_{lang}"] = rec["title"]
                    pub[f"published_raw_{lang}"] = rec["published_raw"]
                    if lang == "en":
                        pub["published_date"] = parse_en_date(rec["published_raw"])
                        pub["listing_order"] = order

        types, pub_type = self._crawl_types(refresh_listings)
        themes, pub_themes = self._crawl_themes(refresh_listings)

        # publications that appear only in type/theme listings (not in the by-year list)
        for pid in set(pub_type) | {p for p, _ in pub_themes}:
            publications.setdefault(pid, {"pub_id": pid, "year": None, "not_in_year_listing": True})
        for pid, pub in publications.items():
            pub["type_id"] = pub_type.get(pid)

        pub_ids = sorted(publications)
        if limit:
            pub_ids = pub_ids[-limit:]
        items, resources = self._crawl_publication_pages(publications, pub_ids)

        too_high = [p for p in publications if p >= CENSUS_PUB_ID_BASE]
        if too_high:
            raise RuntimeError(f"catalog ids {too_high[:5]} reach CENSUS_PUB_ID_BASE: raise it in config.py")
        census, census_items, census_resources = self._crawl_census(refresh_listings)
        publications.update(census)
        items += census_items
        resources += census_resources

        out = self.paths.catalog
        out.mkdir(parents=True, exist_ok=True)
        _write_jsonl(out / "publications.jsonl", [publications[p] for p in sorted(publications)])
        _write_jsonl(out / "items.jsonl", items)
        _write_jsonl(out / "resources.jsonl", resources)
        _write_jsonl(out / "types.jsonl", types)
        _write_jsonl(out / "themes.jsonl", themes)
        _write_jsonl(
            out / "publication_themes.jsonl",
            [{"pub_id": p, "theme_code": t} for p, t in sorted(pub_themes)],
        )
        stats = {
            "years": len(years),
            "publications": len(publications),
            "census_publications": len(census),
            "items": len(items),
            "resources": len(resources),
            "unique_urls": len({r["url"] for r in resources}),
        }
        log.info("catalog: %s", stats)
        return stats

    def _crawl_types(self, refresh: bool) -> tuple[list[dict], dict[int, int]]:
        nid = PUBLICATIONS_BY_TYPE_NID
        names: dict[str, dict] = {}
        for sl, lang in SITE_LANGS.items():
            html = self._fetch(sl, f"nid{nid}", refresh, nid=nid)
            for value, label in parse_select_options(html, "ptid"):
                names.setdefault(value, {"type_id": int(value)})[f"name_{lang}"] = label
        pub_type: dict[int, int] = {}
        for value in names:
            html = self._fetch("en", f"nid{nid}_ptid{value}", refresh, nid=nid, ptid=value, year=0)
            for rec in parse_listing(html):
                pub_type[rec["pub_id"]] = int(value)
        return sorted(names.values(), key=lambda r: r["type_id"]), pub_type

    def _crawl_themes(self, refresh: bool) -> tuple[list[dict], set[tuple[int, str]]]:
        nid = PUBLICATIONS_BY_THEME_NID
        names: dict[str, dict] = {}
        for sl, lang in SITE_LANGS.items():
            html = self._fetch(sl, f"nid{nid}", refresh, nid=nid)
            for value, label in parse_select_options(html, "pthid"):
                names.setdefault(value, {"theme_code": value})[f"name_{lang}"] = label
        pairs: set[tuple[int, str]] = set()
        for code in names:
            html = self._fetch("en", f"nid{nid}_pthid_{code}", refresh, nid=nid, pthid=code, year="")
            for rec in parse_listing(html):
                pairs.add((rec["pub_id"], code))
        return sorted(names.values(), key=lambda r: r["theme_code"]), pairs

    def _crawl_publication_pages(self, publications: dict[int, dict], pub_ids: list[int]):
        nid = PUBLICATIONS_BY_YEAR_NID
        jobs = [(sl, pid) for pid in pub_ids for sl in SITE_LANGS]
        pages: dict[tuple[int, str], dict] = {}
        with ThreadPoolExecutor(self.workers) as ex:
            futs = {}
            for sl, pid in jobs:
                url = page_url(sl, nid=nid, id=pid)
                futs[ex.submit(self._fetch, sl, f"pub/{pid}", None, nid=nid, id=pid)] = (sl, pid, url)
            for fut in tqdm(as_completed(futs), total=len(futs), desc="publication pages"):
                sl, pid, url = futs[fut]
                try:
                    pages[(pid, SITE_LANGS[sl])] = parse_publication(fut.result(), url)
                except Exception as exc:  # keep going; the failure is logged and visible in stats
                    log.error("publication %s/%s failed: %s", sl, pid, exc)

        items: list[dict] = []
        resources: list[dict] = []
        for pid in pub_ids:
            pub = publications[pid]
            variants = {lang: pages.get((pid, lang)) for lang in SITE_LANGS.values()}
            for lang, page in variants.items():
                if page and page["title"]:
                    pub[f"page_title_{lang}"] = page["title"]
            # The file table is identical for all site languages; only row labels are translated.
            base = variants.get("en") or variants.get("ru") or variants.get("hy")
            if base is None:
                pub["page_missing"] = True
                continue
            for idx, row in enumerate(base["rows"]):
                item = {"pub_id": pid, "item_no": idx + 1}
                for lang, page in variants.items():
                    if page and idx < len(page["rows"]):
                        item[f"label_{lang}"] = page["rows"][idx]["label"]
                items.append(item)
                for link_no, link in enumerate(row["links"]):
                    resources.append(
                        {
                            "pub_id": pid,
                            "item_no": idx + 1,
                            "link_no": link_no + 1,
                            "lang": link["lang"],
                            "url": link["url"],
                            "icon": link["icon"],
                            "icon_format": link["icon_format"],
                        }
                    )
        return items, resources

    def _crawl_census(self, refresh: bool) -> tuple[dict[int, dict], list[dict], list[dict]]:
        """Census results volumes of the census section (``CENSUS_RESULTS``) as publications.

        The results pages that list the volumes are re-fetched like the catalog listings; the volume
        pages are cached like publication pages (``--refresh`` re-fetches them)."""
        site_lang = {lang: sl for sl, lang in SITE_LANGS.items()}
        pages: dict[tuple[int, str], dict] = {}
        volumes: dict[int, int] = {}  # page nid -> census year
        for year, (index_nid, _title_nid) in CENSUS_RESULTS.items():
            for sl, lang in SITE_LANGS.items():
                html = self._fetch(sl, f"census/nid{index_nid}", refresh, nid=index_nid)
                pages[(index_nid, lang)] = parse_census_page(html, page_url(sl, nid=index_nid))
                if lang != "hy":
                    continue
                listing = parse_census_index(html, index_nid)
                for pid in listing["catalog"]:
                    log.info("census %d: links to catalog publication %d", year, pid)
                for nid in listing["pages"]:
                    if nid in CENSUS_IN_CATALOG:
                        log.info("census %d: nid=%d is catalog publication %d, skipped", year, nid,
                                 CENSUS_IN_CATALOG[nid])
                    else:
                        volumes.setdefault(nid, year)

        with ThreadPoolExecutor(self.workers) as ex:
            futs = {}
            for nid in volumes:
                for sl, lang in SITE_LANGS.items():
                    fut = ex.submit(self._fetch, sl, f"census/nid{nid}", None, nid=nid)
                    futs[fut] = (nid, lang, page_url(sl, nid=nid))
            for fut in tqdm(as_completed(futs), total=len(futs), desc="census pages"):
                nid, lang, url = futs[fut]
                try:
                    pages[(nid, lang)] = parse_census_page(fut.result(), url)
                except Exception as exc:  # keep going, like publication pages
                    log.error("census page %s/%s failed: %s", lang, nid, exc)

        # "The Results of 2011 Population Census of RA": the last breadcrumb link of the results page
        results = {(year, lang): (pages.get((title_nid, lang)) or {}).get("breadcrumb", "")
                   for year, (_index_nid, title_nid) in CENSUS_RESULTS.items() for lang in SITE_LANGS.values()}

        publications: dict[int, dict] = {}
        items: list[dict] = []
        resources: list[dict] = []
        for nid, year in sorted(volumes.items()):
            pid = census_pub_id(nid)
            pub = {"pub_id": pid, "year": None, "not_in_year_listing": True, "census_year": year, "census_nid": nid}
            publications[pid] = pub
            variants = {lang: pages.get((nid, lang)) for lang in SITE_LANGS.values()}
            for lang, page in variants.items():
                pub[f"url_{lang}"] = page_url(site_lang[lang], nid=nid)
                if page and page["title"]:
                    pub[f"page_title_{lang}"] = page["title"]
                    pub[f"title_{lang}"] = census_title(results[(year, lang)], page["title"])
            if not any(variants.values()):
                pub["page_missing"] = True
                continue
            # The Armenian page is the base; the 2011 and 2022 volumes exist only in Armenian.
            base_lang = next((lang for lang in TABLE_LANG_ORDER if variants[lang] and variants[lang]["links"]), None)
            if base_lang is None:
                log.warning("census page nid=%d has no file links", nid)
                continue
            base = variants[base_lang]["links"]
            others = {lang: (page["links"], align_links(base, page["links"]))
                      for lang, page in variants.items() if page and lang != base_lang}
            for idx, link in enumerate(base):
                item = {"pub_id": pid, "item_no": idx + 1, f"label_{base_lang}": link["label"],
                        "section_code": census_section_code(link["label"])}
                linked = {base_lang: link}
                for lang, (links, pos) in others.items():
                    if pos[idx] is None:
                        continue
                    other = links[pos[idx]]
                    linked[lang] = other
                    # several sections sharing one file may be merged into one link on another
                    # version: a label with another section number belongs to another item
                    codes = {census_section_code(link["label"]), census_section_code(other["label"])}
                    if len(codes - {None}) < 2:
                        item[f"label_{lang}"] = other["label"]
                items.append(item)
                # one resource per language version of the page that links the file (as in the
                # language columns of a catalog publication)
                for link_no, lang in enumerate([x for x in TABLE_LANG_ORDER if x in linked], start=1):
                    resources.append({"pub_id": pid, "item_no": idx + 1, "link_no": link_no, "lang": lang,
                                      "url": linked[lang]["url"], "icon": None,
                                      "icon_format": linked[lang]["format"]})
        log.info("census: %d volumes, %d items, %d links", len(publications), len(items), len(resources))
        return publications, items, resources


def _write_jsonl(path: Path, records: list[dict]) -> None:
    tmp = path.with_suffix(".jsonl.part")
    with tmp.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    tmp.replace(path)


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
