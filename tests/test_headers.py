"""Years and quarters over the columns of ``fsp`` and the dates they give (:mod:`armstat.series.headers`)."""

from datetime import date

import pytest

from armstat.extract.grid import normalise
from armstat.series.bulletin import FspBuilder, SVBuilder
from armstat.series.crops import FspHeadings
from armstat.series.headers import labels_in_order, noted_years, quarters_in_full, to_grid
from armstat.series.matching import Group

COWS = "Կովերի գլխաքանակը հունվարի 1-ի դրությամբ, ըստ մարզերի"
Q1 = {"period_type": "ytd", "period_start": date(2016, 1, 1), "period_end": date(2016, 3, 31)}
HALF = {"period_type": "ytd", "period_start": date(2016, 1, 1), "period_end": date(2016, 6, 30)}
YEAR = {"period_type": "year", "period_start": date(2016, 1, 1), "period_end": date(2016, 12, 31)}


def _cells(rows):
    """Cells of a Word table from {row: [(column, columns taken, rows taken, text or number)]}."""
    return [{"table_id": 1, "row": r, "col": c, "row_span": rs, "col_span": cs, "text": str(v),
             "number": float(v) if isinstance(v, int | float) else None}
            for r, row in rows.items() for c, cs, rs, v in row]


def _table(**kw):
    return {"table_id": 1, "sha256": "x", "table_no": 1, "sheet_name": None, "title": None, "caption": None, "unit": None,
            "source": "docx", "pub_id": 1, "section": "-", "header_text": None, **kw}


class _Context:
    def __init__(self, cells):
        self.cells = cells

    def staging_cells(self, tables):
        return [dict(c) for c in self.cells if c["table_id"] in {t["table_id"] for t in tables}]

    def staging_observations(self, tables):
        return [{"table_id": t["table_id"], **o} for t in tables
                for o in normalise(to_grid(t["source"], self.staging_cells([t]))).observations]


def _dated(t, labels, values, builder=None):
    """{value: (type of the period, start, end, variable)} of one row of a table."""
    b = builder or FspBuilder()
    b.section_names = {}
    rows = [{"table_id": 1, "row": 5, "col": i, "row_label": "Կոտայք", "row_label_inherited": False, "row_group": None,
             "col_label": label, "value": v, "value_text": str(v)} for i, (label, v) in enumerate(zip(labels, values, strict=True), 1)]
    return {o.value: (o.period_type, o.period_start, o.period_end, o.dims["variable"])
            for o in b._table(t, Group(uid=1, section="-", code="-.t"), rows, None, None)}


# ------------------------------------------------------------------ stocks as of 1 January

@pytest.mark.parametrize("issue", [Q1, HALF, YEAR])
@pytest.mark.parametrize("heading", [
    {"title": COWS}, {"header_text": "հունվարի 1-ի դրությամբ* | 2015 | 2016"},
    {"title": "գլուխ", "subject": FspHeadings.subject("Number of cows as of January 1, by marzes*")}])  # a Word issue
def test_livestock_is_as_of_1_january_in_every_issue(issue, heading):
    out = _dated(_table(**issue, **heading), ["2015", "2016"], [35311.0, 35900.0])
    assert {v: p[:3] for v, p in out.items()} == {35311.0: ("date", date(2015, 1, 1), date(2015, 1, 1)),
                                                  35900.0: ("date", date(2016, 1, 1), date(2016, 1, 1))}


def test_an_issue_for_a_year_has_the_stock_after_its_last_day():
    out = _dated(_table(title=COWS, **YEAR), ["2016", "2017", "2018"], [35900.0, 36100.0, 1.0])
    assert {v: p[1] for v, p in out.items()} == {35900.0: date(2016, 1, 1), 36100.0: date(2017, 1, 1)}


def test_other_dates_are_not_1_january_of_the_columns():
    """The end of the year, a 1 January with a year of its own, and other bulletins."""
    for title in ("Մշտական բնակչության թվաքանակը (տարեվերջի դրությամբ)", "Գործարքները 2016թ. հունվարի 1-ի դրությամբ",
                  "Գործարքները 2016 թ. հունվարի 1-ի դրությամբ"):
        assert not FspBuilder._as_of_new_year(_table(title=title))
    out = _dated(_table(title=COWS, **YEAR), ["2015"], [35311.0], SVBuilder())
    assert out[35311.0][:3] == ("year", date(2015, 1, 1), date(2015, 12, 31))


# ------------------------------------------------------------------ quarters

