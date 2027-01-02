"""Several tables one under another on a sheet (:mod:`armstat.series.stacked`) and the titles of old issues."""

from datetime import date
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from armstat.extract.grid import normalise
from armstat.series.build import Context
from armstat.series.bulletin import BulletinBuilder, SVBuilder, join_split_months
from armstat.series.headers import to_grid
from armstat.series.matching import Group
from armstat.series.phrases import find_periods
from armstat.series.registry import _corrections
from armstat.series.stacked import NEXT, is_period, is_unit, lower_tables

AUG_2025 = {"period_type": "ytd", "period_start": date(2025, 1, 1), "period_end": date(2025, 8, 31)}
YEAR_2015 = {"period_type": "year", "period_start": date(2015, 1, 1), "period_end": date(2015, 12, 31)}


def _cells(rows):
    """Cells of a sheet from {row: [text or number, or (column, columns taken, rows taken, text or number)]};
    plain values take the columns from the first on, None leaves one empty."""
    return [{"table_id": 1, "row": r, "col": c, "row_span": rs, "col_span": cs, "text": str(v),
             "number": float(v) if isinstance(v, int | float) else None}
            for r, row in rows.items() for c, cs, rs, v in (x if isinstance(x, tuple) else (i, 1, 1, x) for i, x in enumerate(row))
            if v is not None]


def _table(**kw):
    return {"table_id": 1, "sha256": "x", "table_no": 1, "sheet_name": "Sheet1", "title": None, "caption": None, "unit": None,
            "source": "sheet", "pub_id": 1, "section": "-", "header_text": None, **AUG_2025, **kw}


def _text_between(cells):
    """Is there a row with text over the columns between the rows with figures?"""
    rows = {c["row"] for c in cells if c["number"] is not None and not (1900 <= c["number"] <= 2100 and c["number"] % 1 == 0)}
    return bool(rows) and any(min(rows) < c["row"] < max(rows) and c["row"] not in rows and c["col"] + c["col_span"] > 1 for c in cells)


class _Context:
    def __init__(self, cells):
        self.cells = cells

    def staging_cells(self, tables, if_merged=()):
        # as the real one: a sheet of plain cells is not read again, unless it is asked for
        read = tables or any(c["number"] is not None and c["col_span"] > 1 for c in self.cells) or _text_between(self.cells)
        return [dict(c) for c in self.cells] if read else []

    def staging_observations(self, tables):
        return [{"table_id": 1, **o} for o in normalise(to_grid("sheet", self.cells)).observations]


def _labels(rows, **kw):
    """{value: label of its column} as the builder reads the sheet."""
    return {o["value"]: o["col_label"] for o in SVBuilder()._observations(_Context(_cells(rows)), [_table(**kw)])}


def _parts(rows):
    grid = to_grid("sheet", _cells(rows))
    return lower_tables(grid, normalise(grid))


def _built(rows, **kw):
    """{value: (indicator, unit, start, end, variable)} of the observations the builder makes of a sheet."""
    b, t = SVBuilder(), _table(**kw)
    b.section_names = {}
    obs = b._observations(_Context(_cells(rows)), [t])
    return {o.value: (o.indicator, o.dims["unit"], o.period_start, o.period_end, o.dims["variable"])
            for o in b._table(t, Group(uid=1, section="-", code="-.t"), obs, None, None)}


# ------------------------------------------------------------------ what holds under a row without figures

PENSIONS = {  # issue 2464, section 540: pensioners by kind of pension and, below, by length of service
    3: [(0, 8, 1, "Աշխատանքային կենսաթոշակ ստացող կենսաթոշակառուների թվաքանակն ըստ կենսաթոշակի տեսակի, 2021թ. տարեվերջ")],
    6: [(2, 3, 1, "Կենսաթոշակառուների թվաքանակը, մարդ"), (5, 1, 1, "Կենսաթոշակի միջին չափը, դրամ"), (6, 2, 1, "Նոր նշանակված կենսաթոշակառուների")],
    7: [(2, 1, 2, "ընդամենը"), (3, 2, 1, "այդ թվում`"), (5, 1, 2, "ընդամենը"), (6, 1, 2, "թվաքանակը, մարդ"), (7, 1, 2, "կենսաթոշակի միջին չափը, դրամ")],
    8: [(3, 1, 1, "կանայք"), (4, 1, 1, "քաղաք")],
    9: [(0, 2, 1, "Կենսաթոշակառուների թվաքանակը"), *((c, 1, 1, v) for c, v in enumerate((463324, 282043, 181281, 43279, 25034, 37118), 2))],
    10: [(0, 2, 1, "1. տարիքային"), *((c, 1, 1, v) for c, v in enumerate((337548, 209211, 128337, 44475, 21072, 37576), 2))],
    12: [(0, 8, 1, "Աշխատանքային կենսաթոշակ ստացող կենսաթոշակառուների թվաքանակն ըստ ընդհանուր աշխատանքային ստաժի, 2020թ. տարեվերջ")],
    14: [(0, 1, 1, "ա) մինչև 11 տարվա ստաժ ունեցող կենսաթոշակառուներ")],
    15: [(2, 3, 2, "Կենսաթոշակառուների թվաքանակը, մարդ"), (5, 3, 1, "Կենսաթոշակի միջին")],
    16: [(5, 3, 1, "չափը, դրամ")],
    17: [(2, 1, 2, "ընդամենը"), (3, 2, 1, "այդ թվում`"), (5, 1, 2, "ընդամենը"), (6, 2, 1, "այդ թվում`")],
    18: [(3, 1, 1, "կանայք"), (4, 1, 1, "քաղաք"), (6, 1, 1, "կանայք"), (7, 1, 1, "տղամարդիկ")],
    19: [(0, 2, 1, "Ընդամենը"), *((c, 1, 1, v) for c, v in enumerate((8738, 4129, 4609, 28522, 28482, 28557), 2))],
    20: [(0, 2, 1, "1. տարիքային"), *((c, 1, 1, v) for c, v in enumerate((1378, 735, 643, 27219, 27116, 27337), 2))]}


def test_a_table_below_has_the_names_of_its_own_header():
    out = _labels(PENSIONS)
    assert out[25034] == "Նոր նշանակված կենսաթոշակառուների | թվաքանակը, մարդ"
    assert out[28482] == "Կենսաթոշակի միջին | չափը, դրամ | այդ թվում` | կանայք"  # 25,034 new pensioners stand above
    assert out[4129] == out[282043] == "Կենսաթոշակառուների թվաքանակը, մարդ | այդ թվում` | կանայք"
    [part] = _parts(PENSIONS)
    assert (part.first, part.end, part.header) == (12, 21, True)
    assert part.title == PENSIONS[12][0][3] + " ա) մինչև 11 տարվա ստաժ ունեցող կենսաթոշակառուներ"  # over the empty row


def test_the_figures_of_a_table_below_are_drams_not_people():
    out = _built(PENSIONS, title="Կենսաթոշակառուների թվաքանակը, 2021թ. տարեվերջ", period_start=date(2022, 1, 1), period_end=date(2022, 1, 31))
    assert out[28482][:2] == ("value", "amd") and out[25034][1] == "persons" and out[4129][1] == "persons"


CPI = {  # issue 1742, section 130: the consumer price index of two years, the year in a line over the columns
    0: [(0, 5, 1, "Սպառողական գների ինդեքսը")], 1: [(0, 5, 1, "%")],
    2: [(1, 2, 1, "Ընդամենը"), (3, 2, 1, "այդ թվում`")],
    3: [(1, 1, 2, "նախորդ ամսվա նկատ-մամբ"), (2, 1, 2, "նախորդ տարվա դեկտեմ-բերի նկատ-մամբ"), (3, 2, 1, "պարենային ապրանքներ")],
    4: [(3, 1, 1, "նախորդ ամսվա նկատ-մամբ"), (4, 1, 1, "նախորդ տարվա դեկտեմ-բերի նկատ-մամբ")],
    5: [(1, 4, 1, "2014թ.")],
    6: ["Հունվար", 102.8, 102.81, 105.3, 105.31], 7: ["Փետրվար", 98.8, 101.6, 97.8, 103.1], 8: ["Մարտ", 99.6, 101.2, 99, 102],
    22: [(1, 4, 1, "2015թ.")],
    23: ["Հունվար", 102.5, 102.51, 104.8, 104.81], 24: ["Փետրվար", 99.9, 102.4, 99.1, 103.9], 25: ["Մարտ", 99.91, 102.3, 99.11, 103]}


def test_a_line_with_a_year_takes_the_place_of_the_one_above():
    assert _labels(CPI)[98.8] == "Ընդամենը | նախորդ ամսվա նկատ-մամբ | 2014թ."
    assert _labels(CPI)[99.9] == "Ընդամենը | նախորդ ամսվա նկատ-մամբ | 2015թ."


def test_the_months_in_the_rows_have_the_year_over_the_columns():
    out = _built(CPI, title="Սպառողական գների ինդեքսը 2014-2015թթ.", unit="%", **YEAR_2015)
    assert {v: (out[v][0], out[v][2]) for v in (97.8, 101.6, 99.1, 102.4)} == {
        97.8: ("pct_prev", date(2014, 2, 1)), 101.6: ("pct_dec", date(2014, 2, 1)),
        99.1: ("pct_prev", date(2015, 2, 1)), 102.4: ("pct_dec", date(2015, 2, 1))}


@pytest.mark.parametrize("label, year", [
    ("Ընդամենը | 2014թ.", 2014), ("Ընդամենը | նախորդ տարվա դեկտեմբերի նկատմամբ | 2014թ.", 2014), ("2014թ. նկատմամբ, %", None), ("2018թ., դրամ", 2018), ("ՀՆԱ-ի ծավալի ինդեքսները | 2016=100", None), ("%-ով | 2014թ. դեկտեմբերի նկատմամբ", None),
    ("2016թ. համապատասխան ժամանակաշրջանի նկատմամբ, %-ով", None), ("31.12.2024թ.", None), ("%, 2023թ. / 2022թ.", None),
    ("%, աշխատուժի պահանջարկի նկատմամբ, 2022թ. | Ընդամենը", None), ("Ընդամենը", None)])
def test_the_year_over_a_column(label, year):
    assert BulletinBuilder._year_over(label) == year


WAGES = {  # issue 2048, section 142: drams and, below, the change in per cent over the same columns
    4: [(1, 2, 1, "1 և ավելի աշխատող ունեցող կազմակերպություններ"), (3, 2, 1, "որից՝ 50 և ավելի աշխատող ունեցող կազմակերպություններ")],
    5: [(1, 4, 1, "դրամ")], 6: [None, "ընդամենը", "պետական", "ընդամենը", "պետական"],
    7: ["Հունվար", 165374, 140226, 196729, 159807], 8: ["Փետրվար", 167937, 140824, 202350, 160767],
    13: [(1, 4, 1, "%, նախորդ ամսվա նկատմամբ")],
    14: ["Հունվար", "…", "…", "…", "…"], 15: ["Փետրվար", 101.5, 100.4, 102.9, 100.6],
    20: [(1, 4, 1, "%, 2017թ. նույն ամսվա նկատմամբ")],
    21: ["Հունվար", 105, 103.1, 105.9, 104.3], 22: ["Փետրվար", 106.5, 101.1, 108.5, 101.6]}


def test_a_line_with_a_measure_takes_the_place_of_the_unit():
    out = _built(WAGES, title="Աշխատանքի վարձատրություն", unit="դրամ", period_start=date(2018, 1, 1), period_end=date(2018, 6, 30))
    assert out[167937][:4] == ("value", "amd", date(2018, 2, 1), date(2018, 2, 28))
    assert out[101.5][:4] == ("pct_prev", "-", date(2018, 2, 1), date(2018, 2, 28))
    assert out[106.5][:4] == ("pct_yoy", "-", date(2018, 2, 1), date(2018, 2, 28))
    assert out[167937][4] == out[101.5][4] == out[106.5][4]  # the names of the columns hold on


def _under(header, *more):
    """A sheet: rows of figures (the row number * 100 + the column * 10) under a header and further rows."""
    columns = max(x[0] + x[1] - 1 if isinstance(x, tuple) else i for i, x in enumerate(header[-1]))
    rows = {}
    for part in (header, *more):
        for row in part:
            rows[len(rows)] = row
        for name in ("Երևան", "Կոտայք", "Լոռի", "Շիրակ"):
            rows[len(rows)] = [name, *(len(rows) * 100 + c * 10 for c in range(1, 1 + columns))]
    return rows


def test_years_and_units_alone_go_under_the_names_above():
    years = _under([[None, (1, 2, 1, "Ծնվածներ"), (3, 2, 1, "Մահացածներ")], [None, "2023", "2024", "2023", "2024"]], [[None, "2024", "2025", "2024", "2025"]])
    out = _labels(years)
    assert [out[c] for c in (210, 240)] == ["Ծնվածներ | 2023", "Մահացածներ | 2024"]
    assert [out[c] for c in (710, 720, 730, 740)] == ["Ծնվածներ | 2024", "Ծնվածներ | 2025", "Մահացածներ | 2024", "Մահացածներ | 2025"]
    out = _labels(_under([[None, "Ընդամենը", "Փոփոխությունը"], [None, "մարդ", "%"]], [[None, "դրամ", "+ / -"]]))
    assert [out[c] for c in (210, 220, 710, 720)] == ["Ընդամենը | մարդ", "Փոփոխությունը | %", "Ընդամենը | դրամ", "Փոփոխությունը | + / -"]


