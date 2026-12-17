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


def test_line_under_one_heading_does_not_cut_the_ruled_header(tmp_path):
    """Industry bulletins of 2018-2022: "Code" closes above the years under "Actual", which
    leaves a row with nothing of its own between the years and the column numbers; the header
    is all three rows, not the column numbers alone."""
    def page(p):
        xs = [60, 200, 250, 330, 410, 490]
        top, y_period, y_code, y_years, y_nums = 100, 120, 140, 156, 172
        rows = [("Mining", "1", "1200", "1100", "109.1"), ("Manufacturing", "1", "5300", "5000", "106.0"),
                ("Electricity", "1", "900", "950", "94.7")]
        bottom = y_nums + 18 * len(rows)
        for y in (top, y_years, y_nums, *(y_nums + 18 * (i + 1) for i in range(len(rows)))):
            p.draw_line((xs[0], y), (xs[-1], y))
        p.draw_line((xs[2], y_period), (xs[4], y_period))  # under "Actual" over the two years
        p.draw_line((xs[1], y_code), (xs[2], y_code))  # under "Code" only
        for x in xs:
            p.draw_line((x, y_period if x == xs[3] else top), (x, bottom))
        _put(p, xs[0] + 4, top + 14, "Activity")
        _put(p, xs[1] + 4, top + 14, "Code")
        _put(p, xs[2] + 4, top + 14, "Actual")
        _put(p, xs[4] + 4, top + 14, "Growth, %")
        _put(p, xs[2] + 4, y_period + 14, "2022")
        _put(p, xs[3] + 4, y_period + 14, "2021")
        for k, t in enumerate(["A", "1", "2", "3", "4"]):
            _put(p, xs[k] + 4, y_nums - 4, t)
        for i, row in enumerate(rows):
            for k, t in enumerate(row):
                _put(p, xs[k] + 4, y_nums + 18 * i + 13, t)
    _pages, grids, _meta = read_pdf(_pdf(tmp_path, page))
    assert len(grids) == 1
    obs = _obs(grids[0])
    assert obs[("Manufacturing", "Actual | 2022 | 2")] == 5300.0
    assert obs[("Manufacturing", "Actual | 2021 | 3")] == 5000.0
    assert obs[("Electricity", "Growth, % | 4")] == 94.7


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


def _bar_chart(page, bars=True, top=150):
    """Two series of horizontal bars with their values at the ends of the bars: values of a
    similar size line up in columns, like the rows of a table."""
    _put(page, 72, top - 30, "Chart 3. Production by groups, %")
    for i, (label, a, b) in enumerate([("Food", "33.3", "31.2"), ("Drinks", "34.4", "32.4"),
                                       ("Tobacco", "35.9", "30.8"), ("Textile", "34.6", "31.4"),
                                       ("Clothes", "33.8", "33.2")]):
        y = top + 18 * i
        _put(page, 72, y, label)
        xa, xb = 140 + 3 * float(a), 300 + 3 * float(b)
        _put(page, xa + 3, y, a)
        _put(page, xb + 3, y, b)
        if bars:
            page.draw_rect(pymupdf.Rect(140, y - 8, xa, y), color=None, fill=(0.75, 0.31, 0.3))
            page.draw_rect(pymupdf.Rect(300, y - 8, xb, y), color=None, fill=(0.31, 0.51, 0.74))


@pytest.mark.parametrize("bars", [False, True])
def test_labels_of_a_chart_are_not_a_table(tmp_path, bars):
    _pages, grids, _meta = read_pdf(_pdf(tmp_path, lambda p: _bar_chart(p, bars=bars)))
    assert len(grids) == (0 if bars else 1)


def test_chart_beside_a_table_leaves_the_table(tmp_path):
    def page(p):
        _population_page(p, top=150)
        _bar_chart(p, top=400)
    _pages, grids, _meta = read_pdf(_pdf(tmp_path, page))
    assert len(grids) == 1
    assert len(normalise(grids[0]).observations) == 6 * 3 - 1


