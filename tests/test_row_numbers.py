"""The numbers of the rows ("1.", "2.", "3.") are a part of their labels, not figures."""
from datetime import date

import pytest

from armstat.extract.grid import Grid, make_cell, normalise
from armstat.extract.pdf import _has_data
from armstat.series.align import Candidates, TableCells, align_table
from armstat.series.bulletin import ROWS_APART, SVBuilder, side_by_side
from armstat.series.matching import Group


def _grid(rows, spans=None, source="docx"):
    """``spans``: {(row, column): number of columns} of the merged cells."""
    g = Grid(source=source)
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            if v is not None:
                g.cells.append(make_cell(r, c, v, col_span=(spans or {}).get((r, c), 1)))
    return g


def _read(rows, spans=None, **kw):
    """{(row, column): (label, value)} of the figures."""
    return {(o["row"], o["col"]): (o["row_label"], o["value"]) for o in normalise(_grid(rows, spans, **kw)).observations}


GIRLS = ["Մանե", "Անի", "Միլենա", "Անահիտ"]
BOYS = ["Նարեկ", "Դավիթ", "Գոռ", "Արման"]
SPANS = {(0, 0): 3, (0, 3): 3, (1, 0): 2, (1, 3): 2, (2, 0): 2, (2, 3): 2}


def _names(number="{}.".format, girls=(914, 733, 718, 689), boys=(1200, 1111, 744, 677), first=1):
    """The names given most often: a table of the girls and one of the boys side by side."""
    rows = [["Աղջիկներ", None, None, "Տղաներ"], ["Անուններ", None, "2010թ.", "Անուններ", None, "2010թ."],
            ["Ընդամենը ծնվածներ", None, 20856, "Ընդամենը ծնվածներ", None, 23969]]
    return rows + [[number(i), g, x, number(i), b, y]
                   for i, (g, x, b, y) in enumerate(zip(GIRLS, girls, BOYS, boys, strict=True), start=first)]


@pytest.mark.parametrize("number", ["{}.".format, str, int], ids=["points", "text", "sheet"])
def test_the_table_on_the_right_has_labels_of_its_own(number):
    n = normalise(_grid(_names(number), SPANS))
    got = {(o["row"], o["col"]): (o["row_label"].split()[-1], o["value"]) for o in n.observations}
    assert got == {(2, 2): ("ծնվածներ", 20856), (2, 5): ("ծնվածներ", 23969),
                   (3, 2): ("Մանե", 914), (3, 5): ("Նարեկ", 1200), (4, 2): ("Անի", 733), (4, 5): ("Դավիթ", 1111),
                   (5, 2): ("Միլենա", 718), (5, 5): ("Գոռ", 744), (6, 2): ("Անահիտ", 689), (6, 5): ("Արման", 677)}
    # the header and the labels at the left edge stay as they were
    assert (n.header_rows, n.stub_cols) == ([0, 1], [0, 1])
    assert {o["col"]: o["col_label"] for o in n.observations} == {2: "Աղջիկներ | 2010թ.", 5: "Տղաներ | 2010թ."}


def test_the_number_stays_in_the_label():
    assert _read(_names(), SPANS)[3, 5] == ("1. Նարեկ", 1200)


def test_one_number_without_its_point():
    rows = [["Ձևը", "Քանակը", "Թիվը", "Մուտքերը", "Գումարը"], ["Վաճառք", 11, "4.", "Գույքից", 395.5],
            ["Մրցույթ", 9, "5", "Օբյեկտներից", 1020.2], ["Աճուրդ", 20, "6.", "Այլ", 77.1]]
    assert set(_read(rows)) == {(r, c) for r in (1, 2, 3) for c in (1, 4)}


def test_a_total_named_once_for_both_tables():
    rows = _names()
    rows[2] = ["Ընդամենը ծնվածներ", None, 20856, None, None, 23969]
    got = _read(rows, SPANS)
    assert (got[2, 2], got[2, 5]) == (("Ընդամենը ծնվածներ", 20856), ("Ընդամենը ծնվածներ", 23969))
    assert got[3, 5] == ("1. Նարեկ", 1200)


def test_a_page_that_goes_on_with_the_numbers():
    # the page has no header, and two figures in a row go up by one
    rows = [[f"{i}.", g, x, f"{i}.", b, x + 1]
            for i, g, x, b in zip(range(39, 43), GIRLS, (123, 118, 110, 96), BOYS, strict=True)]
    assert _read(rows, source="pdf") == {(r, c): (rows[r][c - 2] + " " + rows[r][c - 1], rows[r][c])
                                         for r in range(4) for c in (2, 5)}