def test_a_line_with_a_group():
    out = _labels(_under([[None, "2023", "2024"], [(1, 2, 1, "քաղաք")]], [[(1, 2, 1, "գյուղ")]]))
    assert out[220] == "2024 | քաղաք" and out[720] == "2024 | գյուղ"


def test_a_line_that_misses_the_last_column():
    out = _labels(_under([[None, "2023", "2024", "2025"], [(1, 3, 1, "քաղաք")]], [[(1, 2, 1, "գյուղ")]]))
    assert [out[c] for c in (730, 710, 720)] == ["2025 | գյուղ", "2023 | գյուղ", "2024 | գյուղ"]


def test_a_line_over_the_names_of_the_rows_too():
    """Issue 2280, section 530: "citizens living in Armenia" over the rows, not over the columns."""
    assert _parts(_under([[None, "ընդամենը", "կանայք"]], [[(0, 3, 1, "ՀՀ-ում բնակվող ՀՀ քաղաքացիներ")]])) == []


def test_a_header_printed_again_and_names_of_rows_change_nothing():
    header = [[None, (1, 2, 1, "2024")], [None, "Ընդամենը", "Կանայք"]]
    out = _labels(_under(header, header[1:]))
    assert out[710] == out[210] == "2024 | Ընդամենը" and out[720] == out[220]
    names = _under([[None, "2023", "2024"]], [["այդ թվում`"]], [["Սյունիք", "-", "-"], ["Տավուշ", "x", "x"]])
    assert _parts(names) == [] and set(_labels(names).values()) == {"2023", "2024"}


@pytest.mark.parametrize("of_them", ["նրանցից`", "նրանցից`ըստ անունների", "նրանցից` ըստ անունների"])
def test_of_them_over_the_names_of_two_tables_side_by_side(of_them):
    # issue 2733, Sheet12: names given to girls and to boys in 2024, in the issue for the first quarter of 2025
    rows = {
        0: [(0, 6, 1, "Նորածիններին առավել հաճախ տրվող անուններն ըստ սեռի1, 2024թ.")],
        2: [(0, 2, 1, "Ընդամենը իգական սեռի ծնվածներ"), (2, 1, 1, 16022), (3, 2, 1, "Ընդամենը արական սեռի ծնվածներ"), (5, 1, 1, 17571)],
        3: [(0, 3, 1, of_them), (3, 3, 1, of_them)],
        4: [1, "Նարե", 620, 1, "Դավիթ", 1157],
        5: [2, "Լուսե", 563, 2, "Նարեկ", 832],
        6: [3, "Արփի", 539, 3, "Հայկ", 625],
    }
    assert _parts(rows) == []
    assert len(set(_labels(rows).values())) == 1
    built = _built(rows, **AUG_2025 | {"period_end": date(2025, 3, 31)})
    assert {built[v][2:4] for v in (16022, 620, 1157, 625)} == {(date(2024, 1, 1), date(2024, 12, 31))}


def test_a_figure_that_was_not_taken_is_no_header():
    """"304100" in a row without other figures, "23-24" where other rows have days too."""
    rows = _under([[None, "2023", "2024"]], [["Սյունիք", None, "340 100"]], [["Տավուշ", "23-24", "10, 12"]], [["Արարատ", 7, "8-9"]])
    assert _parts(rows) == []


def test_several_figures_in_a_cell_and_a_figure_taken_for_a_date_are_no_header():
    """The tariffs of electricity in fsp (issue 2671, table 2.7), "2.18" of the construction works (issue 2634)."""
    tariffs = ["ցերեկային սակագին", "46.48 48.48 53.48 29.99", "46.48 48.48 53.48 29.99"]
    assert _parts(_under([[None, "2023", "2024"]], [tariffs], [["պետական բյուջեի", None, "2024-02-18T00:00:00"]])) == []


def _names(rows, **kw):
    """{value: name of its column} of the observations the builder makes of a sheet."""
    b, t = SVBuilder(), _table(**kw)
    b.section_names = {}
    out = {o.value: o.dims["variable"] for o in b._table(t, Group(uid=1, section="-", code="-.t"), b._observations(_Context(_cells(rows)), [t]), None, None)}
    return {v: b.dim_values["variable"][x].name_hy if x in b.dim_values["variable"] else None for v, x in out.items()}


def test_a_class_beside_the_name_of_a_substance_is_no_header():
    """Issue 2452, Sheet3: the water of the Akhuryan below Gyumri has the class 4 by phosphates and the class 5 by ammonium."""
    rows = {3: [(0, 8, 1, "ՀՀ գետավազանային ջրերի քիմիական կարգավիճակն ըստ վերահսկվող նյութերի, 2021թ. նոյեմբեր")],
            6: [(0, 1, 2, "Ջրավազանային կառավարման տարածք"), (1, 1, 2, "Գետավազան"), (2, 1, 2, "Ջրային օբյեկտ"), (3, 1, 2, "Դիտակետի համարը"), (4, 1, 2, "Դիտակետի տեղադրությունը"), (5, 2, 1, "Քիմիական կարգավիճակի դասը"),
                (7, 1, 2, "Վերահսկվող նյութեր")],
            7: [(5, 1, 1, "ըստ ցուցանիշի"), (6, 1, 1, "ընդհանրական")],
            8: [(0, 1, 9, "Ախուրյան"), (1, 1, 9, "Ախուրյան"), (2, 1, 6, "Ախուրյան"), (3, 1, 1, 33), (4, 1, 1, "ք.Գյումրիից 0.8 կմ վերև"), (5, 1, 1, 3), (6, 1, 1, 3), (7, 1, 1, "ԹԿՊ5 , արսեն")],
            9: [(3, 1, 3, 34), (4, 1, 3, "ք Գյումրիից 5 կմ ներքև"), (5, 1, 1, 3), (6, 1, 3, 5), (7, 1, 1, "ԹԿՊ5, նիտրիտ իոն, արսեն")],
            10: [(5, 1, 1, 4), (7, 1, 1, "Ֆոսֆատ իոն")], 11: [(5, 1, 1, 5), (7, 1, 1, "Ամոնիում իոն")],
            12: [(3, 1, 1, 35), (4, 1, 1, "Բագարան գյուղից"), (5, 1, 1, 2), (6, 1, 1, 2), (7, 1, 1, "Արսեն, մոլիբդեն")]}
    assert _parts(rows) == []
    assert _names(rows)[2] == "քիմիական կարգավիճակի դասը ընդհանրական"


def test_the_second_name_of_a_row_is_no_header():
    """Issue 1882, Sheet2: "two convictions | 38" beside a name over several rows; the table by marz below has figures
    in the column of these names."""
    rows = {2: [(0, 3, 1, "Դատապարտվածներին առնչվող ցուցանիշներ")], 3: [(0, 3, 1, "մարդ")], 4: [None, None, "Ընդամենը"],
            5: [(0, 2, 1, "Դատապարտվածների թվաքանակը"), (2, 1, 1, 114)], 6: [(0, 1, 3, "Դատապարտվածների թվաքանակը, որոնք ունեցել են"), (1, 1, 1, "մեկ դատվածություն"), (2, 1, 1, 172)],
            7: [None, "երկու դատվածություն", 38], 8: [None, "երեք և ավելի դատվածություն", 73],
            27: [(0, 3, 1, "Դատապարտվածների թվաքանակն ըստ ՀՀ մարզերի")], 29: [None, "Ընդամենը", "նրանցից` կանայք"], 30: ["ք.Երևան", 830, 107],
            31: ["Արագածոտն", 24, 3], 32: ["Արարատ", 219, 11], 33: ["Արմավիր", 222, 24], 34: ["Գեղարքունիք", 161, 4], 35: ["Լոռի", 178, 18]}
    assert [(p.first, p.end) for p in _parts(rows)] == [(27, 36)]


def test_ages_over_years_of_age_are_a_header():
    """Issue 1917, Sheet2: "up to 1.5 | 1.5 to 3 | 3 – 5 | 6 | 7" over "years of age"."""
    rows = {3: [None, "Մսուր-մանկապարտեզ", "Մանկապարտեզ", "Դպրոց-մանկապարտեզ"], 5: ["ք.Երևան", 1284, 30194, 1109],
            22: [None, "Մինչև 1.5", (2, 1, 2, "1.5–ից մինչև 3 տարեկան"), "3 – 5", 6, 7], 23: [None, "տարեկան", None, "տարեկան", "տարեկան", "տարեկան"],
            25: ["ք.Երևան", 20, 3451, 21712, 7389, 15]}
    names = _names(rows)
    assert [names[v] for v in (20, 3451, 21712, 7389, 15)] == ["մինչև 1.5 տարեկան", "1.5–ից մինչև 3 տարեկան", "3 – 5 տարեկան", "6 տարեկան", "7 տարեկան"]


@pytest.mark.parametrize("figures", [["479․28 488․66", "520․74 531․36"], ["487.48", "576.35 577.25"], ["<0.005", "−0.3"], ["−2․18", "0․4"]])
def test_figures_with_other_dots_and_signs_are_no_header(figures):
    """Issue 2307: "479․28 488․66" of two days in a cell, with the Armenian dot, are rates of the dollar, not its name."""
    rows = _under([[None, "1 ԱՄՆ դոլար", "1 ԵՎՐՈ"]], [["10", *figures], ["11", 487.67, 579.01]])
    assert _parts(rows) == [] and _names(rows)[579.01] == "1 եվրո"


def test_days_of_observation_are_no_header():
    """Issue 2599, Sheet4: "07-09" among the days with hail and heat."""
    rows = {1: [(0, 4, 1, "Վտանգավոր օդերևութաբանական երևույթներ, 2023թ. օգոստոս")], 3: ["Մարզ/դիտակայան", "Դիտման օրերը", "Երևույթի անվանումը", "Չափանիշը"],
            4: ["Լոռի/Օձուն", 2, "խոշոր կարկուտ", "տրամագիծ"], 5: ["Կոտայք/Ֆանտան", 4, "ուժեղ անձրև", "ինտենսիվություն"],
            6: ["Տավուշ/Բագրատաշեն", "07-09", "սաստիկ շոգ", "ջերմաստիճան"], 7: ["Տավուշ/Իջևան", 7, "սաստիկ շոգ", "ջերմաստիճան"]}
    assert _parts(rows) == []
    assert _names(rows) == dict.fromkeys((2, 4, 7), "դիտման օրերը")


def test_of_them_over_the_whole_table_is_a_name_of_rows():
    """Issue 2747, Sheet31: deaths by cause in 2024; the line "of them by the main causes" does not end the title."""
    rows = {0: [(0, 5, 1, "Մահացությունն ըստ մահվան հիմնական պատճառների,  2024թ.")],
            1: [(0, 1, 2, "Մահացության պատճառները"), (1, 2, 1, "Բացարձակ թվաքանակ, մարդ"), (3, 2, 1, "Ցուցանիշը, 100 000 բնակչի հաշվով")],
            2: [(c, 1, 1, x) for c, x in enumerate(("Տղամարդիկ", "Կանայք") * 2, 1)],
            3: ["Մահացածներ,  ընդամենը", 13139, 12296, 916.4, 768.5], 4: [(0, 5, 1, "այդ թվում`ըստ  մահվան հիմնական պատճառների.")],
            5: ["Չարորակ նորագոյացություններից", 2858, 2326, 199.3, 145.4]}
    out = _built(rows, period_start=date(2025, 1, 1), period_end=date(2025, 6, 30))
    assert out[2858][2:4] == out[13139][2:4] == (date(2024, 1, 1), date(2024, 12, 31))
    assert _names(rows)[2858] == _names(rows)[13139]


def test_a_line_that_is_all_the_name_holds_for_the_shares_too():
    """Issue 2154, Sheet6: "by the former method" over all columns, then "%"."""
    rows = {6: [(1, 2, 1, "1 000 մարդ")], 7: [(0, 3, 1, "Հաշվարկն ըստ ՆԱԽԿԻՆ մեթոդաբանության")], 8: ["ԱԹ1. Գործազրկություն", 228.4, 225.9],
            15: [(1, 2, 1, "%")], 16: ["ԱԹ1. Գործազրկության մակարդակ", 19, 17.8]}
    names = _names(rows, unit="1 000 մարդ")
    assert names[19] == names[228.4] and _built(rows, unit="1 000 մարդ")[19][1] == "pct"


INDEXES = {  # issue 2210, section 111: the indicator of economic activity by month
    4: [(0, 5, 1, "Տնտեսական ակտիվության ցուցանիշը")],
    6: ["Ամիսները", "Շղթայա-կապ \nինդեքսներ, \n%\n 2016=1001", "Շղթայա-կապ \nինդեքս-ներ, \n%\n 2017=1001", "Նախորդ ամսվա նկատ-մամբ, %"],
    9: [1, 2, 4, 5], 10: [(0, 4, 1, "2018թ.")], 11: ["Հունվար", 76, 70.5, 53.3], 12: ["Փետրվար", 81.5, 75.6, 107.3], 20: ["Հոկտեմբեր", 135.8, 126, 95.1],
    23: [(0, 4, 1, "2019թ.")], 24: ["Հունվար", 80.4, 74.6, 53.1], 25: ["Փետրվար", 87.8, 81.6, 109.2]}


def _references(rows, **kw):
    b, t = SVBuilder(), _table(**kw)
    b.section_names = {}
    return {o.value: (o.indicator, o.dims.get("reference"), o.period_start) for o in b._table(
        t, Group(uid=1, section="-", code="-.t"), b._observations(_Context(_cells(rows)), [t]), None, None)}