def test_table_ends_before_prose_with_numbers(tmp_path):
    def page(p):
        _population_page(p, top=150)
        for i, line in enumerate([
            "52.3% of the household members that planned to migrate for temporary residence had",
            "Russia in mind as their destination country, 5.4% were planning to leave for Ukraine,",
            "3.1% were planning to leave for the United States, 3.1% for Spain, and 11.5% of the",
            "respondents had plans to migrate to other settlements; 36.5% and 21.1% stayed.",
        ]):
            _put(p, 72, 270 + 12 * i, line)
    _pages, grids, _meta = read_pdf(_pdf(tmp_path, page))
    assert len(grids) == 1
    assert len(normalise(grids[0]).observations) == 6 * 3 - 1


def test_rows_with_a_code_before_the_label_are_data():
    rows = [[(60, "01"), (80, "Food and non-alcoholic beverages"), (300, "101.2"), (360, "102.3")],
            [(60, "02"), (80, "Alcoholic beverages and tobacco"), (300, "100.4"), (360, "100.9")],
            [(60, "03"), (80, "Clothing and footwear"), (300, "100.1"), (360, "100.3")],
            [(60, "04"), (80, "Housing, water, electricity and gas"), (300, "100.0"), (360, "101.5")]]
    (t,) = find_stream_tables(None, _words(rows))
    assert len(t.rows) == 4


def test_rows_labelled_by_a_range_are_data():
    """"10001 - 50000 thous. drams": the label follows a number and a dash, not a sentence."""
    rows = [[(60, "10001"), (90, "-"), (98, "50000 thous. drams"), (250, "20.4"), (320, "3.4")],
            [(60, "50001"), (90, "-"), (98, "100000 thous. drams"), (250, "14.3"), (320, "2.0")],
            [(60, "100001"), (90, "-"), (98, "200000 thous. drams"), (250, "11.6"), (320, "2.5")],
            [(60, "200001"), (90, "-"), (98, "500000 thous. drams"), (250, "14.1"), (320, "7.7")]]
    (t,) = find_stream_tables(None, _words(rows))
    assert len(t.rows) == 4


def test_header_of_a_ruled_strip_over_unruled_data(tmp_path):
    """Industry bulletins 2007-2010: ruled headings with a period merged over two columns, the
    data without lines, a legend of indicator codes right above the strip."""
    def page(p):
        _put(p, 64, 76, "1   Production, thous. drams")
        _put(p, 64, 88, "5   Average number of personnel /persons/")
        xs, ys = [60, 240, 320, 400, 480], [100, 116, 132, 148]
        for y in (ys[0], ys[2], ys[3]):
            p.draw_line((xs[0], y), (xs[-1], y))
        p.draw_line((xs[1], ys[1]), (xs[3], ys[1]))  # under the merged period only
        for x in (xs[0], xs[1], xs[3], xs[4]):
            p.draw_line((x, ys[0]), (x, ys[3]))
        p.draw_line((xs[2], ys[1]), (xs[2], ys[3]))
        _put(p, 64, 112, "Activity")
        _put(p, 250, 112, "Actual January-April")
        _put(p, 404, 112, "Growth, %")
        _put(p, 316, 128, "2010", right=True)
        _put(p, 396, 128, "2009", right=True)
        for x, t in zip(xs, ["A", "1", "2", "3"], strict=False):
            _put(p, x + 4, 144, t)
        rows = [("Mining", "46 732", "31 656", "147.6"), ("Manufacturing", "150 300", "140 000", "107.4"),
                ("Electricity", "40 120", "38 900", "103.1"), ("Water supply", "2 500", "2 400", "104.2")]
        for i, (label, *vals) in enumerate(rows):
            y = 164 + 16 * i
            _put(p, 64, y, label)
            for x, v in zip((316, 396, 476), vals, strict=True):
                _put(p, x, y, v, right=True)
    _pages, grids, _meta = read_pdf(_pdf(tmp_path, page))
    assert len(grids) == 1
    n = normalise(grids[0])
    cols = {o["col_label"] for o in n.observations}
    assert any("January-April" in c and "2009" in c for c in cols)  # the merged period over both years
    assert not any("persons" in c for c in cols)  # the legend is no header
    assert _obs(grids[0])[("Mining", next(c for c in cols if "2009" in c))] == 31656.0