def test_a_header_without_years_stays_the_header():
    # "Names" stand over the numbers and the names only
    rows = _names()
    rows[1] = ["Անուններ", None, None, "Անուններ"]
    n = normalise(_grid(rows, SPANS))
    assert n.header_rows == [0, 1]
    assert {o["row_group"] for o in n.observations} == {None}


def test_a_heading_belongs_to_its_own_table():
    rows = _names()
    rows.insert(3, ["Աղջիկներ, նրանցից`", None, None, "Տղաներ, նրանցից`"])
    groups = {(o["row"], o["col"]): o["row_group"] for o in normalise(_grid(rows, SPANS)).observations}
    assert groups == {(r, c): (g if r > 2 else None) for r in (2, 4, 5, 6, 7)
                      for c, g in ((2, "Աղջիկներ, նրանցից`"), (5, "Տղաներ, նրանցից`"))}


def test_numbers_before_the_labels_where_dashes_look_like_labels():
    # the column of dashes made the figures look like codes, and the numbers became the first figures
    rows = [["Հ/Հ", "Լուծարման փուլը", "ընդամենը", "այդ թվում` 2014թ."],
            ["Հաստատված է", None, "1 004", "-"],
            ["1.", "Գտնվում է լուծարման գործընթացում", 58, "-"],
            ["2.", "Գտնվում է սնանկացման գործընթացում", 208, "-"],
            ["3.", "Լուծարված է", 714, 1],
            ["4.", "Գործունեությունը դադարեցված", "5", "-"]]
    n = normalise(_grid(rows, {(1, 0): 2}))
    assert {(o["row"], o["col"]): o["value"] for o in n.observations} == {
        (1, 2): 1004, (2, 2): 58, (3, 2): 208, (4, 2): 714, (4, 3): 1, (5, 2): 5}  # "4. | ... | 5" is a row of figures
    assert [o["row_label"] for o in n.observations][:2] == ["Հաստատված է", "1. Գտնվում է լուծարման գործընթացում"]


def test_a_numbered_row_without_figures_is_no_heading():
    rows = [["Հ/Հ", "Մուտքերը", "Քանակը", "Միջոցներ"],
            ["1", "Ընկերություններից", 8, "228543.5 (հազ.դրամ)"],
            ["2", "այդ թվում՝ գույքից", None, "10000 (հազ.դրամ)"],
            ["3", "Անավարտ օբյեկտներից", 5, "8198.6 (հազ.դրամ)"],
            ["4", "«Փոքր» օբյեկտներից", 2, "46322.3 (հազ.դրամ)"]]
    n = normalise(_grid(rows, source="pdf"))
    assert [(o["row_label"], o["row_group"], o["value"]) for o in n.observations] == [
        ("1 Ընկերություններից", None, 8), ("3 Անավարտ օբյեկտներից", None, 5), ("4 «Փոքր» օբյեկտներից", None, 2)]


def test_the_header_tells_the_numbers_of_a_table_that_begins_lower():
    rows = [["Ձևը", "Քանակը", "Հ/Հ", "Մուտքերը", "Գումարը"],
            ["Ընդամենը", 40, None, None, None],
            ["Վաճառք", 11, "1", "Գույքից", 395774.5],
            ["Մրցույթ", 9, "2", "Օբյեկտներից", 1020.2],
            ["Աճուրդ", 20, "3", "Այլ", 77.1]]
    assert _read(rows) == {(1, 1): ("Ընդամենը", 40), (2, 1): ("Վաճառք", 11), (2, 4): ("1 Գույքից", 395774.5),
                           (3, 1): ("Մրցույթ", 9), (3, 4): ("2 Օբյեկտներից", 1020.2),
                           (4, 1): ("Աճուրդ", 20), (4, 4): ("3 Այլ", 77.1)}


def test_a_numbered_list_has_no_figures():
    g = _grid([["Համայնք", "Բնակավայր"], ["1.", "Ազատ"], ["2.", "Ախպրաձոր"], ["3.", "Ակունք"]])
    g.caption = "Համայնքների ցանկը"
    n = normalise(g)
    assert (n.observations, n.title, n.quality) == ([], "Համայնք / Բնակավայր", "none")


def test_a_numbered_list_with_lines_is_no_header_strip():
    # the PDF reader keeps the lines of a table, if it holds four numbers or more
    items = [["№", "Համայնք"], *([f"{i}.", name] for i, name in enumerate(["Ազատ", "Ախպրաձոր", "Ակունք", "Արծվանիստ"], 1))]
    assert _has_data(_grid(items, source="pdf")) and not _has_data(_grid(items[:4], source="pdf"))
    assert normalise(_grid(items)).n_row_numbers == 4
    # beside figures the numbers of the table on the right count, those at the left edge do not
    assert normalise(_grid(_names(), SPANS)).n_row_numbers == 4