def test_abbreviated_quarters():
    assert quarters_in_full("2016 | I եռ./qrtr") == quarters_in_full("2016 | I եռ. qrtr") == "2016 | I եռամսյակ"
    assert quarters_in_full("2015 | IV եռ") == "2015 | IV եռամսյակ"
    # the lines of a narrow header cut the word
    assert quarters_in_full("Կաթ (հազ տոննա) | 2002թ. | II | եռամս- | յակ") == "Կաթ (հազ տոննա) | 2002թ. | II եռամսյակ"
    assert quarters_in_full("տոննա1) | 2002թII | եռամսյ | ակ") == "տոննա1) | 2002թ II եռամսյակ"
    assert quarters_in_full("2001թ. | III եռամս յակ11") == "2001թ. | III եռամսյակ11"
    for label in ("2016 | III եռամսյակ", "Եռամսյակային կազմ", "2016", "", None):
        assert quarters_in_full(label) == label


def test_a_quarter_is_not_a_part_of_the_variable():
    """The issue for January-March 2016: whole years and the first quarter."""
    labels = [quarters_in_full(x) for x in ("2014", "2015", "2016 | I եռ./qrtr")]
    out = _dated(_table(title="Կաթ (հազ. տոննա)", **Q1), labels, [64.8, 66.9, 15.2])
    assert out == {64.8: ("year", date(2014, 1, 1), date(2014, 12, 31), "-"),
                   66.9: ("year", date(2015, 1, 1), date(2015, 12, 31), "-"),
                   15.2: ("quarter", date(2016, 1, 1), date(2016, 3, 31), "-")}


def test_the_current_year_beside_its_quarters():
    """It has not ended: its figure is of the months of the issue. Over an earlier year it is the
    heading of the quarters, drawn too wide."""
    out = _dated(_table(title="Ներմուծում, տոննա", **HALF), ["2015", "2016 | I եռամսյակ", "2016 | II եռամսյակ", "2016"],
                 [100.5, 21.5, 30.5, 52.0])
    assert out[52.0][1:3] == (date(2016, 1, 1), date(2016, 6, 30))
    out = _dated(_table(title="Սպառումը", **HALF), ["2014", "2016 | 2015", "2016 | I եռամսյակ"], [12.32, 11.97, 11.57])
    assert len(out) == 3 and out[11.97][:3] == ("year", date(2015, 1, 1), date(2015, 12, 31))


# ------------------------------------------------------------------ the columns of a Word table

# milk by marzes in the issue for January-June 2016: the rows end elsewhere than the header copied to the page
MILK = {0: [(0, 3, 2, ""), (3, 4, 2, 2011), (7, 3, 2, 2012), (10, 2, 2, 2013), (12, 2, 2, 2014), (14, 4, 2, 2015), (18, 4, 1, 2016)],
        1: [(18, 3, 1, "I եռ./qrtr"), (21, 1, 1, "II եռ./qrtr")],
        2: [(0, 1, 1, "Կոտայք"), (1, 4, 1, 51.8), (5, 4, 1, 53.5), (9, 2, 1, 57.9), (11, 2, 1, 64.8), (13, 3, 1, 66.9), (16, 3, 1, 15.2), (19, 3, 1, 24.5)],
        3: [(0, 1, 1, "Շիրակ"), (1, 4, 1, 98.8), (5, 4, 1, 101.5), (9, 2, 1, 107.6), (11, 2, 1, 110.5), (13, 3, 1, 112.2), (16, 3, 1, 25.3), (19, 3, 1, 41.8)],
        4: [(0, 1, 1, "Սյունիք"), (1, 4, 1, 55.9), (5, 4, 1, 57.2), (9, 2, 1, 62.2), (11, 2, 1, 69.4), (13, 3, 1, 74.0), (16, 3, 1, 17.4), (19, 3, 1, 27.9)]}
YEARS = ["2011", "2012", "2013", "2014", "2015", "2016 | I եռամսյակ", "2016 | II եռամսյակ"]


def test_cells_of_a_word_table_go_with_the_columns_in_their_order():
    ctx, t = _Context(_cells(MILK)), _table(title="Կաթ (հազ. տոննա)", **HALF)
    as_extracted = {o["value"]: o["col_label"] for o in ctx.staging_observations([t])}
    assert as_extracted[66.9] == "2014" and as_extracted[15.2] == "2015"  # what the repair is for
    obs = FspBuilder()._observations(ctx, [t])
    assert len(obs) == 21
    assert [o["col_label"] for o in sorted(obs, key=lambda o: (o["row"], o["col"]))] == YEARS * 3
    # another bulletin keeps the labels of the extraction
    assert {o["value"]: o["col_label"] for o in SVBuilder()._observations(ctx, [t])} == as_extracted


