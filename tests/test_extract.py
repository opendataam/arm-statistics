from armstat.extract.grid import Grid, make_cell, normalise
from armstat.extract.numbers import parse_number
from armstat.extract.textfix import fix_text
from armstat.filetypes import sniff_bytes


def test_armscii_repair():
    text, fix = fix_text("(Áëï Ëáßáñ³óí³Í 10 ËÙμ»ñÇ)")
    assert fix == "armscii"
    assert text == "(ըստ խոշորացված 10 խմբերի)"
    text, fix = fix_text("Ð²Ú²êî²Ü")
    assert (text, fix) == ("ՀԱՅԱՍՏԱՆ", "armscii")


def test_cp1251_repair():
    assert fix_text("Ñîäåðæàíèå") == ("Содержание", "cp1251")


def test_unicode_untouched():
    for s in ["Հայաստան", "«Пример»", "Total 123", "Площадь, км²"]:
        assert fix_text(s) == (s, None)


def test_legacy_font_hint():
    text, fix = fix_text("³", font_name="ArialArmenianMT")
    assert (text, fix) == ("ա", "armscii")


def test_parse_number():
    assert parse_number("103\xa0597.4") == 103597.4
    assert parse_number("1 234,5") == 1234.5
    assert parse_number("12.3*") == 12.3
    assert parse_number("−5.0") == -5.0
    assert parse_number("-") is None
    assert parse_number("x") is None
    assert parse_number("2026թ.") is None
    assert parse_number(7) == 7.0


def test_sniff():
    assert sniff_bytes(b"%PDF-1.4") == "pdf"
    assert sniff_bytes(b"7z\xbc\xaf\x27\x1c\x00") == "7z"
    assert sniff_bytes(b"<!DOCTYPE html><html>") == "html"


def _grid(rows):
    g = Grid(source="sheet")
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            if v not in (None, ""):
                g.cells.append(make_cell(r, c, v))
    return g


def test_normalise_simple_table():
    g = _grid([
        ["Public finances", None, None],
        ["mln drams", None, None],
        [None, 2024, 2025],
        ["Total revenues", 100.5, 110.0],
        ["including:", None, None],
        ["taxes", 90, 95.5],
    ])
    n = normalise(g)
    assert n.title == "Public finances"
    assert n.unit == "mln drams"
    assert n.header_rows == [2]
    assert n.stub_cols == [0]
    assert len(n.observations) == 4
    taxes = [o for o in n.observations if o["row_label"] == "taxes"]
    assert taxes[0]["row_group"] == "Total revenues"
    assert {o["col_label"] for o in taxes} == {"2024", "2025"}


def test_normalise_code_column():
    g = _grid([
        ["code", "Name", "Jan", "Feb"],
        ["01", "Food", 1.5, 2.5],
        ["02", "Alcohol", 3.5, 4.5],
    ])
    n = normalise(g)
    assert n.stub_cols == [0, 1]
    assert n.observations[0]["row_label"] == "01 Food"
    assert n.observations[0]["col_label"] == "Jan"


def test_title_spanning_header_is_not_header():
    g = Grid(source="sheet")
    g.cells.append(make_cell(0, 0, "4.2.1. International tourism by countries", col_span=3))
    g.cells.append(make_cell(1, 1, 2024))
    g.cells.append(make_cell(1, 2, 2025))
    g.cells.append(make_cell(2, 0, "Bulgaria"))
    g.cells.append(make_cell(2, 1, 1.5))
    g.cells.append(make_cell(2, 2, 2.5))
    n = normalise(g)
    assert n.header_rows == [1]
    assert n.title == "4.2.1. International tourism by countries"
    assert n.observations[0]["col_label"] == "2024"


def test_mixed_unicode_and_armscii():
    text, fix = fix_text("²ñï³¹ñանքÇ (³ßËատաÝքներÇ,Í³é³ÛáõÃÛáõÝներÇ) ծաí³ÉÁ")
    assert fix == "armscii"
    assert text == "Արտադրանքի (աշխատանքների,ծառայությունների) ծավալը"
    # real guillemets around Unicode Armenian are kept
    assert fix_text("«Հայաստան» 2026") == ("«Հայաստան» 2026", None)
    assert fix_text("տարածքը 29.7 հազ. կմ²") == ("տարածքը 29.7 հազ. կմ²", None)