def test_the_base_year_of_an_index_is_the_whole_year():
    """Not February 2021 or January-September 2016 for the months under "2016=100 | 2018"; and October of 2018 is no
    month after the issue."""
    out = _references(INDEXES, title="Տնտեսական ակտիվության ցուցանիշը", period_start=date(2019, 1, 1), period_end=date(2019, 9, 30))
    assert out[81.5] == ("pct_ref", "2016-01..2016-12", date(2018, 2, 1)) and out[75.6] == ("pct_ref", "2017-01..2017-12", date(2018, 2, 1))
    assert out[87.8] == ("pct_ref", "2016-01..2016-12", date(2019, 2, 1)) and out[81.6][1] == "2017-01..2017-12"
    assert out[135.8] == ("pct_ref", "2016-01..2016-12", date(2018, 10, 1)) and out[107.3][::2] == ("pct_prev", date(2018, 2, 1))


@pytest.mark.parametrize("line", ["իրական ծավալի ինդեքսները,%", "իրական ծավալի ինդեքսները"])
def test_the_quarters_of_an_index_are_not_those_of_its_base_year(line):
    """Issue 1927, section 112: "2014=100 | I quarter" in the lower table of 2016."""
    quarters = [(c, 1, 1, f"{x} եռամսյակ²") for c, x in enumerate(("I", "II", "III", "IV"), 1)]
    rows = {0: [(0, 6, 1, "ՀՆԱ-ի 2016թ. վերանայված ցուցանիշը")], 2: [(1, 5, 1, "Մլն.դրամ")], 3: [*quarters, (5, 1, 1, "2016 թվական²")],
            5: ["Վերջնական սպառման ծախսեր", 920527.2, 1065739.5, 1298330.5, 1329395.1, 4613992.3], 39: [(0, 6, 1, line)],
            40: [(1, 5, 1, "2014=100*")], 41: [*quarters, (5, 1, 1, "2016 թվական²")], 43: ["Վերջնական սպառման ծախսեր", 73.7, 85.5, 105.6, 108.8, 93.4]}
    out = _references(rows, title=rows[0][0][3], period_type="month", period_start=date(2017, 5, 1), period_end=date(2017, 5, 31))
    assert out[73.7] == ("pct_ref", "2014-01..2014-12", date(2016, 1, 1)) and out[108.8] == ("pct_ref", "2014-01..2014-12", date(2016, 10, 1))
    assert out[93.4] == ("pct_ref", "2014-01..2014-12", date(2016, 1, 1)) and out[1065739.5] == ("value", None, date(2016, 4, 1))


def test_a_row_of_years_with_a_mark_is_a_header():
    """Issue 2197: "2015◊ | 2016◊ | 2017", one of the years a number, over the product per head by marz."""
    years = [None, "2015◊", "2016◊", 2017, "2015◊", "2016◊", 2017]
    rows = {2: [(0, 7, 1, "ՀՆԱ-ն ըստ ՀՀ մարզերի և Երևան քաղաքի")],
            4: [(0, 1, 2, "ՀՀ մարզեր"), (1, 3, 1, "Ներքին արդյունք, մլն. դրամ"), (4, 3, 1, "Ներքին արդյունքի կառուցվածքը, %")], 5: years,
            6: ["Ընդամենը ՀՀ", 5043633.2, 5067293.5, 5564493.3, 100, 100, 100], 7: ["ք.Երևան", 2942949.2, 2994282, 3286842.6, 58.4, 59.1, 59.2],
            19: [(0, 7, 1, "ՀՆԱ-ն բնակչության մեկ շնչի հաշվով ըստ ՀՀ մարզերի և Երևան քաղաքի")],
            21: [(0, 1, 2, "ՀՀ մարզեր"), (1, 3, 1, "Ներքին արդյունքը բնակչության մեկ շնչի հաշվով, դրամ1"),
                 (4, 3, 1, "Ներքին արդյունքը մեկ շնչի հաշվով՝ միջին հանրապետականի նկատմամբ, %")], 22: years,
            23: ["Ընդամենը ՀՀ", 1678637.2, 1693444.3, 1867655.7, 100, 100, 100], 24: ["ք.Երևան", 2738366, 2782194.2, 3049584.9, 163.1, 164.3, 163.3]}
    out = _built(rows, title=rows[2][0][3], period_type="month", period_start=date(2019, 8, 1), period_end=date(2019, 8, 31))
    assert not {2015, 2016, 2017} & set(out)
    assert [out[v][1:3] for v in (1678637.2, 1693444.3, 1867655.7)] == [("amd", date(y, 1, 1)) for y in (2015, 2016, 2017)]
    assert [out[v][1:3] for v in (163.1, 164.3, 163.3)] == [("pct", date(y, 1, 1)) for y in (2015, 2016, 2017)]
    # a figure that looks like a year stands under names, not among years
    crossed = _under([["Երկիրը", "Մուտք", "Ելք"]], [["Մոլդովա", 1952, None], ["Չինաստան", 1985, 1930]])
    assert _parts(crossed) == []


def test_the_years_hold_for_the_figures_by_the_new_method():
    """Issue 2144, Sheet7: "by the former method", then "by the new method" with the units printed again, under one line of years."""
    rows = {4: [None, "2017թ.", "2018թ.", "2017թ.", "2018թ."], 5: [(0, 5, 1, "Հաշվարկն ըստ ՆԱԽԿԻՆ մեթոդաբանության")], 6: [(1, 2, 1, "1 000 մարդ"), (3, 2, 1, "%")],
            7: ["ԱԹ1. Գործազրկություն", 219, 208.4, 17.8, 16.3], 14: [(0, 5, 1, "Հաշվարկն ըստ ՆՈՐ մեթոդաբանության")], 15: [(1, 2, 1, "1 000 մարդ"), (3, 2, 1, "%")],
            16: ["ԱԹ1. Գործազրկություն", 236.5, 234, 20.7, 20.4]}
    out = _built(rows, period_type="month", period_start=date(2019, 2, 1), period_end=date(2019, 2, 28))
    assert {v: (x[1], x[2].year) for v, x in out.items()} == {
        219: ("th_persons", 2017), 208.4: ("th_persons", 2018), 17.8: ("pct", 2017), 16.3: ("pct", 2018),
        236.5: ("th_persons", 2017), 234: ("th_persons", 2018), 20.7: ("pct", 2017), 20.4: ("pct", 2018)}
    names = _names(rows)
    assert names[219] == names[16.3] != names[236.5] == names[20.4]


def test_dots_of_the_armenian_keyboard_are_no_header():
    """Issue 2497: "Malatia-Sebastia | zone 5 | ․․․ | ․․․ | ․․․" among the prices of the flats of Yerevan."""
    rows = _under([["Գոտի", "Բնակարանների շուկայական միջին գները", None], [None, "2021թ. II կիսամյակ", "2022թ. I կիսամյակ"]],
                  [["8 գոտի", 282500, 280400], ["5 գոտի", "․․․", "․․․"], ["6 գոտի", 317300, 335700]])
    assert _parts(rows) == []


def test_the_year_over_all_columns_holds_below_a_line_of_units():
    """Issue 2007, Sheet8: "%" is printed again under the second title, "2017" only in the header above."""
    rows = {1: [(0, 4, 1, "Սպառողական գների ինդեքսը Հայաստանի Հանրապետությունում")], 2: [(0, 4, 1, "%")], 3: [(0, 1, 3, "Անհատական սպառում"), (1, 3, 1, "2017թ.")],
            4: [(1, 2, 1, "դեկտեմբերը"), (3, 1, 2, "հունվար-դեկտեմբերը 2016թ. հունվար-դեկտեմբերի նկատմամբ")],
            5: [(1, 1, 1, "2017թ. նոյեմբերի նկատմամբ"), (2, 1, 1, "2016թ. դեկտեմբերի նկատմամբ")], 6: ["Սպառողական գների ինդեքս-ընդամենը", 101.5, 102.6, 101],
            21: [(0, 4, 1, "Սպառողական գների ինդեքսի փոփոխությունները ըստ սպառման հիմնական խմբերի")], 22: [(0, 4, 1, "%")], 23: ["սպառման ապրանքներ", 102.2, 104.2, 102.1]}
    out = _built(rows, title=rows[1][0][3], unit="%", period_start=date(2017, 1, 1), period_end=date(2017, 12, 31))
    assert out[102.1][:4:2] == out[101][:4:2] == ("pct_yoy", date(2017, 1, 1))
    assert out[102.2][:4:2] == ("pct_prev", date(2017, 12, 1)) and out[104.2][:4:2] == ("pct_yoy", date(2017, 12, 1))


def test_a_ratio_of_two_years_ends_the_line_of_a_year():
    """Issue 2464, Sheet5: "2021" over the wages by month, "%, to the previous month", "%, 2021 / 2020", then "2022" and drams again."""
    rows = {7: [(1, 2, 1, "դրամ")], 8: [None, "պետական", "ոչ պետական"], 9: [(1, 2, 1, 2021)], 10: ["Հունվար", 164252, 206451], 11: ["Փետրվար", 166818, 203807],
            22: [(0, 3, 1, "%,  նախորդ ամսվա նկատմամբ")], 23: ["Հունվար", 72.6, 90], 24: ["Փետրվար", 101.6, 98.7],
            35: [(0, 3, 1, "%, 2021թ. / 2020թ.")], 36: ["Հունվար", 102.4, 100.2], 37: ["Փետրվար", 102.3, 102.7],
            48: [(0, 3, 1, 2022)], 49: ["Հունվար1", 172663, 218834], 50: [(0, 3, 1, "%, 2022թ. / 2021թ.")], 51: ["Հունվար1", 105.1, 106]}
    out = _built(rows, title="Միջին ամսական անվանական աշխատավարձն, 2021-2022թթ. ամիսներով", unit="դրամ", period_type="month",
                 period_start=date(2022, 1, 1), period_end=date(2022, 1, 31))
    assert out[72.6][:4:2] == ("pct_prev", date(2021, 1, 1))  # not January of the issue
    assert out[101.6][:4:2] == ("pct_prev", date(2021, 2, 1)) and out[102.7][:4:2] == ("pct_yoy", date(2021, 2, 1))
    assert out[172663][:3] == ("value", "amd", date(2022, 1, 1)) and out[106][:4:2] == ("pct_yoy", date(2022, 1, 1))


def test_the_title_above_the_parts_of_a_table():
    """Issue 2733: "Readers by marz, 2024", a gap, "ա) total" and, further down, "բ) women" alone; the footnote of the
    first table names 2023."""
    header = [[(1, 1, 2, "Ընդամենը, մարդ"), (2, 2, 1, "այդ թվում` ըստ տարիքի")], [(2, 1, 1, "15 և ցածր"), (3, 1, 1, "64 և բարձր")]]
    rows = {4: [(0, 4, 1, "Հանրային գրադարանների քանակն, ըստ ՀՀ մարզերի, 2024թ.")], 11: ["", "Ընդամենը, միավոր", "քաղաք", "գյուղ"], 14: ["Արագածոտն", 65, 5, 60],
            73: [(0, 4, 1, "Ընթերցողների թվաքանակն ու հաճախումների քանակն\n ըստ ՀՀ մարզերի և Երևան քաղաքի, 2024թ.")], 75: ["ա) ընդամենը"], 77: header[0],
            78: header[1], 79: ["Հանրապետական", 109654, 23008, 5394], 93: ["բ) նրանցից` կանայք"], 95: header[0], 96: header[1], 97: ["Հանրապետական", 76481, 13538, 3821],
            110: [(0, 4, 1, "Գրադարանների աշխատողներ")], 112: ["", "Աշխատողներ", "կանայք", "տղամարդիկ"], 113: ["Արագածոտն", 71, 68, 3]}
    whole = "Ընթերցողների թվաքանակն ու հաճախումների քանակն ըստ ՀՀ մարզերի և Երևան քաղաքի, 2024թ."
    assert [p.title for p in _parts(rows)] == [f"{whole} ա) ընդամենը", f"{whole} բ) նրանցից` կանայք", "Գրադարանների աշխատողներ"]
    out = _built(rows, title=rows[4][0][3] + " [2] նախորդ՝ 2023թ. համապատասխան ցուցանիշների նկատմամբ")
    year = (date(2024, 1, 1), date(2024, 12, 31))
    assert out[109654][2:4] == out[5394][2:4] == out[76481][2:4] == year


def test_the_unit_over_the_header_holds_below_a_line_of_a_section():
    """Issue 2655, section 5110: "units" over "Total", then "Standards" and further down "Assessment of conformity"."""
    rows = {3: [(0, 2, 1, "Ստանդարտացման, համապատասխանության գնահատման գործունեության հիմնական ցուցանիշները")], 6: [None, "միավոր"], 7: [None, "Ընդամենը"],
            8: [(0, 2, 1, "Ստանդարտացում")], 9: ["Ընդունված և գործողության մեջ դրված ստանդարտներ", 241], 12: ["միջպետական ստանդարտների", 232],
            16: [(0, 2, 1, "Համապատասխանության գնահատում")], 17: ["Տրված համապատասխանության սերտիֆիկատներ", 123], 19: ["ներմուծվող արտադրանքի", 83]}
    out = _built(rows, title=rows[3][0][3])
    assert {out[v][1] for v in (241, 232, 123, 83)} == {"units"}
    assert _names(rows)[123] != _names(rows)[241]
    # "%" over the header is no unit of the figures below
    [part] = _parts(rows | {6: [None, "%, նախորդ տարվա նկատմամբ"]})
    assert part.unit is None


