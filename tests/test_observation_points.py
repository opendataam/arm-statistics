"""The numbers of observation points in the tables of water quality name the places, they are no figures."""
import pytest

from armstat.extract.grid import Grid, make_cell, normalise
from armstat.extract.pdf import _has_data


def _grid(rows, spans=None, source="docx"):
    """``spans``: {(row, column): (rows, columns)} of the merged cells."""
    g = Grid(source=source)
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            if v is not None:
                rs, cs = (spans or {}).get((r, c), (1, 1))
                g.cells.append(make_cell(r, c, v, row_span=rs, col_span=cs))
    return g


def _read(rows, spans=None, **kw):
    """{(row, column): (label, header, value)} of the figures."""
    return {(o["row"], o["col"]): (o["row_label"], o["col_label"], o["value"]) for o in normalise(_grid(rows, spans, **kw)).observations}


HEADER = ["Ջրային օբյեկտի անվանումը", "Դիտա-կետի համարը", "Դիտակետը (հատվածքը)", "Դասը", "Նյութը"]


def _merged(header=HEADER):
    """Each point has a row for every class of its water, the number and the place are merged over them."""
    rows = [header,
            ["Մեծամոր", 40, "Վաղարշապատից 10 կմ հարավ", 3, "Նիտրիտ իոն"], [None, None, None, 4, "Մանգան"],
            [None, 41, "Վաղարշապատից 11 կմ հարավ", 3, "Նիտրատ իոն"], [None, None, None, 4, "Բոր"], [None, None, None, 5, "Ֆոսֆատ իոն"],
            ["Քասախ", 47, "Գետաբերան", 2, "-"], [None, None, None, 5, "Ամոնիում իոն"]]
    return rows, {(1, 0): (5, 1), (1, 1): (2, 1), (1, 2): (2, 1), (3, 1): (3, 1), (3, 2): (3, 1), (6, 0): (2, 1),
                  (6, 1): (2, 1), (6, 2): (2, 1)}


def test_the_number_and_the_place_are_the_label():
    first, second, third = ("Մեծամոր 40 Վաղարշապատից 10 կմ հարավ", "Մեծամոր 41 Վաղարշապատից 11 կմ հարավ", "Քասախ 47 Գետաբերան")
    assert _read(*_merged()) == {
        (1, 3): (first, "Դասը", 3), (2, 3): (first, "Դասը", 4), (3, 3): (second, "Դասը", 3), (4, 3): (second, "Դասը", 4),
        (5, 3): (second, "Դասը", 5), (6, 3): (third, "Դասը", 2), (7, 3): (third, "Դասը", 5)}


@pytest.mark.parametrize("header", [
    "Դիտակետի համարը", "Դի-տա-կետի հա- մարը", "Դիտա\u00adկետի\nհամարը", "Դիտակայանի համարը", "Номер наблюдательного пункта",
    "Номер наб-людатель-ного пункта", "Номер наблюательного пункта", "Номер пункта наблюдения", "Номер наблюдательной станции"])
def test_headers_of_the_numbers(header):
    rows, spans = _merged([HEADER[0], header, *HEADER[2:]])
    assert {c for _, c in _read(rows, spans)} == {3}


@pytest.mark.parametrize("header", ["Դիտակետերի քանակը, միավոր", "Դիտակայանների և դիտակետերի քանակը", "Число наблюдательных пунктов",
                                    "Նմուշների քանակը", "Համարների քանակը, միավոր", "Номер",
                                    "Номер пункта наблюдения и число проб"])
def test_how_many_points_there_are_is_a_figure(header):
    rows, spans = _merged([HEADER[0], header, *HEADER[2:]])
    assert {(1, 1), (3, 1), (6, 1)} <= set(_read(rows, spans))


@pytest.mark.parametrize("value", ["40.5", "0", "12000", "հատ"])
def test_a_column_with_anything_else_stays(value):
    rows, spans = _merged()
    rows[6][1] = value
    got = _read(rows, spans)
    assert got[1, 1][2] == 40 and got[3, 1][2] == 41


def test_the_next_numbers_of_the_first_row_are_no_header():
    # "1 | … | 2" and "2 | … | 3 | 4" look like the numbers of the columns
    rows = [["Գետը", "Դիտակետի համարը", "Տեղադրությունը", "Դասը", "Ընդհանրական դասը"],
            ["Փամբակ", 1, "Հարթագյուղից վերև", 2, 3], ["Փամբակ", 2, "Սպիտակից ներքև", 3, 4], ["Դեբեդ", 5, "Այրումից վերև", 2, 2]]
    assert _read(rows) == {(1, 3): ("Փամբակ 1 Հարթագյուղից վերև", "Դասը", 2), (1, 4): ("Փամբակ 1 Հարթագյուղից վերև", "Ընդհանրական դասը", 3),
                           (2, 3): ("Փամբակ 2 Սպիտակից ներքև", "Դասը", 3), (2, 4): ("Փամբակ 2 Սպիտակից ներքև", "Ընդհանրական դասը", 4),
                           (3, 3): ("Դեբեդ 5 Այրումից վերև", "Դասը", 2), (3, 4): ("Դեբեդ 5 Այրումից վերև", "Ընդհանրական դասը", 2)}


