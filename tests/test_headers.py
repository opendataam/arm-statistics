"""Headers of the columns of the bulletins read again and the dates they give (:mod:`armstat.series.headers`)."""

from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from armstat.extract.grid import normalise
from armstat.series.bulletin import FspBuilder, SVBuilder
from armstat.series.crops import FspHeadings
from armstat.series.headers import columns_in_order, labels_in_order, noted_years, quarters_in_full, to_grid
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

    def staging_cells(self, tables, if_merged=()):
        return [dict(c) for c in self.cells if c["table_id"] in {t["table_id"] for t in [*tables, *if_merged]}]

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
    # the other bulletins read the columns alike, but not the quarters
    obs = SVBuilder()._observations(ctx, [t])
    assert {o["col_label"] for o in obs if o["value"] in (15.2, 25.3, 17.4)} == {"2016 | I եռ./qrtr"}


def _moved(rows, header_rows=None, source="docx"):
    """{(row, column of the cell): first column of its header} of a table."""
    grid = to_grid(source, _cells(rows))
    n = normalise(grid)
    if header_rows is not None:
        assert n.header_rows == header_rows
    figures: dict[int, list[int]] = {}
    for o in n.observations:
        figures.setdefault(o["row"], []).append(o["col"])
    return columns_in_order(grid, n.header_rows, figures)


# trade by country, issue 1373: the first cell with figures begins under the header of the names
TRADE = {0: [(0, 2, 3, ""), (2, 4, 1, "Արտահանում"), (6, 7, 1, "Ներմուծում")],
         1: [(2, 2, 2, "2011թ. հունվար- հուլիս"), (4, 2, 2, "2012թ. հունվար- հուլիս"), (6, 4, 1, "ըստ առևտուր անող երկրի"),
             (10, 3, 1, "ըստ ապրանքի ծագման երկրի")],
         2: [(6, 2, 1, "2011թ. հունվար- հուլիս"), (8, 2, 1, "2012թ. հունվար- հուլիս"), (10, 2, 1, "2011թ. հունվար- հուլիս"),
             (12, 1, 1, "2012թ. հունվար- հուլիս")],
         3: [(0, 1, 1, "Ռուսաստան"), (1, 2, 1, 13.2), (3, 2, 1, 17.2), (5, 2, 1, 19.6), (7, 2, 1, 21.9), (9, 2, 1, 25.9), (11, 2, 1, 29.2)],
         4: [(0, 1, 1, "այդ թվում`")],
         5: [(0, 1, 1, "Ուկրաինա"), (1, 2, 1, 0.5), (3, 2, 1, 1.1), (5, 2, 1, 4.3), (7, 2, 1, 3.9), (9, 2, 1, 5.2), (11, 2, 1, 4.4)],
         6: [(0, 1, 1, "Ուզբեկստան"), (5, 2, 1, 0.1), (7, 2, 1, 0.2), (9, 2, 1, 0.3), (11, 2, 1, 0.4)],  # nothing exported
         7: [(0, 1, 1, "Թուրքմենստան"), (1, 2, 1, "-"), (3, 2, 1, 0.7), (5, 2, 1, "-"), (7, 2, 1, "-"), (9, 2, 1, "-"), (11, 2, 1, "-")]}


def test_the_first_figures_under_the_header_of_the_names():
    ctx = _Context(_cells(TRADE))
    t = _table(title="ՀՀ արտաքին առևտրի կառուցվածքը %", period_type="ytd", period_start=date(2012, 1, 1), period_end=date(2012, 7, 31))
    before = {o["value"]: o["col_label"] for o in ctx.staging_observations([t])}
    assert before[13.2] is None and before[17.2].endswith("2011թ. հունվար- հուլիս")
    b = SVBuilder()
    b.section_names = {}
    obs = b._observations(ctx, [t])
    assert len(obs) == len(before) == 17 and b.stats["labels_by_order"] == 17 and b.stats["tables_with_shifted_cells"] == 1
    out = {o.value: o for o in b._table(t, Group(uid=1, section="-", code="-.t"), obs, None, None)}
    assert {v: o.period_start.year for v, o in out.items()} == {
        13.2: 2011, 17.2: 2012, 19.6: 2011, 21.9: 2012, 25.9: 2011, 29.2: 2012, 0.5: 2011, 1.1: 2012, 4.3: 2011, 3.9: 2012,
        5.2: 2011, 4.4: 2012, 0.1: 2011, 0.2: 2012, 0.3: 2011, 0.4: 2012, 0.7: 2012}
    assert len({out[v].dims["variable"] for v in (13.2, 17.2, 0.7)}) == 1  # exports
    assert len({out[v].dims["variable"] for v in (13.2, 19.6, 25.9)}) == 3
    # the place of the cell in the document stays what it was
    assert [out[v].source_col for v in (13.2, 17.2, 0.1, 0.7)] == [1, 3, 5, 3]