def _word(blocks, header, **kw):
    """{value: start of its period} of a Word table: ``blocks`` of rows with a gap for a row without figures."""
    b, t = SVBuilder(), _table(source="docx", sheet_name=None, **kw)
    b.section_names = {}
    obs = [{"table_id": 1, "row": 20 * i + j, "col": c, "row_label": label, "row_label_alt": None, "row_group": None, "row_label_inherited": False,
            "col_label": header[c - 1], "value": v, "value_text": str(v)}
           for i, block in enumerate(blocks) for j, (label, *values) in enumerate(block) for c, v in enumerate(values, 1)]
    return {o.value: o.period_start for o in b._table(t, Group(uid=1, section="-", code="-.t"), obs, None, None)}


def test_two_blocks_of_months_are_those_of_two_years():
    """Issue 1681, table 7: the months of 2014 and, under a row "2015", those of 2015; the header names 2014 alone."""
    blocks = [[("Հունվար", 102.8, 105.3), ("Փետրվար", 98.8, 97.8)], [("Հունվար", 102.5, 104.8), ("Փետրվար", 99.9, 99.1)]]
    header = ["Ընդամենը | նախորդ ամսվա նկատմամբ | 2014թ.", "այդ թվում` | պարենային ապրանքներ | նախորդ ամսվա նկատմամբ | 2014թ."]
    kw = {"title": "Սպառողական գների ինդեքսը 2014-2015թթ. հունվար-հունիսին %", "period_start": date(2015, 1, 1), "period_end": date(2015, 6, 30)}
    out = _word(blocks, header, **kw)
    assert out[102.8] == out[105.3] == date(2014, 1, 1) and out[98.8] == date(2014, 2, 1)
    assert out[102.5] == out[104.8] == date(2015, 1, 1) and out[99.1] == date(2015, 2, 1)


def test_blocks_of_months_under_columns_of_years():
    """Issue 1817, section 142: wages of all, of state and of other organisations under "2015 | 2016": three blocks of the
    same years. January 2012 below the months of "2010 | 2011" is of the next one
    (issue 1324)."""
    blocks = [[("Հունվար", 100.0 * i + 1, 100.0 * i + 2)] for i in (1, 2, 3)]
    out = _word(blocks, ["Ընդամենը | 2015թ.", "Ընդամենը | 2016թ."], title="Միջին ամսական անվանական աշխատավարձը, դրամ", period_start=date(2016, 1, 1),
                period_end=date(2016, 9, 30))
    assert {v: d.year for v, d in out.items()} == {101: 2015, 102: 2016, 201: 2015, 202: 2016, 301: 2015, 302: 2016}
    out = _word([[("Հունվար", 1.5, 2.5), ("Փետրվար", 3.5, 4.5)], [("Հունվար", 5.5)]], ["Ընդամենը | 2010թ.", "Ընդամենը | 2011թ."],
                title="Միջին ամսական անվանական աշխատավարձը, դրամ", period_type="month", period_start=date(2012, 1, 1), period_end=date(2012, 1, 31))
    assert {v: d.year for v, d in out.items()} == {1.5: 2010, 2.5: 2011, 3.5: 2010, 4.5: 2011, 5.5: 2012}
    # issue 195, whose title is a piece of the text: "1915" of 51915 drams
    out = _word([[("Հունվար- մարտ", 31.5)], [("Հունվար- մարտ", 41.5)]], ["Ընդամենը | 2003թ., դրամ"], title="համապատասխանաբար, 51915 դրամ և աճել",
                period_start=date(2004, 1, 1), period_end=date(2004, 6, 30))
    assert {v: d.year for v, d in out.items()} == {31.5: 2003, 41.5: 2004}


def test_two_times_is_a_figure():
    """"2.3 times" in three languages over three rows (issue 1833, 3.4, housing by marz)."""
    assert _parts(_under([[None, "2011", "2012"]], [["Գեղարքունիք", "2.3 անգ.", "14.2անգ."], [None, "times", "times"], [None, "раза", "раза"]])) == []


def test_the_unit_of_a_table_stands_by_its_title():
    """Issue 1833: "% to total" of a chart stands 32 rows above the title of 4.1. In issue 2863 (section 540) "drams"
    stand over the first line of a header that reads like a title."""
    chart = [["Շինարարության վերարտադրական կառուցվածքը,"], [(1, 2, 1, "ընդամենի նկատմամբ, %")], [None], [None]]
    header = [["Բնակելի շենքերի գործարկումը"], [None], [None, "շենքերի քանակը", "մակերեսը"]]
    part = _parts(_under([[None, "2014", "2015"]], chart, header))[-1]
    assert (part.title, part.unit) == ("Բնակելի շենքերի գործարկումը", None)
    part = _parts(_under([[None, "2014", "2015"]], [[None], [(1, 2, 1, "դրամ")], ["1 քմ պայմանագրային գների գնային սահմանները"],
                                                    [None, "նվազագույն գին", "առավելագույն գին"]]))[-1]
    assert part.unit == "դրամ"


def test_the_unit_holds_until_the_next_one_or_the_next_title():
    parts = _parts(_under([[None, "2014", "2015"]], [["Պայմանագրերի քանակը"], [(1, 2, 1, "միավոր")], [None, "Գնված", "Վաճառված"]],
                          [[(1, 2, 1, "%, նախորդ ամսվա նկատմամբ")]], [[(1, 2, 1, "մարդ")]], [["Բնակելի շենքերի գործարկումը"], [None, "Ընդամենը", "Քաղաքներ"]]))
    assert [(p.title, p.unit) for p in parts] == [("Պայմանագրերի քանակը", "միավոր"), ("Պայմանագրերի քանակը", None),
                                                  ("Պայմանագրերի քանակը", "մարդ"), ("Բնակելի շենքերի գործարկումը", None)]


LIFE = {  # issue 2178, section 510: the population and, under the same names of the columns, the life expectancy
    6: ["1. Մշտական բնակչության թվաքանակն ըստ սեռի"], 7: ["1 000 մարդ"], 8: [None, "Ամբողջ բնակչությունը", "Կին", "Տղամարդ"],
    9: ["2017թ. հուլիսի 1-ի դրությամբ", 2979.9, 1562.2, 1417.7], 10: ["2018թ. հուլիսի 1-ի դրությամբ", 2969.8, 1561.5, 1408.3],
    13: ["2. ՀՀ բնակչության կյանքի սպասվող տևողությունը հաշվարկված ծննդից, ըստ սեռի 2017թ."], 14: [None, None, None, "տարի"],
    15: [None, "Ամբողջ բնակչությունը", "Կին", "Տղամարդ"], 16: ["Հայաստանի Հանրապետություն", 75.4, 78.7, 71.9], 17: ["Քաղաքային", 75.6, 78.8, 72]}


def test_a_table_with_the_names_of_the_one_above_and_its_own_title():
    out = _built(LIFE, title="1. Մշտական բնակչության թվաքանակն ըստ սեռի", unit="1 000 մարդ", period_start=date(2019, 1, 1), period_end=date(2019, 6, 30))
    assert out[75.4][:4] == out[72][:4] == ("value", "-", date(2017, 1, 1), date(2017, 12, 31))  # years of life, not thousands of people
    assert _labels(LIFE)[71.9] == "Տղամարդ"  # "years" stand over the last column only


def test_a_unit_at_the_edge_under_the_last_line_of_the_title():
    """Issue 2507: "b) of them women", "persons" over the last column. In issue 1711 "at the end of the month" stands there."""
    header = [None, "Ընդամենը", "0-14 տարեկան", "15-17 տարեկան"]
    out = _parts(_under([header], [[(0, 2, 1, "բ) այդ թվում կանայք/աղջիկներ")], [None, None, None, "մարդ"], header]))[-1]
    assert out.labels == {1: "Ընդամենը", 2: "0-14 տարեկան", 3: "15-17 տարեկան"} and out.unit == "մարդ"
    out = _parts(_under([header], [["Հաճախորդների քանակը"], [None, None, None, "ամսվա վերջի դրությամբ"], [None, "մարտ", "մայիս", "հուլիս"]]))[-1]
    assert out.labels == {1: "մարտ", 2: "մայիս", 3: "հուլիս"} and out.unit is None


def test_a_line_with_a_measure_inside_a_lower_header():
    """Issue 2161, section 142: "1 employee and more", "%, 2019 / 2018" over all columns, "total | state"."""
    top = [[None, (1, 2, 1, "1 և ավելի աշխատող"), (3, 2, 1, "որից՝ 50 և ավելի աշխատող")], [(1, 4, 1, "դրամ")], [None, "ընդամենը", "պետական", "ընդամենը", "պետական"]]
    out = _built(_under(top, [top[0], [(1, 4, 1, "%, 2019թ. / 2018թ.")], top[2]]), title="Միջին ամսական աշխատավարձը", unit="դրամ",
                 period_start=date(2019, 1, 1), period_end=date(2019, 4, 30))
    assert out[1010][0] == out[1040][0] == "pct_yoy" and out[410][1] == "amd"
    assert out[1010][4] != out[1030][4]  # of all organisations and of the large ones


def test_the_months_of_a_lower_table_have_its_year():
    """Issue 1882, section 580: the level of Sevan up to "30.11.2016", then the water that came in, "January" of 2017."""
    rows = {1: ["Ջրամբարների լցվածությունը, 2017թ. հունվարի վերջի դրությամբ"], 3: [None, "Մակարդակի նիշը, մ", "Տարբերությունը, սմ"],
            4: ["31.01.2017թ.", 1900.45, -1], 5: ["31.12.2016թ.", 1900.46, -3], 6: ["30.11.2016թ.", 1900.49, -2],
            8: ["Արփա-Սևան ջրատարով Սևանա լիճ մուտք գործած ջրի ծավալը"], 9: [None, "մլն. մ3", "մլն. մ3"], 10: [None, "Ընդամենը", "Օրական"], 11: ["Հունվար", 2.63, 0.08]}
    out = _built(rows, title=rows[1][0], period_type="month", period_start=date(2017, 1, 1), period_end=date(2017, 1, 31))
    assert out[2.63][2:4] == (date(2017, 1, 1), date(2017, 1, 31))


def test_two_years_compared_over_the_months():
    """Issue 2640, section 142: "%, 2023 / 2022" over January is January against January."""
    rows = {3: [None, "2022թ., դրամ", "2023թ., դրամ", "%, 2023թ. / 2022թ."], 4: ["Հունվար", 148260, 159670, 107.7], 5: ["Փետրվար", 150100, 162300, 108.1]}
    out = _built(rows, title="Միջին ամսական անվանական աշխատավարձը սոցիալական ոլորտում", period_start=date(2023, 1, 1), period_end=date(2023, 2, 28))
    assert out[108.1][:4] == ("pct_yoy", "-", date(2023, 2, 1), date(2023, 2, 28)) and out[150100][2] == date(2022, 2, 1)


def test_a_row_with_a_year_of_its_own():
    rows = {0: [None, "Ընդամենը | 2014թ."], 1: ["Հունվար", 102.5], 2: ["Փետրվար", 103.5], 3: ["2013թ. դեկտեմբեր", 101.5]}
    out = _built(rows, title="Գների ինդեքսը 2014թ.", unit="մլն դրամ", period_start=date(2014, 1, 1), period_end=date(2014, 2, 28))
    assert out[101.5][2] == date(2013, 12, 1) and out[103.5][2] == date(2014, 2, 1)


def test_a_year_over_a_block_of_rows():
    """Issue 1833, "Construction organisations by the number of the employed": the years stand over the rows."""
    rows = {**_under([[None, "2014", "2015"]]), 7: ["Բաշխումն ըստ աշխատողների թվի"], 8: [None, "Շինարարական կազմակերպություններ", "Աշխատողներ, մարդ"],
            9: ["2013"], 10: ["Ընդամենը", 803, 17983], 11: ["մինչև 5 մարդ", 325, 809], 12: ["2014"], 13: ["Ընդամենը", 804, 17984], 14: ["մինչև 5 մարդ", 326, 810]}
    out = _built(rows, title="Շինարարություն", period_type="years", period_start=date(2011, 1, 1), period_end=date(2015, 12, 31))
    assert {v: out[v][2].year for v in (17983, 809, 17984, 810)} == {17983: 2013, 809: 2013, 17984: 2014, 810: 2014}


def test_years_written_as_figures():
    """"Construction in Armenia, 2011-2015" (issue 1833), 2.3: the header of 2.2 has five years beside the names of the rows too."""
    rows = _under([["Ֆինանսավորման աղբյուրներ", 2011, 2012, 2013]], [["2.3. Գործարկված հիմնական միջոցների ինդեքսները"], [(1, 3, 1, "նախորդ տարվա նկատմամբ, %")],
                                                                       ["Ֆինանսավորման աղբյուրներ", 2012, 2013, 2014]])
    out = _built(rows, title="Շինարարություն", unit="մլն դրամ", period_type="years", period_start=date(2011, 1, 1), period_end=date(2015, 12, 31))
    assert out[110][:3] == ("value", "mln_amd", date(2011, 1, 1)) and out[830][:3] == ("pct_yoy", "-", date(2014, 1, 1))
    assert not {2011, 2012, 2013, 2014} & set(out)