# ------------------------------------------------------------------ figures and codes that stay

@pytest.mark.parametrize("rows, col", [
    # the class of the water before the name of the substances
    ([["Տեղադիրքը", "Դասը", "Նյութը"], ["Սևան, 55 մ", 3, "Բոր"], ["Սևան, 70 մ", 4, "Ամոնիում"], ["Սևան, 80 մ", 5, "Նիտրիտ"]], 1),
    # numbers of something the header does not call the number of a row or a point (test_observation_points.py)
    ([["Գետը", "Պղինձ", "Հորի համարը", "Հորը"], ["Փամբակ", 4.98, 1, "Հարթագյուղից վերև"],
      ["Փամբակ", 6.12, 2, "Սպիտակից ներքև"], ["Փամբակ", 6.5, 3, "Վանաձորից վերև"]], 2),
    # figures between the Armenian and the English label
    ([["Մարզ", "Դեպքեր", "Marz"], ["Շիրակ", 1, "Shirak"], ["Լոռի", 2, "Lori"], ["Տավուշ", 3, "Tavush"]], 1),
    # days of a month: no label follows them
    ([[None, "1 ԱՄՆ դոլար", "1 ԵՎՐՈ"], [1, 376.03, 523.06], [2, 375.83, 523.76], [3, 376.29, 527.18]], 0),
    # figures the publisher ends with a point
    ([["Մարզ", "Քանակը", "Ծանոթություն"], ["Շիրակ", "25000.", "տոննա"], ["Լոռի", "65.", "տոննա"], ["Տավուշ", "118.", "տոննա"]], 1),
])
def test_other_columns_keep_their_figures(rows, col):
    want = {(r, col): v for r, row in enumerate(rows) if r and (v := make_cell(r, col, row[col]).number) is not None}
    got = {k: v for k, (_, v) in _read(rows).items() if k[1] == col}
    assert got == want


@pytest.mark.parametrize("numbers", [("1.", "2."), ("1.", "3.", "4."), ("1.", "2.", "2."), ("1.", "2.", "3.│"),
                                     ("01.", "02.", "03."), ("7.", "1.", "2.", "3.")])
def test_numbers_that_do_not_go_up_one_by_one_stay(numbers):
    _stay(numbers, "Մանե")


@pytest.mark.parametrize("after", ["-", "…", "x", "%"])
def test_numbers_followed_by_no_label_stay(after):
    _stay(("1.", "2.", "3."), after)


def _stay(numbers, after):
    rows = [["Մարզ", "Արժեք", "Թիվ", "Անուն"]] + [["Շիրակ", 10.5 + i, n, after] for i, n in enumerate(numbers)]
    g = _grid(rows)
    for c in g.cells:
        if c.text.endswith("│"):  # a piece of a number, as the PDF reader marks it
            c.text, c.number, c.is_piece = c.text[:-1], 3.0, True
    assert [o["value"] for o in normalise(g).observations if o["col"] == 2] == [float(n.strip("│")) for n in numbers]


# ------------------------------------------------------------------ the series

def _observations(rows, table_id=1):
    n = normalise(_grid(rows, SPANS))
    return [{"table_id": table_id, **o} for o in n.observations]


def _table(obs, ru=None, title="Նորածինների անունները, 2010թ. հունվար-դեկտեմբեր"):
    t = {"table_id": 1, "sha256": "x", "table_no": 1, "sheet_name": None, "title": title, "caption": None, "unit": None,
         "pub_id": 1, "period_end": date(2010, 12, 31), "published_date": date(2011, 1, 31), "section": "6300"}
    b = SVBuilder()
    b.section_names = {}
    return b, list(b._table(t, Group(uid=1, section="6300", code="6300.test"), obs, ru, None))


def test_series_of_two_tables_side_by_side():
    obs = _observations(_names())
    assert side_by_side(obs) == 1
    b, out = _table(obs)
    names = {k: v.name_hy for k, v in b.dim_values["item"].items()}
    kinds = {k: v.name_hy for k, v in b.dim_values["variable"].items()}
    got = {(names[o.dims["item"]], kinds[o.dims["variable"]]): o.value for o in out}
    assert got == {("Ընդամենը ծնվածներ", "աղջիկներ"): 20856, ("Ընդամենը ծնվածներ", "տղաներ"): 23969,
                   ("1. Մանե", "աղջիկներ"): 914, ("2. Անի", "աղջիկներ"): 733, ("3. Միլենա", "աղջիկներ"): 718,
                   ("4. Անահիտ", "աղջիկներ"): 689, ("1. Նարեկ", "տղաներ"): 1200, ("2. Դավիթ", "տղաներ"): 1111,
                   ("3. Գոռ", "տղաներ"): 744, ("4. Արման", "տղաներ"): 677}
    # the place of a value is that of its cell
    assert {(o.source_row, o.source_col) for o in out} == {(r, c) for r in range(2, 7) for c in (2, 5)}