def test_rows_with_empty_cells_and_dashes_go_like_the_full_ones():
    moved = _moved(TRADE, [0, 1, 2])
    assert {c: x for (r, c), x in moved.items() if r == 6} == {5: 6, 7: 8, 9: 10, 11: 12}
    assert moved[7, 3] == 4
    # without a full row nothing tells how they lie; one with dashes does
    assert _moved({r: row for r, row in TRADE.items() if r not in (3, 5, 7)}) == {}
    assert _moved({r: row for r, row in TRADE.items() if r not in (3, 5)}) == {c: x for c, x in moved.items() if c[0] > 5}


# census, issue 1462: from a row on the names take one column of the grid instead of two
CENSUS = {0: [(0, 2, 2, "Բնակավայրեր"), (2, 3, 1, "Առկա բնակչություն"), (5, 3, 1, "Մշտական բնակչություն")],
          1: [(c, 1, 1, x) for c, x in enumerate(("ընդամենը", "տղամարդ", "կին") * 2, 2)],
          2: [(0, 2, 1, "Երևան"), *((c, 1, 1, v) for c, v in enumerate((1054698, 485298, 569400, 1060138, 490362, 569776), 2))],
          3: [(0, 2, 1, "Ավան"), *((c, 1, 1, v) for c, v in enumerate((53507, 24802, 28705, 53231, 24756, 28475), 2))],
          4: [(0, 1, 1, "գ. Վարդանաշեն"), *((c, 1, 1, v) for c, v in enumerate((805, 429, 376, 824, 440, 384), 1))],
          5: [(0, 1, 1, "գ. Տանձուտ"), *((c, 1, 1, v) for c, v in enumerate((1709, 843, 866, 1735, 859, 876), 1))],
          6: [(0, 1, 1, "գ. Բովաձոր"), (1, 1, 1, 188), (2, 1, 1, 91), (4, 1, 1, 231), (6, 1, 1, 113)]}


def test_a_shift_that_begins_in_the_middle_of_a_table():
    """A column has one label in the whole table, so the figures move to the column of their header."""
    t = _table(title="Առկա և մշտական բնակչության թվաքանակը, 2011թ.", **YEAR)
    b = SVBuilder()
    b.section_names = {}
    obs = b._observations(_Context(_cells(CENSUS)), [t])
    out = {o.value: o for o in b._table(t, Group(uid=1, section="-", code="-.t"), obs, None, None)}
    assert len(out) == 28
    of = lambda *values: {out[v].dims["variable"] for v in values}  # noqa: E731
    assert len(of(1054698, 53507, 805, 1709, 188)) == 1
    assert len(of(485298, 24802, 429, 843, 91)) == 1
    assert len(of(569776, 28475, 384, 876, 113)) == 1
    assert len(of(805, 429, 376, 824, 440, 384)) == 6
    assert [(out[v].source_row, out[v].source_col) for v in (53507, 805, 113)] == [(3, 2), (4, 1), (6, 6)]


def test_the_nearest_full_row_tells_where_a_row_could_go_both_ways():
    rows = {**CENSUS, 7: [(0, 2, 1, "Մարզեր"), *((c, 1, 1, v) for c, v in enumerate((7, 3, 4, 8, 4, 4), 2))],
            8: [(0, 2, 1, "Լոռի"), (4, 1, 1, 5), (6, 1, 1, 6)]}
    moved = _moved(rows)
    assert {r for r, _ in moved} == {4, 5, 6}


def test_a_cell_across_the_edge_of_a_column():
    """Post, issue 1234: the units go under the header of the names, no figures under one header."""
    post = {0: [(2, 2, 1, "Չափի միավոր"), (4, 2, 1, "2011թ. հունվար-մարտ"), (6, 1, 1, "2011թ. հունվար-մարտը 2010թ. հունվար-մարտի նկատմամբ, %")],
            **{r: [(0, 1, 1, x), (1, 2, 1, "հազ. հատ"), (3, 2, 1, v), (5, 2, 1, p)] for r, (x, v, p) in enumerate(
                (("Նամակներ", 837.9, 114.1), ("միջազգային", 46.6, 99.6), ("Ծանրոցներ", 1.7, 94.4)), 1)}}
    assert _moved(post, [0]) == {(r, c): x for r in (1, 2, 3) for c, x in ((3, 4), (5, 6))}