def test_two_figures_like_years_are_no_header():
    """Those who crossed the border by country (issue 2629): "2011 | 2011" of 2023."""
    rows = {0: [None, "Մուտք", "Ելք"], 1: ["Մոլդովա", 20993, 21283], 2: ["Չեխիա", 2011, 2011], 3: ["Ճապոնիա", 1644, 1618], 4: ["Սլովենիա", 1621, 1606]}
    assert _parts(rows) == []
    assert _built(rows, period_start=date(2023, 1, 1), period_end=date(2023, 11, 30))[1621][2].year == 2023
    assert _parts({**rows, 2: ["Չեխիա", 2011, 2014]}) == []
    grid = to_grid("sheet", _cells(_under([[None, "2023", "2024"]], [["Չեխիա", 2033, 2034]])))
    assert lower_tables(grid, normalise(grid), 2024) == [] != lower_tables(grid, normalise(grid), 2034)  # nor years to come


def test_a_table_that_goes_on():
    rows = _under([[None, "2019", "2020"]], [[(2, 1, 1, "(շարունակություն, continued)")], [None, (1, 2, 1, "Միս")], [None, "2019", "2020"]])
    assert _labels(rows)[820] == "Միս | 2020"


def test_the_sheets_read_again_from_their_cells(tmp_path):
    """Those with text over the columns between two rows with figures, or with a figure over several columns."""
    sheets = {1: _under([[None, "2023", "2024"]], [[None, "2024", "2025"]]), 2: _under([[None, "2023", "2024"]], [["այդ թվում`"]]),
              3: {0: [None, "2023", "2024"], 1: ["Երևան", (1, 2, 1, 5.5)]}, 4: _under([[None, "2023", "2024"]]), 5: _under([[None, "2023", "2024"]])}
    cells = [{**c, "sha256": "a", "run_id": "r", "table_no": n} for n, rows in sheets.items() for c in _cells(rows)]
    for dataset, records in (("cells", cells), ("documents", [{"sha256": "a", "run_id": "r"}])):
        (tmp_path / dataset).mkdir()
        pq.write_table(pa.Table.from_pylist(records), tmp_path / dataset / "part-0.parquet")
    context = Context.__new__(Context)
    context.paths, context._parts = SimpleNamespace(staging=tmp_path), None
    tables = [{"sha256": "a", "run_id": "r", "table_no": n, "table_id": n} for n in sheets]
    assert {c["table_id"] for c in context.staging_cells(tables[4:], tables[:4])} == {1, 3, 5}  # 5 is asked for whole


# ------------------------------------------------------------------ the numbers of the columns

def test_the_columns_of_a_lower_table_are_numbered_anew():
    obs = {o["value"]: o for o in SVBuilder()._observations(_Context(_cells(PENSIONS)), [_table()])}
    assert obs[28482]["col"] == NEXT + 6 and obs[28482]["source_col"] == 6 and obs[25034]["col"] == 6 and "source_col" not in obs[25034]


def test_the_place_of_a_figure_is_that_of_its_cell():
    b, t = SVBuilder(), _table(title="Կենսաթոշակառուների թվաքանակը")
    b.section_names = {}
    out = {o.value: (o.source_row, o.source_col) for o in b._table(
        t, Group(uid=1, section="-", code="-.t"), b._observations(_Context(_cells(PENSIONS)), [t]), None, None)}
    assert out[28482] == (19, 6) and out[25034] == (9, 6)


# ------------------------------------------------------------------ periods of the lower tables

def test_the_days_over_the_columns_of_a_lower_table():
    """Issue 2389, section 320: the contracts in force at the end of the year and of the quarter."""
    rows = {3: ["մլն դրամ"], 4: [None, "2020թ.", "2021թ."], 5: [None, "տարեկան", "I եռամսյակ"], 6: ["Ապահովագրավճարներ", 44687, 16491.4],
            9: ["անձնական", 14269.8, 8056.2], 23: ["ժամանակահատվածի վերջի դրությամբ, մլն դրամ"], 24: [None, "31.12.2020թ.", "31.03.2021թ."],
            25: ["Գործող պայմանագրերով ապահովագրական գումարներ", 35446877.4, 36260646.8], 27: ["անձնական", 1.5, 2.5]}
    out = _built(rows, title="Ապահովագրական ընկերությունների գործունեությունը 2021 թվականի I եռամսյակում", unit="մլն դրամ",
                 period_start=date(2021, 1, 1), period_end=date(2021, 4, 30))
    assert out[16491.4][1:4] == ("mln_amd", date(2021, 1, 1), date(2021, 3, 31))
    assert out[35446877.4][1:4] == ("mln_amd", date(2020, 1, 1), date(2020, 12, 31))
    assert out[36260646.8][1:4] == ("mln_amd", date(2021, 1, 1), date(2021, 3, 31))  # not 2021 as a whole
    assert out[36260646.8][4] == out[35446877.4][4]  # the day is no part of the variable


@pytest.mark.parametrize("label, months", [
    ("31.03.2021թ.", (2021, 1, 3)), ("31.12.2020թ.", (2020, 1, 12)), ("01.10.2017-31.10.2017", (2017, 10, 10)), ("2021թ.", (2021, 1, 12))])
def test_a_day_stands_for_the_months_up_to_it(label, months):
    out = SVBuilder()._column_periods({NEXT + 1: label}, 2021, date(2021, 12, 31))
    assert [(p.year, p.m1, p.m2) for p in out[NEXT + 1][1]] == [months]


def test_a_month_after_the_issue_is_that_of_the_year_before():
    cols = {NEXT + 1: "դեկտեմբեր", NEXT + 2: "հունվար"}
    lower, top = (SVBuilder()._column_periods(cols, 2021, end) for end in (date(2021, 1, 31), None))
    assert [(p.year, p.m1) for c in cols for p in lower[c][1]] == [(2020, 12), (2021, 1)]
    assert top[NEXT + 1][1][0].year == 2021  # the header at the top is read as it was


def test_a_quarter_over_two_rows_of_a_lower_header():
    """Issue 2837, section 112: "II | quarter" without a year is a quarter of the year of the issue."""
    rows = _under([[None, "2024", "2025"]], [[None, (1, 2, 1, "ընթացիկ գներով, մլն. դրամ")], [None, "I", "II"], [None, "եռամսյակ", "եռամսյակ"]])
    out = _built(rows, title="Համախառն ներքին արդյունքը, 2025թ.")
    assert out[810][1:4] == ("mln_amd", date(2025, 1, 1), date(2025, 3, 31)) and out[820][2:4] == (date(2025, 4, 1), date(2025, 6, 30))


def test_a_quarter_over_the_columns_of_years():
    """Issue 2849, section 142: wages by quarters, one under another."""
    rows = {3: ["ՏԳՏԴ (խմբ.2)", "2025թ., դրամ", "2026թ., դրամ", "%, 2026թ. / 2025թ."], 4: [(0, 4, 1, "I եռամսյակ")],
            5: ["A - S", 298879, 307631, 102.9], 6: ["A", 208141, 221794, 106.5], 7: ["B - E", 266293, 285699, 107.2],
            10: [(0, 4, 1, "II եռամսյակ")], 11: ["A - S", 290446, 313848, 108.1], 12: ["A", 203426, 211032, 103.7], 13: ["B - E", 286598, 311058, 108.5]}
    out = _built(rows, title="Միջին ամսական անվանական աշխատավարձը", period_start=date(2026, 1, 1), period_end=date(2026, 9, 30))
    assert out[298879][2:4] == (date(2025, 1, 1), date(2025, 3, 31)) and out[307631][2:4] == (date(2026, 1, 1), date(2026, 3, 31))
    assert out[290446][2:4] == (date(2025, 4, 1), date(2025, 6, 30)) and out[313848][1:4] == ("amd", date(2026, 4, 1), date(2026, 6, 30))
    assert out[108.1][0] == "pct_yoy" and out[108.1][2:4] == (date(2026, 4, 1), date(2026, 6, 30))


def test_a_roman_quarter_of_two_years_compared():
    """Issue 2236, section 141: "2019 / 2018 | III | %", and lower "2019 / 2018 | III | + / -"."""
    rows = {0: [None, (1, 2, 1, "2018թ."), (3, 2, 1, "2019թ."), (5, 2, 1, "2019թ. / 2018թ.")], 1: [None, "II", "III", "II", "III", "II", "III"],
            2: [None, (1, 4, 1, "1 000 մարդ"), (5, 2, 1, "%")], 3: ["Գործազրկություն", 236.4, 233.7, 207.2, 216.9, 87.6, 92.8],
            4: ["Թերզբաղվածություն", 263.9, 254.4, 219.4, 232, 83.1, 91.2], 5: [None, (1, 4, 1, "%"), (5, 2, 1, "+ / -")],
            6: ["Գործազրկության մակարդակ", 20.2, 20.1, 17.7, 18, -2.5, -2.1], 7: ["Թերզբաղվածության մակարդակ", 3, 2.2, 1.3, 1.5, -1.7, -0.7]}
    out = _built(rows, title="Աշխատուժի թերօգտագործում", period_type="year", period_start=date(2019, 1, 1), period_end=date(2019, 12, 31))
    assert out[92.8][0] == "pct_yoy" and {out[v][2] for v in (92.8, 91.2, 18, -2.1, -0.7)} == {date(2019, 7, 1)}
    assert out[20.1][2] == date(2018, 7, 1)
    assert out[-2.1][:2] == ("abs_yoy", "-") and out[18][0] == "value"


def test_no_figure_of_a_lower_table_is_left_out_for_its_period():
    """"2019" in the issue for 2018 (2115, section 160), "December" in that for January (1754, section 530)."""
    rows = _under([[None, "2017թ.", "2018թ."]], [[None, "Մասնավորեցվել է 2019թ. ընթացքում", "որից` վաճառվել է"]])
    out = _built(rows, title="Մասնավորեցում", period_start=date(2018, 1, 1), period_end=date(2018, 12, 31))
    assert out[710][2:4] == (date(2018, 1, 1), date(2018, 12, 31))
    rows = {**_under([[None, "ընդամենը", "փաստացի"]]), 7: [None, "մլն. մ3", "%"], 8: [None, "Ջրի մուտքը", "Ջրի ելքը"], 9: ["Դեկտեմբեր", 2.47, 3.55], 10: ["Հունվար", 4.47, 5.55]}
    out = _built(rows, title="Ջրամբարների լցվածությունը", period_type="month", period_start=date(2016, 1, 1), period_end=date(2016, 1, 31))
    assert out[2.47][2] == date(2015, 12, 1) and out[4.47][2] == date(2016, 1, 1)


# ------------------------------------------------------------------ what a line is, and new phrases

def test_lines_of_periods_and_units():
    assert all(map(is_period, ("2023", "2023թ. հունվար-հունիս", "31.12.2022թ.", "II եռամսյակ"))) and not any(
        map(is_period, ("%, 2023թ. / 2022թ.", "Ընդամենը", "2023թ. գրանցված հանցագործություններ")))
    assert all(map(is_unit, ("%", "+ / -", "մլն դրամ", "%, նախորդ ամսվա նկատմամբ"))) and not any(map(is_unit, ("Ընդամենը", "Կենսաթոշակի միջին չափը, դրամ")))


@pytest.mark.parametrize("label, measure", [
    ("ընդհանուրի նկատմամբ, %", "share"), ("ընդամենի նկատմամբ, %", "share"), ("անձանց թիվը, որոնց նկատմամբ կիրառվել է տույժ", "level"),
    ("ՄԻԱՎ-ի նկատմամբ դրական", "level"), ("ՀՆԱ-ի նկատմամբ", "level"), ("նախորդ ամսվա նկատմամբ, %", "prev")])
def test_what_stands_before_the_word_for_in_per_cent_to(label, measure):
    assert SVBuilder()._measure(label, [], "")[0] == measure