def test_the_same_name_in_both_tables_is_one_item():
    # surnames: the rank of a surname differs, and no "#2" may depend on it
    rows = _names()
    for r, name in zip(range(3, 7), ("Գրիգորյան", "Սարգսյան", "Խաչատրյան", "Մանե"), strict=True):
        rows[r][4] = name
    obs = _observations(rows)
    side_by_side(obs)
    b, out = _table(obs)
    mane = [o for o in out if (b.dim_values["item"][o.dims["item"]].name_hy or "").endswith("Մանե")]
    assert sorted(o.value for o in mane) == [677, 914]
    assert len({o.dims["item"] for o in mane}) == 1 and len({o.dims["variable"] for o in mane}) == 2
    assert not any("#" in o.dims["item"] for o in out)


def test_a_heading_of_the_first_table_does_not_reach_the_second():
    rows = _names()
    rows.insert(4, ["Հազվադեպ անուններ", None, None, None, None, None])
    obs = _observations(rows)
    side_by_side(obs)
    b, out = _table(obs)
    names = {o.value: b.dim_values["item"][o.dims["item"]].name_hy for o in out}
    assert names[914] == "1. Մանե" and names[1200] == "1. Նարեկ"  # above the heading


def test_russian_names_come_from_the_same_table():
    ru_names = ["Мане", "Ани", "Милена", "Анаит", "Нарек", "Давид", "Гор", "Арман"]
    ru = _names()
    for i in range(4):
        ru[3 + i][1], ru[3 + i][4] = ru_names[i], ru_names[4 + i]
    hy_obs, ru_obs = _observations(_names()), _observations(ru, table_id=2)
    side_by_side(hy_obs)
    side_by_side(ru_obs)
    al = align_table(TableCells.from_obs(hy_obs), Candidates([(2, 1, TableCells.from_obs(ru_obs))]), 1)
    assert al.rows[3] == "1. Мане" and al.rows[3 + ROWS_APART] == "1. Нарек"


def test_grids_with_one_label_in_a_row_stay_as_they_are():
    obs = [{"table_id": 1, "row": r, "col": c, "row_label": f"row {r}", "value": 1.0} for r in range(3) for c in (1, 2, 4)]
    before = [dict(o) for o in obs]
    assert side_by_side(obs) == 0 and obs == before


def test_columns_with_gaps_belong_to_one_table():
    # the first figure of the second table is missing in one row, and the names are the same in another
    labels = {0: ("a", "x"), 1: ("b", "y"), 2: ("c", "c")}
    obs = [{"table_id": 1, "row": r, "col": c, "row_label": labels[r][c > 3], "value": 1.0}
           for r in labels for c in (2, 3, 6, 7) if (r, c) != (1, 6)]
    assert side_by_side(obs) == 1
    assert {(o["row"] >= ROWS_APART, o["col"]) for o in obs} == {(False, 2), (False, 3), (True, 6), (True, 7)}
    assert {o["source_row"] for o in obs if o["col"] > 3} == {0, 1, 2}


def test_a_column_without_a_figure_in_the_row_that_tells_the_tables_apart():
    obs = [{"table_id": 1, "row": r, "col": c, "row_label": label, "value": 1.0}
           for r, c, label in ((0, 3, "a"), (0, 6, "x"), (1, 2, "c"), (1, 3, "c"), (1, 6, "c"))]
    assert side_by_side(obs) == 1
    assert {o["col"] for o in obs if o["row"] >= ROWS_APART} == {6}


def test_a_year_over_the_months_of_both_tables():
    obs = [{"table_id": 1, "row": r + place, "source_row": r, "col": c, "row_label": month, "row_label_inherited": False,
            "row_group": "2009 թվական", "col_label": name, "value": 10.0 * c + r, "value_text": str(10 * c + r)}
           for place, c, name in ((0, 1, "Արտահանում"), (ROWS_APART, 3, "Ներմուծում"))
           for r, month in enumerate(["հունվար", "փետրվար", "մարտ"], 2)]
    _, out = _table(obs, title="Արտաքին առևտուր")
    assert len(out) == 6 and {o.period_end.year for o in out} == {2009}