def _quarters_page(page):
    """Years centred over their quarters, no rules: "2005" sits over the middle of I-IV only."""
    x_first, step = 220, 42  # right edge of the first value column, column pitch
    for y, year in enumerate(("2004", "2005")):
        mid = x_first + step * (4 * y + 1.5) - 10
        _put(page, mid - pymupdf.get_text_length(year, fontname="helv", fontsize=FONT) / 2, 120, year)
    for k in range(8):
        _put(page, x_first + step * k, 134, ("I", "II", "III", "IV")[k % 4], right=True)
    for i, label in enumerate(("Industry", "Construction", "Trade", "Transport")):
        _put(page, 72, 152 + 16 * i, label)
        for k in range(8):
            _put(page, x_first + step * k, 152 + 16 * i, f"{100 + 10 * i + k}.{k}", right=True)


def test_year_over_its_quarters_labels_all_of_them(tmp_path):
    path = _pdf(tmp_path, _quarters_page)
    _pages, grids, _meta = read_pdf(path)
    assert len(grids) == 1
    obs = _obs(grids[0])
    assert obs[("Industry", "2004 | I")] == 100.0
    assert obs[("Industry", "2004 | IV")] == 103.3
    assert obs[("Transport", "2005 | I")] == 134.4
    assert obs[("Transport", "2005 | IV")] == 137.7


def test_second_title_line_over_narrow_columns_stays_in_the_title():
    """The second line of a title over narrow columns can have one word over each column (as
    "տատանումն ըստ տնտեսության ճյուղերի, 2004թ." over a table of wages): it is the title, not a
    header row, and its year stays with the title."""
    rows = [
        [(60, "Average monthly nominal wage and its change compared with the previous year")],
        [(200, "variation"), (250, "through economic sectors,")],  # a double space after "variation"
        [(240, "Jul"), (290, "Jan"), (340, "Jul"), (390, "Jan")],
        [(60, "Total"), (240, "40.0"), (290, "41.1"), (340, "42.2"), (390, "43.3")],
        [(60, "Agriculture, hunting, forestry"), (240, "43.0"), (290, "44.1"), (340, "45.2"), (390, "46.3")],
        [(60, "Construction"), (240, "46.0"), (290, "47.1"), (340, "48.2"), (390, "49.3")],
        [(60, "Transport"), (240, "49.0"), (290, "50.1"), (340, "51.2"), (390, "52.3")],
    ]
    (t,) = find_stream_tables(None, _words(rows))
    assert (t.caption or "").endswith("variation through economic sectors,")
    assert [c.text for c in t.rows[0]] == ["Jul", "Jan", "Jul", "Jan"]


def test_row_of_column_numbers_split_over_two_grid_rows_is_one_row():
    """Industry bulletins of 2016: "2" under a heading over two columns sits a grid row below
    "Ա 1 3 4", whose cells span down over it; the header must end with the whole row."""
    from armstat.extract.grid import Grid, make_cell
    from armstat.extract.pdf import _mend_rows

    g = Grid(source="pdf")
    for row, col, text, rs, cs in [
        (0, 0, "Activity", 3, 1), (0, 1, "Code", 3, 1), (0, 2, "Actual January-May", 1, 3), (0, 5, "Growth, %", 3, 1),
        (1, 2, "2016", 1, 2), (1, 4, "2015", 1, 1),
        (2, 0, "A", 2, 1), (2, 1, "1", 2, 1), (2, 4, "3", 2, 1), (2, 5, "4", 2, 1), (3, 2, "2", 1, 2),
        (4, 0, "Mining", 1, 1), (4, 1, "1", 1, 1), (4, 2, "1200", 1, 2), (4, 4, "1100", 1, 1), (4, 5, "109.1", 1, 1),
        (5, 0, "Energy", 1, 1), (5, 1, "1", 1, 1), (5, 2, "900", 1, 2), (5, 4, "950", 1, 1), (5, 5, "94.7", 1, 1),
    ]:
        g.cells.append(make_cell(row, col, text, text, row_span=rs, col_span=cs))
    _mend_rows(g)
    obs = _obs(g)
    assert obs[("Energy", "Actual January-May | 2016 | 2")] == 900.0
    assert obs[("Energy", "Actual January-May | 2015 | 3")] == 950.0
    assert obs[("Mining", "Growth, % | 4")] == 109.1