def test_the_period_of_a_lower_title():
    """A second line in brackets (issue 1742, section 6200), a month with a Latin letter (2222, section 5510), "units" over
    the names of the rows (2197), a note "[1]" (2029), the last line of the title over the columns (1761, section 550)."""
    year = {"period_start": date(2015, 1, 1), "period_end": date(2015, 12, 31)}
    basket = "Սպառողական զամբյուղի արժեքը 2015թ. IV եռամսյակի միջին գներով"
    rows = _under([[None, "Օրական նորման", "Գինը, դրամ"]], [[None], [basket], [None], ["(հաշվարկված 2009թ.-ին իրականացված հետազոտության հիման վրա)"], [None],
                                                            [None, "Օրական սպառումը", "Արժեքը, դրամ"]])
    assert _built(rows, title=basket, **year)[1110][2] == date(2015, 10, 1)
    october = {"period_start": date(2019, 1, 1), "period_end": date(2019, 10, 31), "title": "Գործարքներն ըստ մարզերի, 2019թ. հոկտեմբեր"}
    rows = _under([[None, "Ընդամենը", "որից` քաղաքներ"]], [[None], ["Գործարքներն ըստ գույքի տեսակների, 2019թ. hոկտեմբեր"], [None, "Գնված", "Վաճառված"]])
    assert _built(rows, **october)[810][2] == date(2019, 10, 1)
    rows = _under([[None, "Ընդամենը", "որից` քաղաքներ"]], [[None], ["Գործարքներն ըստ տեսակների, 2019թ. սեպտեմբեր"], [None], ["միավոր"], [None, "Գնված", "Վաճառված"]])
    assert _built(rows, **october)[1010][2:4] == (date(2019, 9, 1), date(2019, 9, 30)) and _parts(rows)[0].unit == "միավոր"
    rows = _under([[None, "Ընդամենը", "որից` քաղաքներ"]], [[None], ["Հիվանդություններ, որոնք ենթակա են ցուցակային (ագրեգատիվ) հաշվառման 2019թ. հունվար-հոկտեմբեր"],
                                                            [None, "Գրանցվել են", "Բուժվել են"]])
    assert _built(rows, **october)[810][2:4] == (date(2019, 1, 1), date(2019, 10, 31))
    rows = _under([[None, "Ընդամենը", "որից` քաղաքներ"]], [[None], ["Աշխատողների թվաքանակն ըստ մարզերի, 2018թ."], [None, "Կանայք", "Տղամարդիկ"]])
    assert _built(rows, **october)[810][2:4] == (date(2018, 1, 1), date(2018, 12, 31))  # an old year over a table of the year before
    rows = _under([[None, "Ընդամենը", "որից` քաղաքներ"]], [[None], ["Հետազոտվածների թվաքանակն ըստ սեռի, IV եռամսյակ 2018թ."], [None, "Կանայք", "Տղամարդիկ"]])
    assert _built(rows, **october)[810][2:4] == (date(2018, 10, 1), date(2018, 12, 31))
    rows = _under([[None, "Ընդամենը", "որից` քաղաքներ"]], [["[1] 2006/2007 ուս. տարվա դասարանները"], ["Գործարքներն ըստ տեսակների"], [None, "Գնված", "Վաճառված"]])
    assert _parts(rows)[0].title == "Գործարքներն ըստ տեսակների"
    rows = _under([[None, (1, 2, 1, "շուկայական գներն ըստ տարածաշրջանների, 2019թ. փետրվար")], [None, "միջին", "նվազագույն"]], [[None, (1, 2, 1, "ՀՀ Արմավիրի մարզ")]])
    assert _built(rows, **{**october, "title": "Շուկայական գները"})[710][2] == date(2019, 2, 1)


def test_a_row_of_shares_in_a_table_of_money():
    """The budget in 2000 (issue 728, section 21)."""
    rows = {0: [None, "2000թ. հունվար- մարտ", "2000թ. հունվար- հունիս"], 1: ["հարկային եկամուտներ", 25610.1, 58962.0], 2: ["%-ով ՀՆԱ-ի նկատմամբ", 19.5, 16.9]}
    out = _built(rows, title="Բյուջեի եկամուտները", unit="մլն դրամ", period_start=date(2000, 1, 1), period_end=date(2000, 11, 30))
    assert out[58962.0][:2] == ("value", "mln_amd") and out[16.9][:2] == ("value", "pct")


def test_a_column_to_gdp_is_no_share_of_the_total():
    """The structure of the budget (issue 2039, section 220): "in % to the total" beside "to GDP"."""
    rows = {2: [None, (1, 2, 1, "2016թ."), (3, 2, 1, "2017թ.")], 3: [None, (1, 2, 1, "հունվար-դեկտեմբեր"), (3, 2, 1, "հունվար- դեկտեմբեր")],
            4: [None, (1, 1, 2, "ընդամենի նկատմամբ"), "ՀՆԱ-ի", (3, 1, 2, "ընդամենի նկատմամբ"), "ՀՆԱ-ի"], 5: [None, None, "նկատմամբ", None, "նկատմամբ"],
            6: ["Ընդամենը եկամուտներ", 100, 23.8, 100, 22.9], 7: ["Հարկեր և տուրքեր", 91.6, 21.8, 92.8, 21.3]}
    out = _built(rows, title="ՀՀ համախմբված բյուջեի հիմնական ցուցանիշների կառուցվածքը", unit="ընդամենի նկատմամբ %",
                 period_start=date(2018, 1, 1), period_end=date(2018, 5, 31))
    assert out[91.6][:4] == ("share", "-", date(2016, 1, 1), date(2016, 12, 31))
    assert out[21.3][:4] == ("value", "pct", date(2017, 1, 1), date(2017, 12, 31))


def _months(out):
    """{value: (indicator, start)} of what :func:`_built` returns."""
    return {v: (x[0], x[2]) for v, x in out.items()}


# ------------------------------------------------------------------ columns that name two years over months in rows

def test_the_year_compared_is_that_of_the_column():
    """Issue 2257, section 141: "2019 / 2018" beside "2020 / 2019" over the months of a table of 2020."""
    rows = {1: [(0, 5, 1, "Պաշտոնապես գրանցված գործազուրկների միջին ամսական թվաքանակը")], 4: [(1, 2, 1, "Ընդամենը, մարդ"), (3, 2, 1, "%")],
            5: [None, "2019թ.", "2020թ.", "2019թ. / 2018թ.", "2020թ. / 2019թ."],
            6: ["Հունվար", 64631, 62004, 92.3, 95.9], 7: ["Փետրվար", 64861, 62057, 93.4, 95.7]}
    out = _built(rows, title="Պաշտոնապես գրանցված գործազուրկների միջին ամսական թվաքանակը", period_start=date(2020, 1, 1), period_end=date(2020, 3, 31))
    assert _months(out) == {64631: ("value", date(2019, 1, 1)), 62004: ("value", date(2020, 1, 1)), 92.3: ("pct_yoy", date(2019, 1, 1)),
                            95.9: ("pct_yoy", date(2020, 1, 1)), 64861: ("value", date(2019, 2, 1)), 62057: ("value", date(2020, 2, 1)),
                            93.4: ("pct_yoy", date(2019, 2, 1)), 95.7: ("pct_yoy", date(2020, 2, 1))}
    assert out[92.3][4] == out[95.9][4]  # one series, not "#1" and "#2"


def test_the_year_over_the_year_it_is_compared_with():
    """Issue 169, section 124: "2005 | in % to the corresponding period of 2004" beside "2006 | … of 2005"."""
    same = "{}թ. համապատասխան ժամանակաշրջանի նկատմամբ, %"
    rows = {0: [(1, 2, 1, "2005թ."), (3, 2, 1, "2006թ.")], 1: [None, "ընդհանուր մակերեսը, քառ. մետր", same.format(2004), "ընդհանուր մակերեսը, քառ. մետր", same.format(2005)],
            2: ["Հունվար", 4971, 116.4, 2584, 52.0], 3: ["Փետրվար", 10310, 88.9, 19305, 187.2]}
    out = _months(_built(rows, title="Բնակելի շենքերի գործարկումը", period_start=date(2006, 1, 1), period_end=date(2006, 11, 30)))
    assert out[116.4] == ("pct_yoy", date(2005, 1, 1)) and out[52.0] == ("pct_yoy", date(2006, 1, 1)) and out[88.9] == ("pct_yoy", date(2005, 2, 1))


def test_a_change_has_the_year_that_changed():
    """Issue 2818, 2.3.2: "absolute change of 2026 | to 2025" under a table of debts."""
    rows = _under([[None, "ընդամենը", "կանայք"]], [["2025թ.-ին պետական պարտատոմսերի տեղաբաշխման եկամտաբերությունը"], [None, "2025թ.", "2026թ.", "2026թ. բացարձակ փոփոխությունը", "2026թ. փոփոխությունը"],
                   [None, (1, 2, 1, "%"), (3, 1, 1, "2025թ. նկատմամբ"), (4, 1, 1, "2025թ. նկատմամբ, %")],
                   ["հունվար", 9.6695, 7.955, -1.7145, -17.731], ["փետրվար", 9.3856, 7.4134, -1.9722, -21.013]])
    out = _months(_built(rows, title="Ներքին պարտք", unit="մլն դրամ", period_start=date(2026, 1, 1), period_end=date(2026, 4, 30)))
    assert out[-1.7145] == ("abs_yoy", date(2026, 1, 1)) and out[-21.013] == ("pct_yoy", date(2026, 2, 1)) and out[9.3856][1] == date(2025, 2, 1)


def test_the_line_of_a_ratio_over_columns_of_two_years():
    """Issue 2583, section 142: under "2022 | 2023" the line "%, 2023 / 2022": 110.2 is 2022 to 2021."""
    rows = {5: [None, (1, 2, 1, "Կազմակերպությունների թիվը")], 6: [None, "2022թ.", "2023թ."], 7: ["Հունվար", 56742, 63683], 8: ["Փետրվար", 57267, 64151],
            20: [(0, 3, 1, "%,2023թ./2022թ.")], 21: ["Հունվար", 110.2, 112.2], 22: ["Փետրվար", 109.4, 112.0]}
    out = _months(_built(rows, title="Կազմակերպությունների թիվը 2022-2023թթ.", period_start=date(2023, 1, 1), period_end=date(2023, 6, 30)))
    assert out[110.2] == ("pct_yoy", date(2022, 1, 1)) and out[112.2] == ("pct_yoy", date(2023, 1, 1)) and out[63683] == ("value", date(2023, 1, 1))


def test_the_year_of_the_title_in_the_label_of_a_ratio():
    """Issue 2646, section 141: "…, 2023 by months | … | %, 2023 / 2022 | total" of one table, 2022 being the base."""
    rows = {1: [(0, 7, 1, "Աշխատանքի տեղավորվածներն ըստ սեռի, 2023թ. Ամիսներ")], 2: [(0, 7, 1, "ամսվա վերջի դրությամբ")],
            3: [None, (1, 3, 1, "Ընդամենը, մարդ"), (4, 3, 1, "%, 2023թ. / 2022թ.")], 4: [None, "ընդամենը", "կին", "տղամարդ", "ընդամենը", "կին", "տղամարդ"],
            5: ["Հունվար", 573, 355, 218, 87.2, 80.7, 100.5], 6: ["Փետրվար", 736, 497, 239, 83.9, 83.5, 84.8]}
    out = _months(_built(rows, period_start=date(2023, 1, 1), period_end=date(2023, 2, 28)))
    assert out[87.2] == ("pct_yoy", date(2023, 1, 1)) and out[84.8] == ("pct_yoy", date(2023, 2, 1))


@pytest.mark.parametrize("title, lines, pair, year", [
    ("Աշխատանքի տեղավորվածներն ըստ սեռի, 2020թ.", None, "%, 2019թ. / 2018թ.", 2020),  # issue 2359: 370 to 681 is 54.3 %
    ("1.4.1.2. Գործազրկության ցուցանիշներն", "Աշխատուժի առաջարկը, 2020թ. ամիսներ | %, 2019թ. / 2018թ.", "%, 2019թ. / 2018թ.", 2020),  # issue 2558
    ("Աշխատանքի տեղավորվածներն ըստ սեռի, 2019-2020թթ.", None, "%, 2019թ. / 2018թ.", 2019),
    ("Աշխատանքի տեղավորվածներն ըստ սեռի, 2020թ.", None, "%, 2020թ. / 2019թ.", 2020)])
def test_a_pair_left_from_the_year_before(title, lines, pair, year):
    """"%, 2019 / 2018" is the only pair over the persons of 2020, so the ratios are those of 2020 to 2019."""
    rows = {4: [None, "Ընդամենը, մարդ", pair], 7: ["Հունվար", 370, 54.3], 8: ["Մարտ", 996, 91.6], 9: ["Ապրիլ", 628, 57.5]}
    out = _months(_built(rows, title=title, header_text=lines, period_start=date(2020, 1, 1), period_end=date(2020, 12, 31)))
    assert out[54.3] == ("pct_yoy", date(year, 1, 1)) and out[91.6] == ("pct_yoy", date(year, 3, 1)) and out[370][1] == date(2020, 1, 1)


def test_years_of_a_ratio_in_the_wrong_order():
    """Issue 2115, section 142: "%, 2017 / 2018" over the quarters of 2018."""
    rows = {4: [None, (1, 3, 1, "1 և ավելի աշխատող ունեցող կազմակերպություններ")], 5: [None, (1, 3, 1, "դրամ")], 6: [None, "ընդամենը", "պետական", "ոչ պետական"],
            7: ["I եռամսյակ", 166927, 140397, 183633], 8: ["II եռամսյակ", 167974, 140878, 184193],
            11: [None, (1, 3, 1, "%, 2017թ. / 2018 թ.")], 12: ["I եռամսյակ", 104.2, 101.1, 105.0], 13: ["II եռամսյակ", 103.5, 101.2, 104.0]}
    out = _months(_built(rows, title="Միջին ամսական անվանական աշխատավարձը, 2018թ.", period_start=date(2018, 1, 1), period_end=date(2018, 12, 31)))
    assert out[104.2] == ("pct_yoy", date(2018, 1, 1)) and out[101.2] == ("pct_yoy", date(2018, 4, 1))


@pytest.mark.parametrize("line, kind", [("Փոփոխությունը (%), 2022թ. / 2021թ.", "pct"), ("Փոփոխությունը (+/-), 2022թ. / 2021թ.", "abs")])
def test_a_quarter_to_the_same_quarter(line, kind):
    """Issues 2522 and 2497, section 141: "I quarter` | to I quarter" is to that of the year before."""
    rows = {4: [None, (1, 2, 1, "2021թ."), (3, 2, 1, "2022թ.")], 5: [None, "I եռամսյակ", "II եռամսյակ", "I եռամսյակ", "II եռամսյակ"],
            6: ["Աշխատանքային ռեսուրսներ", 2215.1, 2202.0, 2213.0, 2248.2], 11: [None, (1, 4, 1, line)],
            12: [None, "I եռամսյակը` I եռամսյակի նկատմամբ", "II եռամսյակը`II եռամսյակի նկատմամբ", "I եռամսյակը` IV եռամսյակի նկատմամբ", "II եռամսյակը`I եռամսյակի նկատմամբ"],
            13: ["Աշխատանքային ռեսուրսներ", 99.9, 102.1, 101.4, 100.8]}
    out = _months(_built(rows, title="Աշխատանքի շուկայի հիմնական ցուցանիշները, 2021-2022թթ. I և II եռամսյակներ", period_start=date(2022, 1, 1), period_end=date(2022, 9, 30)))
    assert out[99.9] == (f"{kind}_yoy", date(2022, 1, 1)) and out[102.1] == (f"{kind}_yoy", date(2022, 4, 1))
    assert out[101.4] == ("pct_prev" if kind == "pct" else "abs_ref", date(2022, 1, 1))
    assert out[100.8] == ("pct_prev" if kind == "pct" else "abs_ref", date(2022, 4, 1))


