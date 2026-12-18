from pathlib import Path

from armstat.catalog import (
    align_links,
    census_pub_id,
    census_section_code,
    census_title,
    parse_census_index,
    parse_census_page,
    parse_en_date,
    parse_listing,
    parse_publication,
    parse_select_options,
)

FIX = Path(__file__).parent / "fixtures"


def read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_parse_listing():
    items = parse_listing(read("year_listing_en_2010.html"))
    assert len(items) == 90
    first = items[0]
    assert first["pub_id"] == 1205
    assert first["title"].startswith("Main Indicators of Industrial Organizations")
    assert parse_en_date(first["published_raw"]) == "2010-12-30"


def test_parse_en_date_invalid():
    assert parse_en_date("published: soon") is None


def test_parse_types():
    opts = dict(parse_select_options(read("types_en.html"), "ptid"))
    assert opts["8"] == "Statistics summary"
    assert set(opts) == {"6", "7", "8", "9"}


def test_parse_publication_bilingual():
    page = parse_publication(read("publication_en_1823.html"), "https://armstat.am/en/?nid=82&id=1823")
    assert page["title"] == "Finance Statistics of Armenia, 2016"
    assert len(page["rows"]) == 11
    first = page["rows"][0]
    assert [link["lang"] for link in first["links"]] == ["hy", "en"]
    assert first["links"][0]["url"] == "https://armstat.am/file/article/finance_2016_w.7z"
    assert first["links"][0]["icon_format"] == "word"
    assert page["rows"][2]["label"] == "Cover page"


def test_parse_publication_armenian_labels():
    page = parse_publication(read("publication_am_2849.html"), "https://armstat.am/am/?nid=82&id=2849")
    assert page["title"].startswith("Հայաստանի Հանրապետության")
    labels = [r["label"] for r in page["rows"]]
    assert "Տիտղոսաթերթ" in labels
    # section rows without files are kept (they carry the structure)
    assert any(r["label"].startswith("1. ") and not r["links"] for r in page["rows"])


# ----------------------------------------------------------------------------- census section


def test_census_index_lists_volume_pages_in_site_order():
    index = parse_census_index(read("census_index_am_22.html"), 22)
    # the 2001 Armavir volume sits at nid=6; breadcrumb links (nid=1, 20, 22) are not volumes
    assert index["pages"] == [188, 189, 190, 6, 192, 193, 194, 195, 196, 197, 198, 748]
    assert index["catalog"] == []


def test_census_index_reads_image_map_and_catalog_links():
    index = parse_census_index(read("census_index_am_944.html"), 944)
    assert len(index["pages"]) == 11  # one <area> per marz and Yerevan
    assert index["pages"][0] == 952
    assert index["catalog"] == [2623]  # the national volume is a catalog publication


def test_census_page_2011_armenian_only():
    page = parse_census_page(read("census_am_533.html"), "https://armstat.am/am/?nid=533")
    assert page["title"] == "ք.Երևանի ցուցանիշները"
    assert len(page["links"]) == 69
    first = page["links"][0]
    assert first == {"label": "Տիտղոսաթերթ", "url": "https://armstat.am/file/doc/99483908.pdf", "format": "pdf"}
    labels = {census_section_code(x["label"]): x for x in page["links"]}
    assert labels["5.1"]["label"] == "Աղյուսակ 5.1 Բնակչությունն ըստ ազգության, սեռի և տարիքի"
    assert labels["5.1"]["url"] == "https://armstat.am/file/doc/99483738.pdf"
    assert "5.2-1" in labels and "5" in labels
    english = parse_census_page(read("census_en_533.html"), "https://armstat.am/en/?nid=533")
    assert english["title"] == "Figures of Yerevan city" and english["links"] == []


def test_census_page_2022_archives():
    page = parse_census_page(read("census_am_952.html"), "https://armstat.am/am/?nid=952")
    assert page["title"] == "ՀՀ Շիրակի մարզի ցուցանիշները"
    assert [x["format"] for x in page["links"]] == ["pdf"] + ["archive"] * 9
    assert census_section_code(page["links"][5]["label"]) == "5"


def test_census_page_languages_are_aligned_by_links():
    hy = parse_census_page(read("census_am_188.html"), "https://armstat.am/am/?nid=188")["links"]
    en = parse_census_page(read("census_en_188.html"), "https://armstat.am/en/?nid=188")["links"]
    ru = parse_census_page(read("census_ru_188.html"), "https://armstat.am/ru/?nid=188")["links"]
    assert len(hy) == len(en) == len(ru) == 15  # empty duplicate links of the English page are dropped
    assert align_links(hy, en) == list(range(15))
    assert align_links(hy, ru[1:]) == [None] + list(range(14))
    assert en[11]["label"].startswith("Chapter 5.") and hy[11]["label"].startswith("Բաժին 5.")


def test_census_section_code():
    assert census_section_code("Աղյուսակ 5.2-1 Բնակչությունն ըստ ազգության") == "5.2-1"
    assert census_section_code("ԲԱԺԻՆ 2 ՄՇՏԱԿԱՆ ԲՆԱԿՉՈՒԹՅԱՆ") == "2"
    assert census_section_code("Բաժին 5. Մշտական բնակչության ազգային կազմը") == "5"
    assert census_section_code("Таблица 8.6.1 Распределение") == "8.6.1"
    assert census_section_code("4.1. Հարցաթերթ") == "4.1"
    assert census_section_code("Տիտղոսաթերթ") is None
    assert census_section_code("ՄԱՍ I") is None


