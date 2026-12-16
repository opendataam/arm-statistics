"""Tables without ruling lines in PDF pages (armstat.extract.stream and its use in read_pdf)."""

import pymupdf
import pytest

from armstat.extract.grid import normalise
from armstat.extract.pdf import read_pdf
from armstat.extract.stream import find_stream_tables

FONT = 9


def _put(page, x, y, text, right=False):
    """Write ``text`` with its baseline at ``y``; ``right`` aligns its end at ``x``."""
    if right:
        x -= pymupdf.get_text_length(text, fontname="helv", fontsize=FONT)
    page.insert_text((x, y), text, fontname="helv", fontsize=FONT)


ROWS = [
    ("Republic of Armenia", "3 238.0", "2 073.4", "1 164.6"),
    ("Yerevan city", "1 111.3", "1 111.3", "-"),
    ("Aragatsotn marz", "141.0", "33.0", "108.0"),
    ("Ararat marz", "277.6", "81.7", "195.9"),
    ("Armavir marz", "282.6", "101.2", "181.4"),
    ("Gegharkunik marz", "240.9", "79.5", "161.4"),
]
COLS = (300, 380, 460)  # right edges of the value columns


def _population_page(page, top=150, label_dy=0.0):
    _put(page, 150, top - 60, "PERMANENT POPULATION OF THE REPUBLIC OF ARMENIA")
    _put(page, 150, top - 46, "AS OF 1 JANUARY 2009")
    _put(page, 460, top - 30, "(thousand persons)", right=True)
    for x, h in zip(COLS, ("Total", "Urban", "Rural"), strict=True):
        _put(page, x, top - 14, h, right=True)
    for i, (label, *vals) in enumerate(ROWS):
        y = top + 18 * i
        _put(page, 72, y + label_dy, label)
        for x, v in zip(COLS, vals, strict=True):
            _put(page, x, y, v, right=True)


def _pdf(tmp_path, draw, name="t.pdf"):
    doc = pymupdf.open()
    draw(doc.new_page(width=595, height=842))
    path = tmp_path / name
    doc.save(path)
    doc.close()
    return path


def _obs(grid):
    return {(o["row_label"], o["col_label"]): o["value"] for o in normalise(grid).observations}


def test_unruled_table_is_read_with_its_header(tmp_path):
    path = _pdf(tmp_path, _population_page)
    _pages, grids, _meta = read_pdf(path)
    assert len(grids) == 1
    g = grids[0]
    n = normalise(g)
    obs = _obs(g)
    assert obs[("Republic of Armenia", "Total")] == 3238.0  # "3 238.0": one number, not two cells
    assert obs[("Yerevan city", "Urban")] == 1111.3
    assert ("Yerevan city", "Rural") not in obs  # "-"
    assert obs[("Gegharkunik marz", "Rural")] == 161.4
    assert len(n.observations) == 6 * 3 - 1
    assert n.unit == "(thousand persons)"
    assert n.title == "PERMANENT POPULATION OF THE REPUBLIC OF ARMENIA AS OF 1 JANUARY 2009"


def test_label_set_lower_than_its_numbers_joins_the_row(tmp_path):
    path = _pdf(tmp_path, lambda p: _population_page(p, label_dy=7.0))
    _pages, grids, _meta = read_pdf(path)
    assert len(grids) == 1
    obs = _obs(grids[0])
    assert obs[("Aragatsotn marz", "Total")] == 141.0
    assert obs[("Gegharkunik marz", "Urban")] == 79.5


def _prose(page, top=100):
    text = [
        "In 2005 the consumer price index was 105.2 percent and in 2006 it was 108.1",
        "percent; 470 goods and 56 services were observed in 11 cities of the republic,",
        "the weights of 2005 were used. The survey covered 3 238 households in 2009 and",
        "the results of 12 months were compared with 2008 for the 10 enlarged groups.",
        "Phone: (374 10) 52-33-56, 52-45-42. Pages 3 to 30 give the indices by goods.",
    ]
    for i, line in enumerate(text):
        _put(page, 72, top + 12 * i, line)


def test_prose_with_numbers_is_not_a_table(tmp_path):
    path = _pdf(tmp_path, _prose)
    _pages, grids, _meta = read_pdf(path)
    assert grids == []


def test_table_of_contents_is_not_a_table(tmp_path):
    def toc(page):
        for i in range(8):
            y = 100 + 14 * i
            _put(page, 72, y, f"1.{i + 1}")
            _put(page, 100, y, f"Consumer price index by groups of goods, part {i + 1}")
            _put(page, 500, y, str(5 + 3 * i), right=True)
    _pages, grids, _meta = read_pdf(_pdf(tmp_path, toc))
    assert grids == []


def test_prose_and_table_on_one_page(tmp_path):
    def page(p):
        _prose(p, top=60)
        _population_page(p, top=250)
    _pages, grids, _meta = read_pdf(_pdf(tmp_path, page))
    assert len(grids) == 1
    assert _obs(grids[0])[("Ararat marz", "Total")] == 277.6