def test_the_order_of_the_cells_says_nothing_when_their_number_differs():
    cells = _cells({**MILK, 3: MILK[3][:-2]})
    labels = labels_in_order(to_grid("docx", cells), [0, 1], {2, 3, 4})
    assert {r for r, _ in labels} == {2, 4}
    assert labels[2, 16] == "2016 | I եռ./qrtr"
    assert labels_in_order(to_grid("docx", cells), [], {2, 3, 4}) == {}


# ------------------------------------------------------------------ years with footnotes

def _row(values, label="", first_col=1):
    return [{"row": 1, "col": c, "row_label": label, "value_text": str(v)} for c, v in enumerate(values, first_col)]


def test_a_row_of_years_with_the_number_of_a_footnote():
    assert noted_years(_row([2023, 2024, 2025, 20261]), 2026) == {1: 2023, 2: 2024, 3: 2025, 4: 2026}
    assert noted_years(_row(["2021 2", "2022 2"], "Չափի միավոր"), 2024) == {1: 2021, 2: 2022}
    assert noted_years(_row([2016, 20171, 2018, 2016, 20171, 2018]), 2018)[5] == 2017  # two groups of columns
    assert noted_years(_row([20131, "2014 2, 3", "2015,"]), 2016) == {1: 2013, 2: 2014, 3: 2015}  # several footnotes
    for figures in ([20307, 19773, 20341], [20385, 20165], [20385, 20385], [2015, 2016], [20231], [20151, 20291]):
        assert noted_years(_row(figures), 2026) is None
    assert noted_years(_row([20182, 20192], "Կոտայք"), 2026) is None  # a row with a name has figures


def test_the_columns_get_the_years_of_such_a_row():
    rows = {0: [(1, 1, 1, 2024), (2, 1, 1, 2025), (3, 1, 1, 20261)],
            **{r: [(0, 1, 1, m), (1, 1, 1, 280.5 + r), (2, 1, 1, 290.5 + r), (3, 1, 1, 300.5 + r)]
               for r, m in enumerate(("Արարատ", "Լոռի", "Կոտայք", "Շիրակ"), 1)}}
    t = _table(source="sheet", title=COWS, period_type="year", period_start=date(2026, 1, 1), period_end=date(2026, 12, 31))
    ctx = _Context(_cells(rows))
    assert 20261.0 in {o["value"] for o in ctx.staging_observations([t])}
    obs = FspBuilder()._observations(ctx, [t])
    assert len(obs) == 12 and {o["col"]: o["col_label"] for o in obs} == {1: "2024", 2: "2025", 3: "2026"}


def test_the_heading_of_a_pdf_table_before_its_years():
    """The issue for 2002: the number of the table is a figure, the heading is the label of the years."""
    rows = {0: [(0, 1, 1, 26), (4, 1, 1, "Աղյուսակ"), (5, 1, 1, 3.1)], 1: [(1, 1, 1, "Կովերի գլխաքանակը"), (2, 1, 1, "հունվարի 1 դրությամբ*")],
            2: [(5, 1, 1, "գլուխ")], 3: [(2, 1, 1, 2001), (3, 1, 1, 2002), (4, 1, 1, 2003)],
            **{r: [(1, 1, 1, m), (2, 1, 1, 3024 + r), (3, 1, 1, 6018 + r), (4, 1, 1, 4994 + r)]
               for r, m in enumerate(("Արագածոտն", "Արարատ", "Արմավիր", "Գեղարքունիք"), 4)}}
    t = _table(source="pdf", title=COWS, period_type="year", period_start=date(2002, 1, 1), period_end=date(2002, 12, 31))
    ctx = _Context(_cells(rows))
    assert 2002.0 in {o["value"] for o in ctx.staging_observations([t])}
    b = FspBuilder()
    b.section_names = {}
    obs = b._observations(ctx, [t])
    assert len(obs) == 12 and {o["col"]: o["col_label"] for o in obs} == {2: "2001", 3: "2002", 4: "2003"}
    out = {o.value: (o.indicator, o.period_start) for o in b._table(
        {**t, "subject": FspHeadings.subject(COWS)}, Group(uid=1, section="-", code="-.t"), obs, None, None)}
    assert out[3028.0] == ("value", date(2001, 1, 1)) and out[4998.0] == ("value", date(2003, 1, 1))