def test_a_table_of_one_point():
    rows = [["Գետը", "Դիտակետի համարը", "Տեղադրությունը", "Դասը"], ["Փամբակ", 1, "Հարթագյուղից վերև", 2]]
    assert _read(rows) == {(1, 3): ("Փամբակ 1 Հարթագյուղից վերև", "Դասը", 2)}


def test_the_numbers_of_the_columns_stay_a_header():
    rows = [["Գետը", "Դիտակետի համարը", "Տեղադրությունը", "Դասը", "Ընդհանրական դասը"], [1, 2, 3, 4, 5],
            ["Փամբակ", 1, "Հարթագյուղից վերև", 2, 3], ["Դեբեդ", 5, "Այրումից վերև", 2, 2]]
    assert _read(rows) == {(2, 3): ("Փամբակ 1 Հարթագյուղից վերև", "Դասը | 4", 2), (2, 4): ("Փամբակ 1 Հարթագյուղից վերև", "Ընդհանրական դասը | 5", 3),
                           (3, 3): ("Դեբեդ 5 Այրումից վերև", "Դասը | 4", 2), (3, 4): ("Դեբեդ 5 Այրումից վերև", "Ընդհանրական դասը | 5", 2)}


def test_rare_figures_beside_the_place_are_kept():
    # one number of samples in six rows is too few for a column of figures, but it is no label either
    rows = [["Գետը", "Դիտակետի համարը", "Դիտակետը", "Նմուշների քանակը", "Նյութը", "Դեպքերը"],
            ["Սոթք", 64, "Հանքավայրից վերև", 8, "ալյումին", 3], [None, None, None, None, "քրոմ", 8],
            ["Մասրիկ", 65, "Գետաբերան", None, "ալյումին", 10], [None, None, None, None, "քրոմ", 6],
            [None, None, None, None, "պղինձ", 5], [None, None, None, None, "ցինկ", 4]]
    got = _read(rows, {(1, 0): (2, 1), (1, 1): (2, 1), (1, 2): (2, 1), (1, 3): (2, 1), (3, 0): (4, 1), (3, 1): (4, 1),
                      (3, 2): (4, 1)})
    assert {k: v[2] for k, v in got.items()} == {(1, 3): 8, (1, 5): 3, (2, 5): 8, (3, 5): 10, (4, 5): 6, (5, 5): 5, (6, 5): 4}
    assert got[1, 3][0] == "Սոթք 64 Հանքավայրից վերև"


def test_codes_left_of_the_points_stay_labels():
    rows, spans = _merged(["Կոդը", *HEADER])
    rows[1:] = [[code, *row] for code, row in zip(("0101", None, None, None, None, "0205", None), rows[1:], strict=True)]
    got = _read(rows, {(r, c + 1): s for (r, c), s in spans.items()})
    assert {c for _, c in got} == {4} and got[1, 4][0] == "0101 Մեծամոր 40 Վաղարշապատից 10 կմ հարավ"


def test_few_points_and_few_figures():
    rows, spans = _merged()
    rows = [*rows, *([None, None, None, "-", f"Նյութ {x}"] for x in "աբգդե")]
    for r in (2, 4, 5, 7):
        rows[r][3] = "-"  # three points and three figures in twelve rows
    assert {k: (v[0].split()[1], v[2]) for k, v in _read(rows, spans).items()} == {(1, 3): ("40", 3), (3, 3): ("41", 3), (6, 3): ("47", 2)}


def test_a_place_that_is_a_bare_number():
    rows, spans = _merged()
    rows[6][2] = 14  # the kilometre of the river
    assert {k: v[2] for k, v in _read(rows, spans).items() if k[1] == 3} == {(r, 3): v for r, v in enumerate((3, 4, 3, 4, 5, 2, 5), 1)}
    assert _read(rows, spans)[6, 3][0] == "Քասախ 47 14"


def test_the_points_count_for_the_pdf_reader():
    # they stood where figures would, and a table with four numbers or more keeps its lines
    assert normalise(_grid(*_merged())).n_row_numbers == 3
    assert normalise(_grid(*_merged([HEADER[0], "Դիտակետերի քանակը", *HEADER[2:]]))).n_row_numbers == 0


def test_numbers_right_of_the_figures_are_left_out():
    rows = [["Գետը", "Պղինձ", "Դիտակետի համարը", "Դիտակետը"], ["Փամբակ", 4.98, 1, "Հարթագյուղից վերև"],
            ["Փամբակ", 6.12, 2, "Սպիտակից ներքև"], ["Փամբակ", 6.5, 3, "Վանաձորից վերև"]]
    assert {k: v[2] for k, v in _read(rows).items()} == {(1, 1): 4.98, (2, 1): 6.12, (3, 1): 6.5}


def test_a_list_of_points_has_no_figures_but_stays_a_table():
    rows = [["Դիտակետի համարը", "Դիտակետը"], *([n, f"Գետաբերան {x}"] for n, x in zip((3, 7, 12, 15), "աբգդ", strict=True))]
    rows = [["Գետը", *rows[0]], *(["Արփա", *r] for r in rows[1:])]
    rows[2][2] = rows[3][2] = rows[4][2] = None  # the place is merged, the numbers stand where figures would
    n = normalise(_grid(rows, {(1, 2): (4, 1)}))
    assert (n.observations, n.n_row_numbers) == ([], 4)
    assert _has_data(_grid(rows, {(1, 2): (4, 1)}, source="pdf"))  # the PDF reader keeps its lines