def test_ruled_table_keeps_the_ruled_path(tmp_path):
    def ruled(page):
        x = [60, 200, 300, 400]
        ys = [100 + 20 * i for i in range(5)]
        for y in ys:
            page.draw_line((x[0], y), (x[-1], y))
        for xx in x:
            page.draw_line((xx, ys[0]), (xx, ys[-1]))
        for i, row in enumerate([("Item", "2008", "2009"), ("Wheat", "10.5", "11.2"), ("Barley", "3.1", "2.9"),
                                 ("Maize", "7.7", "8.0")]):
            for k, t in enumerate(row):
                _put(page, x[k] + 4, ys[i] + 14, t)
    _pages, grids, _meta = read_pdf(_pdf(tmp_path, ruled))
    assert len(grids) == 1
    assert _obs(grids[0])[("Wheat", "2009")] == 11.2


def test_ruled_header_strip_above_unruled_data_becomes_one_table(tmp_path):
    """Industry bulletins of 2007: a ruled row of column numbers, the data below without lines."""
    def page(p):
        y0, y1 = 100, 116
        xs = [60, 240, 320, 400, 480]
        p.draw_line((xs[0], y0), (xs[-1], y0))
        p.draw_line((xs[0], y1), (xs[-1], y1))
        for x in xs:
            p.draw_line((x, y0), (x, y1))
        for k, t in enumerate(["A", "1", "2", "3"]):
            _put(p, xs[k + 1] - 6, y1 - 4, t, right=True)
        rows = [("Mining", "1 200", "1 100", "109.1"), ("Manufacturing", "5 300", "5 000", "106.0"),
                ("Electricity", "900", "950", "94.7"), ("Water supply", "120", "100", "120.0")]
        for i, (label, *vals) in enumerate(rows):
            y = 132 + 16 * i
            _put(p, 64, y, label)
            for k, v in enumerate(vals):
                _put(p, xs[k + 2] - 6, y, v, right=True)
    _pages, grids, _meta = read_pdf(_pdf(tmp_path, page))
    assert len(grids) == 1  # the strip of column numbers is not a table of its own
    obs = _obs(grids[0])
    assert obs[("Manufacturing", "2")] == 5000.0
    assert obs[("Water supply", "3")] == 120.0


def _words(rows, h=10.0):
    """Words [(x0, y0, x1, y1, text)] from rows of (x0, text) at 16pt steps; 5pt per character."""
    out = []
    for i, row in enumerate(rows):
        y = 100 + 16 * i
        for x, text in row:
            for w in text.split(" "):
                out.append((x, y, x + 5 * len(w), y + h, w))
                x += 5 * len(w) + 2.5
    return out


def test_label_wrapped_over_coded_rows_spans_them():
    """An activity name wrapped over the lines of its indicator codes is one label for all of them,
    with the NACE code set below the rows."""
    rows = [
        [(60, "Ա"), (200, "1"), (260, "2"), (320, "3")],
        [(60, "MANUFACTURING"), (200, "1"), (260, "500"), (320, "450")],
        [(60, "INDUSTRY"), (200, "1a"), (260, "300"), (320, "280")],
        [(200, "2"), (260, "510"), (320, "460")],
        [(200, "2a"), (260, "310"), (320, "290")],
        [(60, "D")],
        [(60, "FOOD"), (200, "1"), (260, "200"), (320, "190")],
        [(60, "PRODUCTS"), (200, "1a"), (260, "100"), (320, "95")],
        [(200, "2"), (260, "205"), (320, "195")],
        [(200, "2a"), (260, "105"), (320, "98")],
        [(60, "15")],
    ]
    (t,) = find_stream_tables(None, _words(rows))
    labels = {c.text: c.row_span for row in t.rows for c in row if c.col == 0}
    assert labels["MANUFACTURING INDUSTRY D"] == 5
    assert labels["FOOD PRODUCTS 15"] == 5
    assert "Ա" in labels


def test_lines_of_one_label_each_are_not_joined():
    rows = [[(60, "Yerevan"), (200, "1111.3"), (260, "1111.3")],
            [(60, "Aragatsotn"), (200, "141.0"), (260, "33.0")],
            [(60, "Ararat"), (200, "277.6"), (260, "81.7")],
            [(60, "Armavir"), (200, "282.6"), (260, "101.2")]]
    (t,) = find_stream_tables(None, _words(rows))
    assert [c.text for row in t.rows for c in row if c.col == 0] == ["Yerevan", "Aragatsotn", "Ararat", "Armavir"]
    assert all(c.row_span == 1 for row in t.rows for c in row)


@pytest.mark.parametrize("gap", [40, 80])
def test_columns_are_separated_by_gaps_of_the_data_lines(gap):
    rows = [[(60, "Wheat"), (200, "10.5"), (200 + gap, "11.2")],
            [(60, "Barley"), (200, "3.1"), (200 + gap, "2.9")],
            [(60, "Maize"), (200, "7.7"), (200 + gap, "8.0")],
            [(60, "Total"), (200, "21.3"), (200 + gap, "22.1")]]
    (t,) = find_stream_tables(None, _words(rows))
    assert t.n_cols == 3
    assert [c.text for c in t.rows[0]] == ["Wheat", "10.5", "11.2"]