def test_months_under_the_year_they_are_compared_with():
    """Issue 1304, section 142: "to the same month of 2010, % | August" in the issue for October 2011."""
    rows = {0: [None, (1, 2, 1, "Անվանական միջին աշխատավարձը, դրամ"), (3, 2, 1, "2010թ. նույն ամսվա նկատմամբ, %")], 1: [None, "օգոստոս", "սեպտեմբեր", "օգոստոս", "սեպտեմբեր"],
            2: ["Ընդամենը", 113554, 114060, 107.2, 106.8]}
    out = _months(_built(rows, title="Միջին ամսական անվանական աշխատավարձը, 2011թ.", period_start=date(2011, 1, 1), period_end=date(2011, 10, 31)))
    assert out[107.2] == ("pct_yoy", date(2011, 8, 1)) and out[106.8] == ("pct_yoy", date(2011, 9, 1)) and out[113554] == ("value", date(2011, 8, 1))


def test_a_month_compared_with_a_word_cut_in_two():
    """Issue 765, section 13: "June | to May 2008" with "to" of two parts, beside "June | to December 2007"."""
    rows = {0: [None, "հունիսը", "հունիսը"], 1: [None, "2007թ. դեկտեմբերի նկատմամբ", "2008թ մայիս նկատ մամբ"], 3: ["Ընդամենը", 103.4, 98.7]}
    out = _months(_built(rows, title="Գների ինդեքսները 2008թ.", period_start=date(2008, 1, 1), period_end=date(2008, 6, 30)))
    assert out[98.7] == ("pct_prev", date(2008, 6, 1))


def test_the_same_month_under_the_title_of_an_old_issue():
    """Issue 2029, section 142: the title says 2008, the columns 2017, 2018 and "to the same month of 2017"."""
    rows = {4: [None, "2017թ.", "2018թ.", "%, 2017թ. նույն ամսվա նկատմամբ"], 5: ["Հունվար", 119499, 121863, 102.0], 6: ["Փետրվար", 117447, 118108, 100.6]}
    out = _months(_built(rows, title="Միջին ամսական անվանական աշխատավարձը սոցիալական ոլորտում, 2008թ.", period_start=date(2018, 1, 1), period_end=date(2018, 3, 31)))
    assert out[102.0] == ("pct_yoy", date(2018, 1, 1)) and out[121863] == ("value", date(2018, 1, 1))


# ------------------------------------------------------------------ stocks as of a day

def test_the_end_of_a_month_is_no_base():
    """Issue 2014, section 141: "persons, as of the end of January"."""
    rows = _under([[None, "ընդամենը", "կանայք"]], [["Խորհրդատվություն ստացած աշխատանք փնտրողները, 2018թ."], [None, "Հունվարի վերջի դրությամբ, մարդ", "Ընդամենի նկատմամբ, %"],
                   ["Ընդամենը", 7449, 100], ["կանայք", 5018, 67.4]])
    out = _built(rows, title="Աշխատուժի առաջարկը 2018թ. հունվարին", period_start=date(2018, 1, 1), period_end=date(2018, 1, 31))
    assert out[7449][:4] == ("value", "persons", date(2018, 1, 1), date(2018, 1, 31)) and out[67.4][0] == "share"


def test_a_birthday_before_a_day_names_no_period():
    """Issue 2655, 5.12: "of them will be 6 before 1 September" in a table of 2023."""
    rows = _under([[None, "ընդամենը", "կանայք"]], [["Երեխաների թվաքանակն ըստ տարիքի, 2023թ."], [None, "5 տարեկան", "նրանցից մինչև սեպտեմբերի 1-ը կլրանա 6 տարեկան"],
                   ["ք.Երևան", 10581, 6467], ["Արագածոտն", 862, 535]])
    out = _built(rows, title="Նախադպրոցական հաստատությունները 2023 թվականին", period_type="month", period_start=date(2024, 3, 1), period_end=date(2024, 3, 31))
    assert out[6467][0] == "value" and out[6467][2:4] == out[10581][2:4] == (date(2023, 1, 1), date(2023, 12, 31))


def test_stocks_as_of_the_first_day_of_the_months_in_rows():
    """Issue 2035, 1.2.6: goods in stock under the turnover of trade; the issue for April has those of 1 May."""
    rows = {**_under([[None, "ընդամենը", "կանայք"]], [["Ապրանքային պաշարները մանրածախ առևտրում, 2018թ."], [None, "Ապրանքային պաշարներ, մլն. դրամ", "Ապահովվածությունն օրերով"],
                      ["մարտի 1-ի դրությամբ", 173205.8, 33], ["ապրիլի 1-ի դրությամբ", 176690.7, 30], ["մայիսի 1-ի դրությամբ", 187456.2, 34]])}
    out = _built(rows, title="Առևտրի շրջանառությունը", period_start=date(2018, 1, 1), period_end=date(2018, 4, 30))
    assert out[176690.7][:4] == ("value", "mln_amd", date(2018, 4, 1), date(2018, 4, 1)) and out[187456.2][2] == date(2018, 5, 1)


def test_large_figures_beside_names_are_no_header():
    """Issue 2758, 5.3.2: the sums of a row that has as many names of two columns before them."""
    rows = {1: [None, "ընդամենը", "կանայք", "քաղաք", "գյուղ"], 191: ["Ձերբակալված անձանց թիվը", 3811, 3812, 9, 231], 196: ["Ազատված անձանց թիվը", 2596, 2597, 4, 113], 203: [None, None, None, "Ընդամենը", "որից` կոռուպցիոն բնույթի հանցագործություններով"],
            204: [(0, 3, 1, "Դատարան ուղարկված վարույթների թիվը"), (3, 1, 1, 303), (4, 1, 1, 22)],
            209: [None, "ոչ ռեաբիլիտացիոն հիմքերով կարճված վարույթներով", "գումարը", 7757774400, 3783592400], 210: [None, None, "վերականգնումը", 4547169100, 3065710100]}
    labels = _labels(rows)
    assert labels[7757774400] == labels[4547169100] == labels[303] == "Ընդամենը"


def test_a_month_with_a_hyphen_in_it():
    assert join_split_months("սեպ-տեմբերը") == "սեպտեմբերը"
    assert join_split_months("2013 թվականի | հու-նիս") == "2013 թվականի | հունիս"
    assert join_split_months("2016թ. հունվար-սեպ-տեմբեր") == join_split_months("2016թ. հուն-վար-սեպտեմ-բեր") == "2016թ. հունվար-սեպտեմբեր"
    assert join_split_months("2012թ. դեկտեմ-բերի վերջը") == "2012թ. դեկտեմ-բերի վերջը"
    assert join_split_months("2009թ. դեկտեմ-բերի 30-ի դրությամբ") == "2009թ. դեկտեմ-բերի 30-ի դրությամբ"
    assert join_split_months("հունվար-մարտ") == "հունվար-մարտ" and join_split_months("ԱՊՀ-ի երկրներ") == "ԱՊՀ-ի երկրներ"


# ------------------------------------------------------------------ periods named beside the figure

AID = {  # issue 1711, section 412: humanitarian aid by groups of goods and, below, by countries
    2: [(1, 6, 1, "Մարդասիրական օգնության ծավալն ըստ ապրանքային բաժինների")],
    4: [(2, 2, 1, "2014թ. հունվար-սեպտեմբեր◊"), (4, 2, 1, "2015թ .հունվար-սեպտեմբեր"), (6, 1, 1, "Աճի տեմպը, %")],
    5: [(2, 1, 1, "քանակը, տոննա"), (3, 1, 1, "արժեքը, հազ. դոլար"), (4, 1, 1, "քանակը, տոննա"), (5, 1, 1, "արժեքը, հազ. դոլար")],
    9: [None, "Ը Ն Դ Ա Մ Ե Ն Ը", 3830.1, 40645.4, 2891.4, 30809.7, 75.7], 11: [None, "կենդանի կենդանիներ", 0.3, 9.4, 0.1, 1.41, 14.9],
    35: [(1, 6, 1, "Ստացված մարդասիրական օգնության ծավալներն ըստ երկրների")], 36: [(2, 5, 1, "հազ. դոլար")],
    37: [(2, 1, 1, "2014թ. հունվար-սեպտեմբեր◊"), (3, 1, 1, "Տեսակարար կշիռը,%"), (4, 1, 1, "2015թ. հունվար-սեպտեմբեր"),
         (5, 1, 1, "Տեսակարար կշիռը,%"), (6, 1, 1, "Աճի տեմպը,%")],
    38: [None, "Ընդամենը", 40645.5, 100.01, 30809.8, 100.02, 75.8], 40: [None, "ԱՊՀ երկրներ", 740.6, 1.8, 194.4, 0.6, 26.2], 44: [None, "ԵՄ երկրներ", 19018.2, 46.8, 6509.7, 21.1, 34.2]}
SEP_2015 = {"period_start": date(2015, 1, 1), "period_end": date(2015, 9, 30)}


def test_a_share_without_a_period_is_that_of_the_amounts_beside_it():
    out = _built(AID, title="Մարդասիրական օգնության ծավալն ըստ ապրանքային բաժինների", **SEP_2015)
    assert {v: (x[0], x[2], x[3]) for v, x in out.items() if v in (100.01, 1.8, 46.8)} == dict.fromkeys(
        (100.01, 1.8, 46.8), ("share", date(2014, 1, 1), date(2014, 9, 30)))  # 19,018.2 of 40,645.5
    assert {v: (x[0], x[2], x[3]) for v, x in out.items() if v in (100.02, 0.6, 21.1)} == dict.fromkeys(
        (100.02, 0.6, 21.1), ("share", date(2015, 1, 1), date(2015, 9, 30)))
    assert out[34.2][2] == date(2015, 1, 1)  # the growth rate stands beside no amounts


@pytest.mark.parametrize("names, years", [
    (["2014թ.", "Տեսակարար կշիռը,%", "Քաշը, տոննա"], {740.6: 2014, 1.8: 2015}),  # one share: the period of the table
    (["2014թ.", "Տեսակարար կշիռը,%", "Աճի տեմպը,%", "Տեսակարար կշիռը,%"], {740.6: 2014, 1.8: 2015, 0.6: 2015}),
    (["2015թ.", "Տեսակարար կշիռը,%", "2015թ.", "Տեսակարար կշիռը,%"], {740.6: 2015, 1.8: 2015, 0.6: 2015}),
    (["2014թ. նախորդ տարվա նկատմամբ, %", "Տեսակարար կշիռը,%", "2015թ. նախորդ տարվա նկատմամբ, %", "Տեսակարար կշիռը,%"], {1.8: 2015, 0.6: 2015}),
    (["2014թ.", "Շրջանառությունը, տոննա", "2015թ.", "Շրջանառությունը, տոննա"], {740.6: 2014, 1.8: 2015, 0.6: 2015})])  # shares only
def test_shares_that_do_not_go_with_amounts_of_their_own(names, years):
    rows = {r: x for r, x in AID.items() if r < 37} | {
        37: [None, None, *names], 38: [None, "Ընդամենը", 40645.5, 100, 30809.8, 100][:2 + len(names)], 40: [None, "ԱՊՀ երկրներ", 740.6, 1.8, 194.4, 0.6][:2 + len(names)]}
    out = _built(rows, title="Մարդասիրական օգնության ծավալն ըստ ապրանքային բաժինների", **YEAR_2015)
    assert {v: out[v][2].year for v in years} == years


CRIMES = {  # issue 1742, section 550: crimes and, below, those who committed them in two years, in the country and in Yerevan
    1: [(0, 5, 1, "Գրանցված հանցագործությունների քանակն ըստ որակման խմբավորումների")], 2: [(0, 5, 1, "միավոր")],
    3: [(1, 2, 1, "2014թ."), (3, 2, 1, "2015թ.")], 4: [None, "ընդամենը", "որից`ք.Երևանում", "ընդամենը", "որից`ք.Երևանում"],
    5: ["Հասարակական վայրում", 61, 27, 24, 6], 6: ["Հարբած վիճակում", 182, 4, 193, 7],
    12: [(0, 5, 1, "Հանցագործություն կատարած անձանց թվաքանակն ըստ տարիքային խմբերի")], 13: [(0, 5, 1, "մարդ")],
    14: [(2, 2, 1, "Հայտնաբերված հանցագործների թվաքանակը"), (4, 1, 1, "այդ թվում` ըստ տարիքային խմբերի")],
    15: [None, None, "ընդամենը", "նրանցից` կանայք", "14 - 15"],
    16: ["Ընդամենը", "2014թ.", 10945, 1227, 66], 17: [None, "2015թ.", 10972, 1337, 75],
    18: ["նրանցից` ք.Երևանում", "2014թ.", 4116, 559, 20], 19: [None, "2015թ.", 4105, 616, 35]}


