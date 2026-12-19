"""Territorial reference of Armenia and matching of territory names.

``series/territories.toml`` lists the country, Yerevan and the 10 marzes, the 12 districts of
Yerevan, the 48 other cities, the 37 pre-reform regions (տարածաշրջան) and the 70 enlarged
communities with one code each. :class:`TerritoryIndex` turns the many spellings of a territory
found in the tables into its code::

    >>> idx = TerritoryIndex()
    >>> idx.resolve("ք.Արտաշատ (մարզկենտրոն)") == idx.resolve("ք. Արտաշատ") == "AM-AR.city.artashat"
    True

Rules (see :func:`parse_label`):

* footnote marks and bullets are dropped: ``[1]``, ``(2)``, ``*``, ``♦``, digits glued to the last
  word ("մարզ3"), numbers before the name ("1 2 9 Արագածոտն", "15 Անի");
* parenthesised notes are dropped ("(մարզկենտրոն)", "(marz centre)"), a note about rural
  settlements is kept as a flag;
* "որից՝", "այդ թվում՝", "including:" at the start or the end are dropped;
* the kind of territory comes from a marker: "ք." / "c." / "t." / "town" / "քաղաք" (city),
  "մարզ" / "marz" (marz), "համայնք" / "community" (community), "տարածաշրջան" / "district"
  (region or district of Yerevan), "վարչական շրջան" (district of Yerevan), "գ." (village: not in the
  reference);
* names match in the nominative and in the generated Armenian genitive (Աշտարակի, Ալավերդու,
  Ամասիայի), case-insensitively, hyphens and dots ignored;
* a bare name is resolved by a preference of types: by default marz before district, city,
  community and region ("Արարատ" is the marz); a table of cities passes ``hint="city"``. A
  ``within`` marz limits the candidates (rows under a marz heading);
* an enlarged community needs its marker ("Ախուրյանի համայնք") or ``hint="community"``: the
  tables of communities (census 2022, population bulletin) write the marker, while a bare
  "Ախուրյան", "Արաքս" or "Տաթև" in the bulletins is a river, a reservoir, a weather station, a
  village or the pre-reform region of that name. A bare name whose best match is a community is
  not resolved, even when a region shares it;
* the whole label must name the territory: a label that only starts with a name ("Արաքս 30
  ք.Ագարակից 2.5 կմ հարավ-արևելք", a row of the water monitoring tables) is not resolved.

The second half of the module is the territory layer: :func:`link_series_db` maps the dimension
values of a series database to territory codes (table ``territory_map``, view
``v_territory_values``) and :func:`build_territories` collects all linked values in
``data/territories.duckdb``. A row label of a bulletin that names a community is linked only when
some of its values are dated after the first enlarged communities were formed (24 November 2015):
before that a "համայնք" was one of the ~900 small pre-reform communities.
"""

from __future__ import annotations

import logging
import re
import tomllib
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path

import duckdb

from .config import REPO_ROOT, SQL_DIR, Paths

log = logging.getLogger(__name__)

TERRITORIES_FILE = REPO_ROOT / "series" / "territories.toml"

TYPES = ("country", "capital", "marz", "yerevan_district", "city", "community", "region")
AREAS = ("total", "urban", "rural")

TYPE_NAMES = {
    "country": ("Country", "Երկիր", "Страна"),
    "capital": ("Capital (marz-level city and community)", "Մայրաքաղաք", "Столица"),
    "marz": ("Marz", "Մարզ", "Марз"),
    "yerevan_district": ("Administrative district of Yerevan", "Երևանի վարչական շրջան",
                         "Административный район Еревана"),
    "city": ("City / town", "Քաղաք", "Город"),
    "community": ("Community (enlarged, after the reform)", "Համայնք (խոշորացված)", "Община (укрупнённая)"),
    "region": ("Region (pre-reform տարածաշրջան)", "Տարածաշրջան", "Район (до реформы)"),
}
AREA_NAMES = {
    "total": ("Total", "Ընդամենը", "Всего"),
    "urban": ("Urban (cities)", "Քաղաքային", "Городское"),
    "rural": ("Rural (villages)", "Գյուղական", "Сельское"),
}