def test_what_is_no_shift():
    # an empty cell is not in the grid: with the name in the second column the row has as many
    # cells after the first column as the header (issue 1234, table 14)
    staff = {0: [(0, 2, 2, ""), (2, 3, 1, "Աշխատակազմը"), (5, 2, 1, "գիտական աստիճան")],
             1: [(2, 1, 1, "ընդամենը"), (3, 1, 1, "միջին"), (4, 1, 1, "բարձրագույն"), (5, 1, 1, "դոկտորի"), (6, 1, 1, "թեկնածուի")],
             2: [(0, 1, 2, "Հիմնական"), (1, 1, 1, "ընդամենը"), *((c, 1, 1, v) for c, v in enumerate((2868, 216, 2607, 2, 43), 2))],
             3: [(1, 1, 1, "կանայք"), (2, 1, 1, 134), (3, 1, 1, 17), (4, 1, 1, 115), (6, 1, 1, "-")]}
    assert _moved(staff, [0, 1]) == {}
    # figures under the first header, as there are no names of rows (issue 1451, table 12)
    assert _moved({0: [(0, 1, 1, "2013թ. մայիս, մլն. դրամ"), (1, 1, 1, "%"), (2, 1, 1, "2013թ. հունվար-մայիս")],
                   1: [(0, 1, 1, 284.4), (1, 1, 1, 151.3), (2, 1, 1, 1233.5)]}) == {}
    # two columns of figures under one header: there are more cells than headers (issue 1987, table 4)
    assert _moved({0: [(0, 1, 1, "Գետավազան"), (1, 1, 1, "Դիտակետ"), (2, 2, 1, "Քիմիական կարգավիճակի դասը")],
                   **{r: [(0, 1, 1, "Հրազդան"), (1, 1, 1, "Գեղանիստ"), (2, 1, 1, 3), (3, 1, 1, 5)] for r in (1, 2, 3)}}) == {}
    # rows of two headers under each other: the lower half has columns of its own (issue 1527, table 29)
    halves = {0: [(0, 1, 1, "Տարի"), (1, 2, 1, "Ք. Երևան"), (3, 2, 1, "Մարզեր")], 1: [(0, 1, 1, "շենքեր"), (1, 2, 1, 103.0), (3, 2, 1, 102.6)],
              2: [(0, 1, 1, "տներ"), (1, 1, 1, 101.5), (2, 1, 1, 101.3), (3, 1, 1, 101.4), (4, 1, 1, 101.1)]}
    assert _moved(halves) == {}


def test_the_order_of_the_cells_says_nothing_when_their_number_differs():
    rows = {**MILK, 3: [(0, 1, 1, "Շիրակ"), (1, 8, 1, 98.8), (9, 2, 1, 107.6), (11, 2, 1, 110.5), (13, 3, 1, 112.2), (16, 3, 1, 25.3), (19, 3, 1, 41.8)]}
    moved = _moved(rows)
    assert {r for r, _ in moved} == {2, 4} and moved[2, 16] == 18 and moved[2, 19] == 21
    grid = to_grid("docx", _cells(rows))
    assert labels_in_order(grid, [0, 1], {2: [1, 5, 9, 11, 13, 16, 19]})[2, 16] == (18, "2016 | I եռ./qrtr")
    assert labels_in_order(grid, [], {2: [1, 5]}) == {}


def test_a_russian_table_has_the_same_columns():
    """The names of the columns are taken from it by equal columns of figures."""
    rows = {r: [(c, cs, rs, {"Արտահանում": "Экспорт", "Ներմուծում": "Импорт"}.get(v, v)) for c, cs, rs, v in row] for r, row in TRADE.items()}
    t = _table(title="Структура внешней торговли")
    ctx = _Context(_cells(rows))
    b = SVBuilder()
    obs = b._in_their_columns(ctx, [t], ctx.staging_observations([t]), count=False)
    assert {o["col_label"].split(" | ")[0] for o in obs if o["value"] in (13.2, 17.2, 0.7)} == {"Экспорт"}
    assert {o["col"] for o in obs} == {2, 4, 6, 8, 10, 12} and "labels_by_order" not in b.stats


# ------------------------------------------------------------------ sheets