def test_census_title():
    assert census_title("The Results of 2011 Population Census of RA", "Figures of Yerevan city") == (
        "The Results of 2011 Population Census of RA (Figures of Yerevan city)")
    # a heading that names the census is the title itself
    assert census_title("Հայաստանի Հանրապետության 2001թ.մարդահամարի արդյունքները",
                        "ՀԱՅԱՍՏԱՆԻ ՀԱՆՐԱՊԵՏՈՒԹՅԱՆ 2001 ԹՎԱԿԱՆԻ ՄԱՐԴԱՀԱՄԱՐԻ ԱՐԴՅՈՒՆՔՆԵՐԸ") == (
        "ՀԱՅԱՍՏԱՆԻ ՀԱՆՐԱՊԵՏՈՒԹՅԱՆ 2001 ԹՎԱԿԱՆԻ ՄԱՐԴԱՀԱՄԱՐԻ ԱՐԴՅՈՒՆՔՆԵՐԸ")
    assert census_title("", "Figures of Yerevan city") == "Figures of Yerevan city"


def test_census_volume_series():
    from armstat.series.registry import classify

    # volumes by marz and Yerevan: their own series (no series database)
    for title in ("The Results of 2011 Population Census of RA (Figures of marz of Lori)",
                  "The Results of 2001 Population Census of RA (Figures of Yerevan city)",
                  "The Results of 2022 Population Census of RA (Figures of marz of Vayots dzor)"):
        assert classify(title) == "population_census_marz"
    # national volumes stay with the census series
    assert classify("THE RESULTS OF 2001 POPULATION CENSUS OF THE REPUBLIC OF ARMENIA "
                    "(INDICATORS OF THE REPUBLIC OF ARMENIA)") == "population_census"
    assert classify("THE RESULTS OF 2011 POPULATION CENSUS OF THE REPUBLIC OF ARMENIA "
                    "(FIGURES OF THE REPUBLIC OF ARMENIA), trilingual") == "population_census"


EMPTY_PAGE = "<!-- Content --><h1></h1><div id=\"footer\">"
CENSUS_FIXTURES = {
    (lang, f"census/nid{nid}"): f"census_{kind}{lang}_{nid}.html"
    for lang, nid, kind in [("am", 187, "index_"), ("en", 187, "index_"), ("ru", 187, "index_"),
                            ("am", 22, "index_"), ("am", 533, ""), ("en", 533, ""),
                            ("am", 188, ""), ("en", 188, ""), ("ru", 188, "")]
}


def test_crawl_census(monkeypatch, tmp_path):
    from armstat import catalog
    from armstat.config import Paths

    fetched = []

    def fake_fetch(self, site_lang, cache_name, refresh=None, **params):
        fetched.append((site_lang, cache_name, params["nid"]))
        name = CENSUS_FIXTURES.get((site_lang, cache_name))
        return read(name) if name else EMPTY_PAGE

    monkeypatch.setattr(catalog.CatalogCrawler, "_fetch", fake_fetch)
    monkeypatch.setattr(catalog, "CENSUS_RESULTS", {2001: (22, 748), 2011: (187, 187)})
    crawler = catalog.CatalogCrawler(Paths(tmp_path), http=None, workers=2)
    pubs, items, resources = crawler._crawl_census(refresh=False)

    assert ("am", "census/nid532", 532) not in fetched  # the same volume as catalog publication 1512
    assert census_pub_id(533) == 1_000_533
    assert sorted(pubs) == [census_pub_id(n) for n in [6, *range(188, 199), *range(533, 544), 748] if n != 191]
    yerevan = pubs[census_pub_id(533)]
    assert yerevan["title_en"] == "The Results of 2011 Population Census of RA (Figures of Yerevan city)"
    assert yerevan["title_hy"] == "Հայաստանի Հանրապետության 2011թ.մարդահամարի արդյունքները (ք.Երևանի ցուցանիշները)"
    assert yerevan["url_ru"] == "https://armstat.am/ru/?nid=533"
    assert yerevan["year"] is None and yerevan["not_in_year_listing"] and yerevan["census_year"] == 2011

    own = [i for i in items if i["pub_id"] == census_pub_id(533)]
    assert len(own) == 69 and [i["item_no"] for i in own] == list(range(1, 70))
    table = next(i for i in own if i["section_code"] == "5.1")
    assert table["label_hy"].startswith("Աղյուսակ 5.1") and "label_en" not in table
    links = [r for r in resources if r["pub_id"] == census_pub_id(533)]
    assert len(links) == 69 and {r["lang"] for r in links} == {"hy"}
    assert {r["icon_format"] for r in links} == {"pdf"}

    # 2001: the same files are linked from all three language versions
    own = [i for i in items if i["pub_id"] == census_pub_id(188)]
    chapter5 = next(i for i in own if i["section_code"] == "5")
    assert chapter5["label_en"].startswith("Chapter 5.") and chapter5["label_ru"].startswith("Часть 5.")
    links = [r for r in resources if r["pub_id"] == census_pub_id(188) and r["item_no"] == chapter5["item_no"]]
    assert [(r["link_no"], r["lang"]) for r in links] == [(1, "hy"), (2, "en"), (3, "ru")]
    assert {r["url"] for r in links} == {"https://armstat.am/file/doc/86.pdf"}
    # no results title for 2001 here (its page is not a fixture): the heading alone
    assert pubs[census_pub_id(188)]["title_en"] == "Figures of Yerevan city"