@dataclass(frozen=True)
class Territory:
    code: str
    type: str
    name_hy: str
    name_ru: str
    name_en: str
    parent: str | None = None
    alt: tuple[str, ...] = ()
    iso: str | None = None
    center: bool = False
    region: str | None = None
    community: str | None = None

    @property
    def marz(self) -> str | None:
        """The marz (or Yerevan) the territory lies in; the marz itself for a marz."""
        if self.type in ("marz", "capital"):
            return self.code
        if self.type == "country":
            return None
        return self.parent


@lru_cache(maxsize=4)
def load_territories(path: Path = TERRITORIES_FILE) -> tuple[Territory, ...]:
    with path.open("rb") as f:
        data = tomllib.load(f)
    out = []
    for t in data["territories"]:
        out.append(Territory(code=t["code"], type=t["type"], name_hy=t["hy"], name_ru=t["ru"], name_en=t["en"],
                             parent=t.get("parent"), alt=tuple(t.get("alt", ())), iso=t.get("iso"),
                             center=bool(t.get("center", False)), region=t.get("region"),
                             community=t.get("community")))
    return tuple(out)


# --------------------------------------------------------------------------- names

_HY_RE = re.compile(r"[Ա-Ֆա-և]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_CYR_RE = re.compile(r"[А-Яа-яЁё]")

_FOOTNOTE_RE = re.compile(r"\[\s*\d+\s*\]|\(\s*\d+\s*\)|[¹²³⁴⁵⁶⁷⁸⁹⁰*•∗♦◆▪►]+")
_LEAD_NUM_RE = re.compile(r"^(?:[\d.,…)\-–—]+\s+)+")  # "1 2 9 Արագածոտն", "15 Անի": row numbers before the name
_HEAD_RE = re.compile(r"^(?:այդ\s+թվում|որից|including|of\s+which|в\s+том\s+числе|из\s+них)[\s՝:,`'’]*", re.I)
_GLUED_DIGITS_RE = re.compile(r"(?<=[^\W\d_])\d{1,2}(?=\s|$|[,:;)\]՝։])")  # "մարզ3", "Marz3"
_TRAILING_NUM_RE = re.compile(r"\s+\d{1,2}\s*$")
_PAREN_RE = re.compile(r"\(([^()]*)\)?")  # also an unclosed "(Մեղրու" at the end
_TAIL_RE = re.compile(r"[,;:՝։]*\s*(?:որից|այդ\s+թվում|including|в\s+том\s+числе|из\s+них)\s*[՝:։,]*\s*$", re.I)
_RURAL_NOTE_RE = re.compile(r"գյուղ|rural|сельск", re.I)

_CITY_PREFIX_RE = re.compile(r"^(?:ք\s*\.\s*ք\s*\.|ք\s*\.|ք(?=\s)|c\s*\.|t\s*\.|г\s*\.|town\s+of\s+|city\s+of\s+)\s*",
                             re.I)
_VILLAGE_PREFIX_RE = re.compile(r"^(?:գ\s*\.|v\s*\.|с\s*\.|village\s+of\s+)\s*", re.I)
_MARZ_PREFIX_RE = re.compile(r"^(?:марз|marz)\s+", re.I)
_SUFFIXES = (  # (regex on the lower-cased label, kind)
    (re.compile(r"\s+(?:վարչական\s+շրջան\w*|administrative\s+district)$"), "district"),
    (re.compile(r"\s+(?:քաղաքային\s+|գյուղական\s+)?համայնք\w*$|\s+(?:urban\s+|rural\s+)?community$|\s+общин\w*$"),
     "community"),
    (re.compile(r"\s+(?:տարածաշրջան\w*|district|район)$"), "region"),
    (re.compile(r"\s+(?:մարզ\w*|marz|region|марз|область)$"), "marz"),
    (re.compile(r"\s+(?:քաղաք\w*|town|city|город)$"), "city"),
)

# allowed types of a marker, best first
KIND_TYPES = {
    "city": ("capital", "city"),
    "community": ("capital", "community", "yerevan_district"),  # before 2009 Yerevan districts were communities
    "region": ("region", "yerevan_district"),  # "district" in English is both
    "marz": ("capital", "marz"),
    "district": ("yerevan_district",),
}
DEFAULT_ORDER = ("country", "capital", "marz", "yerevan_district", "city", "community", "region")
HINT_ORDER = {
    None: DEFAULT_ORDER,
    "marz": DEFAULT_ORDER,
    "city": ("country", "capital", "city", "marz", "yerevan_district", "community", "region"),
    "community": ("country", "capital", "community", "marz", "yerevan_district", "city", "region"),
    "region": ("country", "capital", "marz", "region", "yerevan_district", "city", "community"),
    "yerevan_district": ("country", "capital", "yerevan_district", "marz", "city", "community", "region"),
}


def name_key(text: str) -> str:
    """Comparison key of a name: lower case, "եւ" = "և" (also "ԵՎ" of upper-case labels: ԵՐԵՎԱՆ),
    no hyphens, dots or quotes."""
    t = unicodedata.normalize("NFC", text).lower().replace("եւ", "և").replace("եվ", "և").replace("ё", "е")
    t = re.sub(r"[-‐‑–—_./,'’`\"«»]", " ", t)
    return " ".join(t.split())


def _genitives(word: str) -> set[str]:
    """Armenian genitive forms of the last word of a name (Աշտարակ -> Աշտարակի, Ալավերդի ->
    Ալավերդու / Ալավերդիի, Ամասիա -> Ամասիայի)."""
    if not _HY_RE.search(word):
        return set()
    w = word
    if w.endswith("ի"):
        return {w + "ի", w[:-1] + "ու"}
    if w.endswith(("ա", "ո", "է", "ե")):
        return {w + "յի", w + "ի"}
    return {w + "ի"}


def name_forms(name: str) -> set[str]:
    """A name and its Armenian genitive forms (the last word, also after a hyphen, is declined)."""
    forms = {name}
    m = re.match(r"^(.*?)([^\s\-]+)$", name)
    if m:
        forms |= {m.group(1) + g for g in _genitives(m.group(2))}
    return forms


@dataclass(frozen=True)
class ParsedLabel:
    key: str  # name key without markers
    kind: str | None  # city | marz | community | region | district | village | None
    rural: bool  # a note "(գյուղական բնակավայրեր)" / "(rural)"


@lru_cache(maxsize=200_000)
def parse_label(label: str) -> ParsedLabel:
    """Strip footnotes, notes and markers from a row label; see the module docstring."""
    t = unicodedata.normalize("NFC", label or "").replace(" ", " ")
    t = _FOOTNOTE_RE.sub(" ", t)
    rural = False
    for m in _PAREN_RE.finditer(t):
        if _RURAL_NOTE_RE.search(m.group(1) or ""):
            rural = True
    t = _PAREN_RE.sub(" ", t)
    t = _GLUED_DIGITS_RE.sub("", t)
    t = " ".join(t.split())
    t = _HEAD_RE.sub("", _LEAD_NUM_RE.sub("", t))
    t = _TAIL_RE.sub("", t)
    t = _TRAILING_NUM_RE.sub("", t).strip(" ,;:՝։-")
    low = t.lower()
    kind = None
    for rx, k in _SUFFIXES:
        m = rx.search(low)
        if m and m.start() > 0:
            kind, low = k, low[:m.start()]
            break
    if _VILLAGE_PREFIX_RE.match(low):
        return ParsedLabel(name_key(_VILLAGE_PREFIX_RE.sub("", low)), "village", rural)
    m = _CITY_PREFIX_RE.match(low)
    if m and m.end() < len(low):
        low = low[m.end():]
        kind = kind or "city"  # "t.Chambarak district": the suffix wins
    m = _MARZ_PREFIX_RE.match(low)
    if m:
        low, kind = low[m.end():], kind or "marz"
    return ParsedLabel(name_key(low), kind, rural)


def split_scripts(label: str) -> tuple[str, str]:
    """Armenian and Latin words of a bilingual label ("Աբովյան Abovyan")."""
    hy, en = [], []
    for tok in label.split():
        if _HY_RE.search(tok):
            hy.append(tok)
        elif _LATIN_RE.search(tok):
            en.append(tok)
        elif hy and not en:
            hy.append(tok)  # "ք." "(1)" between Armenian words
        else:
            en.append(tok)
    return " ".join(hy), " ".join(en)


# --------------------------------------------------------------------------- areas

_AREA_WORDS = {
    "urban": ("քաղաք", "քաղաքներ", "քաղաքային", "քաղաքներում", "քաղաքային բնակավայրեր", "քաղաքային բնակավայրերում",
              "քաղաքային համայնքներ", "urban", "urban settlements", "cities", "towns", "городское", "города",
              "городские поселения", "городское население"),
    "rural": ("գյուղ", "գյուղեր", "գյուղական", "գյուղերում", "գյուղական բնակավայրեր", "գյուղական բնակավայրերում",
              "գյուղական համայնքներ", "rural", "rural settlements", "villages", "сельское", "села",
              "сельские поселения", "сельское население"),
    "total": ("ընդամենը", "ընդամենը՝", "total", "всего", "итого", "-"),
}
_AREA_LOOKUP = {name_key(w): area for area, words in _AREA_WORDS.items() for w in words}
_AREA_PREFIX_RE = re.compile(r"^(?:այդ\s+թվում|որից|of\s+which|in\s+which|в\s+том\s+числе|из\s+них)[\s՝:,]*",
                             re.I)
_PART_RE = re.compile(r"^\s*[աբգդեզէը]\)\s*")
_UNIT_TAIL_RE = re.compile(r"\s+(?:միավոր|կմ|քառ\.?\s*մ|խոր\.?\s*մ|մլն\.?.*|հազ\.?.*|տոննա|դրամ|units?|km)\s*$", re.I)


def area_of(label: str | None) -> str | None:
    """'total' / 'urban' / 'rural' when the whole label names an area ("քաղաքային", "այդ թվում
    գյուղ", "rural settlements", "Ընդամենը"); None otherwise. Footnote marks are ignored; a label
    with a collision suffix ("քաղաք #2") is not an area."""
    if label is None:
        return None
    t = _FOOTNOTE_RE.sub(" ", unicodedata.normalize("NFC", label))
    if "#" in t:
        return None
    t = _PART_RE.sub("", t)
    t = re.sub(r"(?<=[ա-ֆ])[-­]\s*(?=[ա-ֆ])", "", t.lower())  # "գյու-ղական", "քաղա- քային"
    t = _GLUED_DIGITS_RE.sub("", t)
    t = _AREA_PREFIX_RE.sub("", " ".join(t.split()))
    t = _UNIT_TAIL_RE.sub("", t)
    hy, en = split_scripts(t)
    for part in (t, hy, en):
        if part and name_key(part) in _AREA_LOOKUP:
            return _AREA_LOOKUP[name_key(part)]
    return None


# --------------------------------------------------------------------------- index

class TerritoryIndex:
    """Lookup of territory codes by name, see the module docstring."""

    def __init__(self, territories: Iterable[Territory] | None = None) -> None:
        self.territories = tuple(territories) if territories is not None else load_territories()
        self.by_code = {t.code: t for t in self.territories}
        self.names: dict[str, list[Territory]] = {}
        for t in self.territories:
            for form in self.forms(t):
                lst = self.names.setdefault(name_key(form), [])
                if t not in lst:
                    lst.append(t)

    @staticmethod
    def forms(t: Territory) -> set[str]:
        """All names of a territory: names, other spellings, Armenian genitive forms."""
        out: set[str] = set()
        for n in (t.name_hy, t.name_ru, t.name_en, *t.alt):
            out |= name_forms(n)
        return out

    def candidates(self, label: str) -> tuple[ParsedLabel, list[Territory]]:
        p = parse_label(label)
        return p, list(self.names.get(p.key, ()))

    def _pick(self, p: ParsedLabel, cands: list[Territory], hint: str | None, within: str | None) -> str | None:
        if p.kind == "village" or not cands:
            return None
        if within:
            inside = [t for t in cands if t.marz == within or t.code == within or t.type == "country"]
            cands = inside or cands
        allowed = KIND_TYPES.get(p.kind or "", None)
        order = HINT_ORDER.get(hint, DEFAULT_ORDER)
        if allowed:
            cands = [t for t in cands if t.type in allowed]
            order = allowed
        for typ in order:
            of_type = [t for t in cands if t.type == typ]
            if of_type and typ == "community" and p.kind is None and hint != "community":
                return None  # a bare name is not an enlarged community: see the module docstring
            if len(of_type) == 1:
                return of_type[0].code
            if len(of_type) > 1:
                return None  # ambiguous (no two cities of one name in Armenia, but be safe)
        return None

    @lru_cache(maxsize=200_000)  # noqa: B019 - one index per build, the cache dies with it
    def resolve(self, label: str | None, hint: str | None = None, within: str | None = None) -> str | None:
        """Territory code of a row label, or None.

        Tried in turn: the whole label; its Armenian words and its Latin words, when the label has
        both ("Կապան Kapan"); a leading marz name ("ԱՐԱԳԱԾՈՏՆ Աշտարակ", "Արագածոտն Աշտարակ")
        followed by a territory of that marz; the parts of a label repeating a name with a marker
        ("Վաղարշապատ ք.Վաղարշապատ") when every part names the same territory.
        """
        if not label or not label.strip():
            return None
        attempts = [label]
        hy, en = split_scripts(label)
        if not (hy and re.search(r"[^\W\d_]", en)):  # "15 Անի": a number is not a second language
            hy = en = ""
        if hy and en:
            attempts += [hy, en]
        for a in attempts:
            p, cands = self.candidates(a)
            code = self._pick(p, cands, hint, within)
            if code:
                return code
        for a in ([hy] if hy else []) + ([en] if en else []) + ([label] if not (hy and en) else []):
            words = a.split()
            for n in (1, 2):  # "Վայոց ձոր Եղեգնաձոր"
                if len(words) <= n:
                    break
                head, rest = " ".join(words[:n]), " ".join(words[n:])
                p, cands = self.candidates(head)
                marz = self._pick(p, cands, "marz", None)
                if marz and self.by_code[marz].type in ("marz", "capital"):
                    p2, c2 = self.candidates(rest)
                    code = self._pick(p2, c2, hint, marz)
                    if code and self.by_code[code].marz == marz:
                        return code
        parts = [x for x in re.split(r"\s+(?=(?:ք|c|t)\s*\.)", hy or label) if x.strip()]
        if len(parts) > 1:
            # every part: "Արաքս 30 ք.Ագարակից 2.5 կմ հարավ" is a river at a monitoring post
            codes = {self._pick(*self.candidates(x), hint, within) for x in parts}
            if len(codes) == 1 and None not in codes:
                return codes.pop()
        return None

    def get(self, code: str) -> Territory:
        return self.by_code[code]


# --------------------------------------------------------------------------- territory layer

# dimensions whose values may be territories: new builders store codes ('territory'), the CPI
# database city slugs ('city'), the generic bulletins row labels ('item')
TERRITORY_DIMS = ("territory", "city", "item")
AREA_DIMS = ("area", "variable")
# the first enlarged communities (Tumanyan, Tatev, Dilijan) were formed by the law of 24 November 2015:
# "Աշտարակի համայնք" in a table of the 2011 census (sv, 2013) is the pre-reform community of that name
COMMUNITIES_ENLARGED = date(2015, 11, 24)


def _dim_values(con: duckdb.DuckDBPyConnection, dim: str) -> list[tuple]:
    return con.execute("""SELECT value_code, name_hy, name_en, name_ru FROM dimension_values
                          WHERE dimension_code = ?""", [dim]).fetchall()


def link_rows(con: duckdb.DuckDBPyConnection, idx: TerritoryIndex | None = None) -> list[tuple]:
    """(dimension_code, value_code, label, territory_code, area, method) for the dimension values
    of a series database that are territories or areas."""
    idx = idx or TerritoryIndex()
    dims = {r[0] for r in con.execute("SELECT dimension_code FROM dimensions").fetchall()}
    out: list[tuple] = []
    tdim = next((d for d in TERRITORY_DIMS if d in dims), None)
    if tdim == "territory":
        for code, hy, en, _ru in _dim_values(con, tdim):
            if code in idx.by_code:
                out.append((tdim, code, hy or en, code, None, "code"))
    elif tdim == "city":
        cities = {t.code.rsplit(".", 1)[-1]: t.code for t in idx.territories if t.type == "city"}
        cities["yerevan"] = "AM-ER"
        for code, hy, en, _ru in _dim_values(con, tdim):
            terr = cities.get(code) or idx.resolve(hy or "", hint="city") or idx.resolve(en or "", hint="city")
            out.append((tdim, code, hy or en, terr, None, "slug" if code in cities else "name"))
    elif tdim == "item":
        last = dict(con.execute(f"""SELECT t.dims['{tdim}'], max(o.period_end) FROM timeseries t
                                    JOIN observations o USING (ts_id) GROUP BY 1""").fetchall())
        for code, hy, en, _ru in _dim_values(con, tdim):
            if "#" in code:  # a repeated row label inside one table: position, not a name
                continue
            terr = idx.resolve(hy) if hy else None
            method = "name_hy"
            if terr is None and en:
                terr, method = idx.resolve(en), "name_en"
            if terr and idx.get(terr).type == "community" and (last.get(code) or date.max) < COMMUNITIES_ENLARGED:
                continue  # only values from before the reform: a pre-reform community
            if terr:
                out.append((tdim, code, hy or en, terr, None, method))
    adim = next((d for d in AREA_DIMS if d in dims), None)
    if adim == "area":  # codes of the territorial builders
        out += [(adim, code, code, None, code, "code") for code in AREAS]
    elif adim == "variable":
        out.append((adim, "-", "-", None, "total", "no variable"))
        for code, hy, en, _ru in _dim_values(con, adim):
            area = area_of(hy) or area_of(en)
            if area and code != "-":
                out.append((adim, code, hy or en, None, area, "name"))
    return out


def link_series_db(con: duckdb.DuckDBPyConnection, idx: TerritoryIndex | None = None) -> int:
    """Write ``territory_map`` and ``v_territory_values`` into an open series database.

    Returns the number of territory links (0: nothing territorial, nothing written)."""
    rows = link_rows(con, idx)
    n_terr = sum(1 for r in rows if r[3])
    con.execute("DROP VIEW IF EXISTS v_territory_values")
    con.execute("DROP TABLE IF EXISTS territory_map")
    if not n_terr:
        return 0
    con.execute("""CREATE TABLE territory_map (dimension_code VARCHAR, value_code VARCHAR, label VARCHAR,
                       territory_code VARCHAR, area VARCHAR, method VARCHAR)""")
    con.executemany("INSERT INTO territory_map VALUES (?, ?, ?, ?, ?, ?)", rows)
    con.execute("COMMENT ON TABLE territory_map IS " + _q(
        "Dimension values linked to the territorial reference (series/territories.toml): territory_code for "
        "territories (rows of a table, cities), area (total/urban/rural) for columns naming an area."))
    con.execute("""
        CREATE VIEW v_territory_values AS
        SELECT m.territory_code, a.area, t.ts_id, t.indicator_code, t.dim_key, t.dims, t.dims['unit'] AS unit,
               o.period_type, o.period_start, o.period_end, o.value, o.pub_id, o.published_date
        FROM observations o
        JOIN timeseries t USING (ts_id)
        JOIN territory_map m ON m.territory_code IS NOT NULL AND t.dims[m.dimension_code] = m.value_code
        LEFT JOIN territory_map a ON a.territory_code IS NULL AND a.area IS NOT NULL
             AND t.dims[a.dimension_code] = a.value_code
        WHERE o.is_latest""")
    con.execute("COMMENT ON VIEW v_territory_values IS " + _q(
        "Latest values of the series whose territory dimension is linked to the territorial reference: "
        "territory_code x area x period x value. area is NULL when the series has no area dimension value."))
    return n_terr


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def territories_db_path(paths: Paths) -> Path:
    return paths.data / "territories.duckdb"


def build_territories(paths: Paths, link: bool = True) -> dict:
    """Build ``data/territories.duckdb``: the reference, its names, the links of every series
    database and all their linked values (see ``sql/territories_schema.sql``)."""
    idx = TerritoryIndex()
    target = territories_db_path(paths)
    tmp = target.with_suffix(".duckdb.tmp")
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    stats: Counter = Counter()
    try:
        con.execute((SQL_DIR / "territories_schema.sql").read_text(encoding="utf-8"))
        _write_reference(con, idx)
        for db in sorted(paths.series_dbs.glob("*.duckdb")):
            code = db.stem
            if link:
                scon = duckdb.connect(str(db))
                try:
                    n = link_series_db(scon, idx)
                finally:
                    scon.close()
            sql_path = str(db).replace("'", "''")
            con.execute(f"ATTACH '{sql_path}' AS s (READ_ONLY)")
            try:
                has_map = con.execute("""SELECT count(*) FROM duckdb_tables()
                                         WHERE database_name = 's' AND table_name = 'territory_map'""").fetchone()[0]
                if not has_map:
                    continue
                con.execute("""INSERT INTO territory_links
                               SELECT ?, dimension_code, value_code, label, territory_code, area, method
                               FROM s.territory_map""", [code])
                n = con.execute("""
                    INSERT INTO territory_values
                    SELECT v.territory_code, v.area, ?, v.indicator_code, i.name_en, v.ts_id, v.dim_key, v.dims,
                           v.unit, v.period_type, v.period_start, v.period_end, v.value, v.pub_id, v.published_date
                    FROM s.v_territory_values v JOIN s.indicators i USING (indicator_code)""", [code]).fetchone()[0]
                stats[f"values.{code}"] = n
            finally:
                con.execute("DETACH s")
        from .db.registry import apply_comments

        apply_comments(con, "territories")
        info = {"built_at": datetime.now(UTC).isoformat(timespec="seconds"),
                **{f"rows.{t}": str(con.execute(f"SELECT count(*) FROM {t}").fetchone()[0])
                   for t in ("territories", "territory_names", "territory_links", "territory_values")},
                **{f"stats.{k}": str(v) for k, v in sorted(stats.items())}}
        con.executemany("INSERT INTO build_info VALUES (?, ?)", list(info.items()))
        con.execute("CHECKPOINT")
    finally:
        con.close()
    tmp.replace(target)
    log.info("territories written to %s", target)
    return {k: v for k, v in info.items() if k != "built_at"}


def _write_reference(con: duckdb.DuckDBPyConnection, idx: TerritoryIndex) -> None:
    con.executemany("INSERT INTO territory_types VALUES (?, ?, ?, ?)",
                    [(k, *v) for k, v in TYPE_NAMES.items()])
    rows = []
    for t in idx.territories:
        rows.append((t.code, t.type, t.parent, t.marz, t.name_hy, t.name_ru, t.name_en, t.iso, t.center,
                     t.region, t.community))
    con.executemany("INSERT INTO territories VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    names = []
    for t in idx.territories:
        seen = set()
        for kind, values in (("name", (t.name_hy, t.name_ru, t.name_en)), ("alt", t.alt)):
            for v in values:
                for form in sorted(name_forms(v)):
                    k = name_key(form)
                    if k in seen:
                        continue
                    seen.add(k)
                    lang = "hy" if _HY_RE.search(form) else "ru" if _CYR_RE.search(form) else "en"
                    names.append((t.code, form, lang, k, kind if form == v else "genitive"))
    con.executemany("INSERT INTO territory_names VALUES (?, ?, ?, ?, ?)", names)


def reference_stats(idx: TerritoryIndex | None = None) -> dict[str, int]:
    idx = idx or TerritoryIndex()
    return dict(Counter(t.type for t in idx.territories))
