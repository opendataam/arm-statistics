from pathlib import Path

from armstat.catalog import parse_en_date, parse_listing, parse_publication, parse_select_options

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