# wages, issue 2170: the figures take other columns of the sheet than their headers
PAY = {0: [(0, 1, 3, "Կազմակերպություններն ըստ չափի"), (1, 1, 3, "Կազմակերպությունների թիվը"), (2, 3, 1, "Ընդամենի"),
           (5, 1, 3, "Աշխատողների թվաքանակը, մարդ"), (6, 3, 1, "Ընդամենի"), (9, 2, 3, "Աշխատողների միջին թվաքանակը, մարդ"), (11, 1, 1, "Միջին")],
       1: [(2, 3, 1, "նկատմամբ,"), (6, 3, 1, "նկատմամբ,"), (11, 1, 1, "ամսական աշխատավարձը, դրամ")],
       2: [(2, 3, 1, "%"), (6, 3, 1, "%")],
       3: [(0, 12, 1, "Ընդամենը")],
       **{r: [(0, 1, 1, x), *((c, n, 1, v) for (c, n), v in zip(((1, 2), (3, 1), (4, 3), (7, 1), (8, 2), (10, 2)), values, strict=True))]
          for r, (x, *values) in enumerate((("Ընդամենը", 42931, 100, 588243, 100, 13.7, 179002), ("1-9 աշխատող", 33888, 78.9, 92536, 15.7, 2.7, 96505),
                                            ("10-49 աշխատող", 7130, 16.6, 151299, 25.7, 21.2, 133588)), 4)}}
PAY_COLUMNS = {1: 1, 3: 2, 4: 5, 7: 6, 8: 9, 10: 11}


def test_figures_of_a_sheet_in_other_columns_than_their_headers():
    t = _table(source="sheet", title="Աշխատանքի վարձատրություն", period_type="ytd", period_start=date(2019, 1, 1), period_end=date(2019, 3, 31))
    ctx = _Context(_cells(PAY))
    before = {o["value"]: o["col_label"] for o in ctx.staging_observations([t])}
    assert before[179002].startswith("Աշխատողների միջին թվաքանակը") and before[588243].startswith("Ընդամենի")
    b = SVBuilder()
    obs = {o["value"]: o for o in b._observations(ctx, [t])}
    assert obs[179002]["col_label"].startswith("Միջին | ամսական աշխատավարձը") and obs[588243]["col_label"].startswith("Աշխատողների թվաքանակը")
    assert obs[13.7]["col_label"].startswith("Աշխատողների միջին թվաքանակը") and obs[179002]["source_col"] == 10
    assert b.stats["labels_by_order"] == 9 and b.stats["tables_with_shifted_cells"] == 1
    assert _moved(PAY, [0, 1, 2, 3], "sheet") == {(r, c): x for r in (4, 5, 6) for c, x in PAY_COLUMNS.items()}


def _below(*lines):
    """The rows of PAY and further down the lines, then one more row laid out like them."""
    rows = {**PAY, **dict(enumerate(lines, 7))}
    return max(rows) + 1, {**rows, max(rows) + 1: [(c, n, 1, v if c else "50 և ավելի աշխատող") for c, n, _, v in PAY[6]]}


@pytest.mark.parametrize("lines", [
    [[(0, 12, 1, "Պետական")]], [[(1, 11, 1, "2019թ. հունվար-մարտ")]], [[(0, 1, 1, "Կազմակերպություններ"), (1, 11, 1, "2018թ.")]],
    [[(0, 1, 1, "այդ թվում`")]], [[(0, 1, 1, "250 և ավելի"), (1, 2, 1, "-"), (4, 3, 1, "x")]]])
def test_the_header_of_a_sheet_holds_after_lines_between_the_rows(lines):
    row, rows = _below(*lines)
    assert {c: x for (r, c), x in _moved(rows, [0, 1, 2, 3], "sheet").items() if r == row} == PAY_COLUMNS


@pytest.mark.parametrize("header", [
    [(1, 2, 1, "2018թ."), (3, 9, 1, "2019թ.")], [(1, 2, 1, "միավոր")], [(8, 2, 1, "հազ. դրամ")],
    [(0, 1, 1, "Մարզեր"), (1, 2, 1, 2016), (3, 1, 1, 2017), (4, 3, 1, 2018)]])
def test_the_header_of_a_sheet_ends_where_the_next_table_begins(header):
    row, rows = _below([(0, 12, 1, "Թափուր աշխատատեղեր")], header)
    assert {r for r, _ in _moved(rows, [0, 1, 2, 3], "sheet")} == {4, 5, 6}