def test_the_year_beside_the_name_of_a_row():
    out = _built(CRIMES, title=CRIMES[1][0][3], **YEAR_2015)
    years = {v: x[2].year for v, x in out.items()}
    assert {v: years[v] for v in (10945, 1227, 66, 4116, 559, 20)} == dict.fromkeys((10945, 1227, 66, 4116, 559, 20), 2014)
    assert {v: years[v] for v in (10972, 1337, 75, 4105, 616, 35)} == dict.fromkeys((10972, 1337, 75, 4105, 616, 35), 2015)
    assert (years[27], years[6]) == (2014, 2015)  # of the first table: the years over its columns


def test_the_year_beside_the_name_of_a_row_in_the_issue_for_january():
    """Issue 2552: 2021 and 2022 in the issue for January 2023, whose first table has no column of years."""
    rows = {r: [x if x not in ("2014թ.", "2015թ.") else {"2014թ.": "2021թ.", "2015թ.": "2022թ."}[x] for x in row] if r > 15 else row for r, row in CRIMES.items()}
    out = _built(rows | {3: [(1, 2, 1, "2022թ. հունվար"), (3, 2, 1, "2023թ. հունվար")]}, title=CRIMES[1][0][3],
                 period_type="month", period_start=date(2023, 1, 1), period_end=date(2023, 1, 31))
    assert {v: (x[2], x[3]) for v, x in out.items() if v in (10945, 4116, 20)} == dict.fromkeys((10945, 4116, 20), (date(2021, 1, 1), date(2021, 12, 31)))
    assert {v: (x[2], x[3]) for v, x in out.items() if v in (10972, 4105, 35)} == dict.fromkeys((10972, 4105, 35), (date(2022, 1, 1), date(2022, 12, 31)))


def test_a_year_written_as_a_figure_beside_a_name_is_no_period():
    """Section 5230: the year a film was made in."""
    rows = {r: row if r < 16 else [row[0] or "«Ամրոց»", {"2014թ.": 2014, "2015թ.": 2015}[row[1]], *row[2:]] for r, row in CRIMES.items()}
    out = _built(rows, title=CRIMES[1][0][3], **YEAR_2015)
    assert {out[v][2].year for v in (10945, 4116, 20)} == {2015}


# ------------------------------------------------------------------ periods of an old issue that the figures disprove

def _corrected(pub_id):
    [(file, table)] = [(c["file"], c["table"]) for c in _corrections()["text"] if c["pub_id"] == pub_id]
    return {"sha256": file, "table_no": table}


def test_the_shares_at_the_end_of_the_year_under_the_header_of_september():
    """Issue 1939, section 127: 51.8 is 452,546.9 of 873,503.8, the debts at the end of 2016."""
    header = {3: [(1, 2, 1, "Մնացորդը"), (3, 2, 1, "Մնացորդը")], 4: [(1, 2, 1, "2016թ. սկզբին◊"), (3, 2, 1, "2016թ. վերջին")],
              5: [None, "ընդամենը", "որից` ժամկետանց", "ընդամենը", "որից` ժամկետանց"]}
    rows = {1: [(0, 5, 1, "Կազմակերպությունների դեբիտորական պարտքերը")], 2: [(0, 5, 1, "մլն դրամ")], **header,
            6: ["Դեբիտորական պարտքեր ընդամենը", 841866.1, 16906.7, 873503.8, 19238.7], 7: ["պարտքեր վաճառքների գծով", 452675.1, 14343.3, 452546.9, 11803.2],
            10: [(0, 5, 1, "Կազմակերպությունների դեբիտորական պարտքերի կառուցվածքը")], 12: [(0, 5, 1, "ընդամենի նկատմամբ %")],
            **{r + 10: x for r, x in header.items()}, 14: [(1, 2, 1, "2016թ. սկզբին◊"), (3, 2, 1, "2016թ. սեպտեմբերի վերջին")],
            17: ["Դեբիտորական պարտքեր ընդամենը", 100, 100, 100, 100], 19: ["պարտքեր վաճառքների գծով", 53.8, 84.8, 51.8, 61.4]}
    issue = {"title": "Կազմակերպությունների հաշվարկների վիճակը 2016 թվականի վերջին", "unit": "մլն դրամ",
             "period_start": date(2017, 1, 1), "period_end": date(2017, 6, 30)}
    out = _built(rows, **_corrected(1939), **issue)
    assert out[51.8] == ("share", "-", *out[452546.9][2:]) and out[61.4] == ("share", "-", *out[11803.2][2:])
    assert out[452546.9][2:4] == (date(2016, 1, 1), date(2016, 12, 31))
    assert _built(rows, **issue)[51.8][:3] != out[51.8][:3]  # of this file only


def test_the_ratios_under_the_years_of_the_issue_before():
    """Issue 2558, section 141: 573 persons are 87.2 % of the 657 of January 2022."""
    rows = {1: [(0, 7, 1, "Աշխատանքի տեղավորվածներն ըստ սեռի, 2022թ. Ամիսներ")], 2: [(0, 7, 1, "ամսվա վերջի դրությամբ")],
            3: [(1, 3, 1, "Ընդամենը, մարդ"), (4, 3, 1, "%, 2022թ. / 2021թ.")], 4: [None, "ընդամենը", "կին", "տղամարդ", "ընդամենը", "կին", "տղամարդ"],
            5: ["Հունվար", 573, 355, 218, 87.2, 80.7, 100.5], 6: ["Փետրվար", 736, 497, 239, 83.9, 83.5, 84.8]}
    out = _built(rows, **_corrected(2558), period_start=date(2023, 1, 1), period_end=date(2023, 2, 28))
    assert out[87.2][0] == out[80.7][0] == "pct_yoy" and out[87.2][2:4] == out[573][2:4] == (date(2023, 1, 1), date(2023, 1, 31))
    assert out[84.8][0] == "pct_yoy" and out[84.8][2:4] == out[239][2:4] == (date(2023, 2, 1), date(2023, 2, 28))


def test_the_wages_of_2010_under_the_year_before():
    """Issue 1131, section 142: 185 euros are 79.7 % of the 232 of January 2009. "To the same month of 2009" stays."""
    rows = {0: [None, "Եվրո", "Նախորդ ամսվա նկատմամբ, %", "2009թ. նույն ամսվա նկատմամբ, %"], 1: [(0, 4, 1, "2009թ.")],
            2: ["Հունվար", 185, 78.5, 79.7], 3: ["Փետրվար2", 198, 106.8, 78.9]}
    issue = {"period_type": "ytd", "period_start": date(2010, 1, 1), "period_end": date(2010, 2, 28)}
    table = {**_corrected(1131), **issue}
    out = _built(rows, **table)
    assert {v: x[2] for v, x in out.items()} == dict.fromkeys((185, 78.5, 79.7), date(2010, 1, 1)) | dict.fromkeys((198, 106.8, 78.9), date(2010, 2, 1))
    assert _labels(rows, **table)[79.7] == "2009թ. նույն ամսվա նկատմամբ, % | 2010թ."
    b = SVBuilder()
    b.section_names, t = {}, _table(**table)
    refs = {o.value: (o.indicator, o.dims.get("reference")) for o in b._table(t, Group(uid=1, section="-", code="-.t"), b._observations(_Context(_cells(rows)), [t]), None, None)}
    assert refs[79.7] == refs[78.9] == ("pct_yoy", None)


DEMAND = {  # issue 2485, section 141: the figures of the last columns stand one to the left, the last share is there twice
    0: [(0, 11, 1, "Աշխատուժի պահանջարկն ըստ ամիսների, 2022թ.")],
    3: [(1, 2, 2, "Ընդամենը, մարդ"), (3, 5, 1, "այդ թվում՝ թափուր աշխատատեղերն ըստ բնույթի"), (8, 3, 1, "%, ընդամենը աշխատուժի պահանջարկի նկատմամբ, 2022թ.")],
    4: [(3, 3, 1, "կրկնվող1"), (6, 2, 1, "չկրկնվող"), (8, 1, 2, "Ընդամենը"), (9, 1, 2, "կրկնվող աշխատա-տեղեր"), (10, 1, 2, "չկրկնվող աշխատա-տեղեր")],
    5: [(1, 1, 1, "2021թ."), (2, 1, 1, "2022թ."), (3, 1, 1, "2021թ."), (4, 1, 1, "2022թ."), (5, 2, 1, "2021թ."), (7, 1, 1, "2022թ.")],
    6: ["Հունվար", 1726, 2720, 1136, 2114, 590, 606, 100, 77.7, 22.3, 22.3],
    9: ["Ապրիլ", 2110, 3034, 1815, 2250, 295, 784, 100, 74.2, 25.8, 25.8]}
JAN_APR_2022 = {"period_type": "ytd", "period_start": date(2022, 1, 1), "period_end": date(2022, 4, 30)}


def test_the_figures_one_column_to_the_left_of_their_headers():
    [c] = [c for c in _corrections()["columns"] if c["pub_id"] == 2485]
    table = {"sha256": c["file"], "table_no": c["table"], **JAN_APR_2022}
    out, rows = _built(DEMAND, **table), SVBuilder()._observations(_Context(_cells(DEMAND)), [_table(**table)])
    assert {v: x[2] for v, x in out.items() if x[0] == "value"} == {
        **dict.fromkeys((1726, 1136, 590), date(2021, 1, 1)), **dict.fromkeys((2720, 2114, 606), date(2022, 1, 1)),
        **dict.fromkeys((2110, 1815, 295), date(2021, 4, 1)), **dict.fromkeys((3034, 2250, 784), date(2022, 4, 1))}
    assert {v: x[0] for v, x in out.items() if v <= 100} == dict.fromkeys((100, 77.7, 22.3, 74.2, 25.8), "share")
    last = {o["value"]: o["col_label"].split(" | ")[-1] for o in rows}
    assert (last[100], last[77.7], last[22.3]) == ("Ընդամենը", "կրկնվող աշխատա-տեղեր", "չկրկնվող աշխատա-տեղեր")
    assert {o["value"]: o["source_col"] for o in rows if o["row"] == 6 and "source_col" in o} == {606: 6, 100: 7, 77.7: 8}  # the place of the cell
    assert len(rows) == 18  # the second 22.3 and 25.8 are not read
    assert _built(DEMAND, **JAN_APR_2022)[606][2] == date(2021, 1, 1)  # of this file only


def test_a_correction_of_columns_names_every_column_once():
    for c in _corrections()["columns"]:
        figures, headers = zip(*c["under"], strict=True)
        assert len(c["file"]) == 64 and c["table"] > 0 and c["note"].strip()
        assert len({*figures}) == len(figures) and len({*headers}) == len(headers) and all(a != b for a, b in c["under"])
        assert not {*figures} & {*c["repeated"]}


def test_a_correction_of_a_text_names_what_is_printed_and_why():
    for c in _corrections()["text"]:
        assert len(c["file"]) == 64 and c["table"] > 0 and c["note"].strip()
        assert all(printed != right and find_periods(printed) and find_periods(right) for printed, right in c["texts"])


# ------------------------------------------------------------------ the title of an old issue beside the right one

SERVICES = "Ծառայությունների ծավալը և {}ինդեքսները, {}թ."


@pytest.mark.parametrize("title, end, year", [
    (f"{SERVICES.format('', 2024)} / {SERVICES.format('դրա ', 2018)}", date(2024, 2, 29), 2024),  # issue 2646, section 126
    (f"{SERVICES.format('դրա ', 2018)} / {SERVICES.format('դրա ', 2024)}", date(2024, 11, 30), 2024),
    (f"{SERVICES.format('դրա ', 2018)} / {SERVICES.format('դրա ', 2018)}", date(2018, 5, 31), 2018),
    (f"{SERVICES.format('դրա ', 2017)} / {SERVICES.format('դրա ', 2018)}", date(2024, 2, 29), 2018),  # none is of the issue
    ("Միջին ամսական անվանական աշխատավարձի փոփոխությունն ըստ հատվածների 2020թ. / 2019թ.", date(2020, 10, 31), 2019)])  # one title
def test_the_title_of_the_year_of_the_issue_wins(title, end, year):
    assert BulletinBuilder._title_periods(title, end)[-1].year == year


def test_the_volume_of_services_has_the_year_of_its_issue():
    rows = {1: [None, SERVICES.format("", 2024), SERVICES.format("դրա ", 2018)], 3: [(1, 1, 1, "Ընդամենը,"), (2, 2, 1, "%-ով")], 4: [None, "մլն. դրամ,"],
            5: [None, "(ընթացիկ գներով)", "նախորդ տարվա համապատասխան ժամանակաշրջանի նկատմամբ", "նախորդ ժամանակաշրջանի նկատմամբ"],
            6: ["Հունվար", 236954.1, 104.1, 82.8], 7: ["Փետրվար", 236157.0, 106.0, 99.7]}
    out = _built(rows, title=f"{SERVICES.format('', 2024)} / {SERVICES.format('դրա ', 2018)}", unit="մլն. դրամ,",
                 period_start=date(2024, 1, 1), period_end=date(2024, 2, 29))
    assert {v: x[2] for v, x in out.items()} == {236954.1: date(2024, 1, 1), 104.1: date(2024, 1, 1), 82.8: date(2024, 1, 1),
                                                236157.0: date(2024, 2, 1), 106.0: date(2024, 2, 1), 99.7: date(2024, 2, 1)}