def test_a_name_that_goes_on_in_the_next_row_is_no_header():
    """Wages by activity, issue 2464: the names stand in the second column, below their codes."""
    rows = {0: [(0, 1, 1, "ԿԴԵՍ"), (2, 1, 1, "Всего, драм"), (3, 2, 1, "%, всего"), (5, 1, 1, "%, негосударственный")],
            1: [(0, 1, 1, "F"), (1, 1, 1, "Строительство"), (2, 1, 1, 209047), (3, 1, 1, 103.7), (4, 2, 1, 112.5)],
            2: [(0, 1, 2, "G"), (1, 1, 1, "Оптовая и розничная торговля;"), (2, 1, 2, 146209), (3, 1, 2, 106.1), (4, 2, 2, 105.5)],
            3: [(1, 1, 1, "Ремонт автомобилей")],
            4: [(0, 1, 1, "H"), (1, 1, 1, "Перевозки"), (2, 1, 1, 212156), (3, 1, 1, 111.7), (4, 2, 1, 111.8)]}
    assert _moved(rows, [0], "sheet") == {(r, c): x for r in (1, 2, 4) for c, x in ((2, 2), (3, 3), (4, 5))}


def test_what_is_no_shift_in_a_sheet():
    # the figures take one column each: rows of another table (issue 1939, section 530)
    assert _moved({0: [(2, 1, 1, "Всего")], 1: [(0, 1, 2, "Взрослые"), (1, 1, 1, "всего"), (2, 1, 1, 593271)], 2: [(1, 1, 1, "на 100 000"), (2, 1, 1, 24819.9)],
                   3: [(0, 1, 1, "Анемия"), (1, 1, 1, 12.2)], 4: [(0, 1, 1, "Гипертензия"), (1, 1, 1, 2.9)]}, source="sheet") == {}
    # a wider table below: the empty columns right of the header are none of its columns (issue 2085, table 6)
    wide = {0: [(1, 2, 1, "1 000 человек"), (3, 1, 1, "%")], **{r: [(0, 1, 1, x), (1, 1, 1, 568.1), (2, 1, 1, 545.8), (3, 1, 1, 96.1)] for r, x in ((1, "15-24"), (2, "25-29"))},
            4: [(0, 1, 1, "Занятые"), (1, 4, 1, 190.9)]}
    assert _moved(wide, [0], "sheet") == {}
    # two tables side by side: a figure would get into the column without a name between them (issue 2762, table 6)
    beside = {0: [(1, 4, 1, "2024թ."), (5, 1, 1, "2025թ."), (6, 1, 1, "2025թ."), (9, 1, 1, "2024"), (10, 1, 1, "2025")],
              **{r: [(0, 1, 1, x), *((c, 1, 1, v) for c, v in enumerate((0.456, 0.302, 0.834, 0.885, 0.461, 0.59), 1))] for r, x in ((1, "Լոռի"), (2, "Կոտայք"))},
              3: [(0, 1, 1, "Շիրակ"), (1, 4, 1, 0.391)]}
    assert _moved(beside, [0], "sheet") == {}


def test_cells_of_sheets_are_read_when_a_number_takes_several_columns(tmp_path):
    from armstat.config import Paths
    from armstat.series.build import Context

    paths = Paths(tmp_path)
    (paths.staging / "cells").mkdir(parents=True)
    cells = [{"sha256": "x", "run_id": "r", "table_no": no, "row": r, "col": c, "row_span": 1, "col_span": n, "text": str(v),
              "number": float(v) if isinstance(v, int) else None}
             for no, rows in enumerate(([[("a", 1), (5, 1)]], [[("a", 1), (6, 2)], [("b", 1), (7, 1)]], [[("name", 3)], [("a", 1), (8, 1)]]), 1)
             for r, row in enumerate(rows) for c, (v, n) in enumerate(row)]
    (paths.staging / "documents").mkdir()
    pq.write_table(pa.Table.from_pylist(cells), paths.staging / "cells" / "part.parquet")
    pq.write_table(pa.table({"sha256": ["x"], "run_id": ["r"]}), paths.staging / "documents" / "part.parquet")
    ctx = Context.__new__(Context)
    ctx.paths, ctx._parts = paths, None
    one, two, three = ({"sha256": "x", "run_id": "r", "table_no": no, "table_id": no} for no in (1, 2, 3))
    of = lambda rows: [(c["table_id"], c["text"]) for c in rows]  # noqa: E731
    assert of(ctx.staging_cells([one])) == [(1, "a"), (1, "5")]
    assert of(ctx.staging_cells([one], [two, three])) == [(1, "a"), (1, "5"), (2, "a"), (2, "6"), (2, "b"), (2, "7")]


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
