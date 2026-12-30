"""Reading of the tables by economic activity (sbs, sme, labour_market)."""

from datetime import date

import pytest

from armstat.series.activity import (
    NA,
    NIL,
    VALUE,
    Grid,
    LabourMarketBuilder,
    SBSBuilder,
    SMEBuilder,
    captions_of,
    header_leaves,
    parse_value,
    section_of,
    sector_of,
    sex_area,
    size_class,
    size_defects,
)
from armstat.series.build import Obs

SECTION_NAMES = {
    "A": "Agriculture, forestry and fishing", "B": "Mining and quarrying", "C": "Manufacturing",
    "D": "Electricity, gas, steam", "E": "Water supply", "F": "Construction", "G": "Wholesale and retail trade",
    "H": "Transportation and storage", "I": "Accommodation and food", "J": "Information and communication",
    "K": "Financial and insurance activities", "L": "Real estate activities",
    "M": "Professional, scientific and technical", "N": "Administrative and support service activities",
    "O": "Public administration and defence", "P": "Education", "Q": "Human health", "R": "Arts, entertainment",
    "S": "Other service activities", "T": "Activities of households as employers",
    "U": "Activities of extraterritorial organisations",
}


def cells(rows: dict[int, list[tuple]]) -> list[dict]:
    """{row: [(col, text[, row_span, col_span])]} as staging cells; numbers are stored as in Excel."""
    out = []
    for r, items in rows.items():
        for col, text, *span in items:
            rs, cs = span or (1, 1)
            number = float(text) if isinstance(text, int | float) else None
            out.append({"row": r, "col": col, "text": str(text), "number": number, "row_span": rs, "col_span": cs})
    return out


def table(table_id: int, title: str = "", fmt: str = "docx", script: str = "en", pub_id: int = 1, **kw) -> dict:
    return {"table_id": table_id, "table_no": table_id, "title": title, "caption": None, "unit": None, "format": fmt,
            "excel": fmt == "xlsx", "text_script": script, "pub_id": pub_id, "sha256": kw.pop("sha256", "f1"),
            "sheet_name": None, "file_name": "x." + fmt, **kw}


def grid(rows: dict[int, list[tuple]], excel: bool = False) -> Grid:
    return Grid.from_staging(cells(rows), excel)


# ------------------------------------------------------------------------------ rows and values

@pytest.mark.parametrize("labels, code", [
    (["B.  Mining and quarrying"], "B"),
    (["I.Կացության և հանրային սննդի կազմակերպում"], "I"),
    (["C", "Մշակող արդյունա- բերություն", "Manufacturing"], "C"),
    (["Պետական կառավարում և պաշտպա- նություն"], "O"),
    (["S95- Repair of computers"], "S95"),
    (["S.Սպասարկման այլ ծառայություններ. S96` Այլ անհատական ծառայություններ"], "S96"),
    (["S", "Other service activities"], "S"),
    (["A-U", "Ընդամենը", "Total"], "total"),
    (["TOTAL"], "total"),
    (["Միջին ժամեր", "Average hours"], "total"),
    (["B - E", "Industry"], None),  # a group of sections is not section B
    (["A,G,I,R,S", "Others"], None),
    (["Yerevan"], None),
    (["Total number of trainings"], "total"),
])
def test_section_of(labels, code):
    assert section_of(labels) == code


@pytest.mark.parametrize("text, expected", [
    ("1 045 188.7", (VALUE, 1045188.7)), ("459 593,5", (VALUE, 459593.5)), ("1,049", (VALUE, 1049.0)),
    ("305 195.9\uf0b2", (VALUE, 305195.9)), ("496\uf0b2", (VALUE, 496.0)), ("4 307 739 .3 \uf0b2", (VALUE, 4307739.3)),
    ("306 218334.6", (VALUE, 306218334.6)), ("-65 480.3", (VALUE, -65480.3)), ("-", (NIL, None)), ("_", (NIL, None)),
    ("…", (NA, None)), (". . .", (NA, None)), ("X", (NA, None)), ("Total", None), ("", None), ("2017-2019", None),
])
def test_parse_value(text, expected):
    assert parse_value(text) == expected


# ------------------------------------------------------------------------------------- headers

def test_merged_cells_give_one_value():
    g = grid({0: [(0, "", 1, 1), (1, "Total", 1, 3)], 1: [(0, "C. Manufacturing"), (1, "13 337", 1, 3)]})
    (row, code), = g.data_rows()
    assert code == "C"
    assert [c.text for c in row.values] == ["13 337"]


def test_header_leaves_join_columns_under_the_same_cells():
    leaves, common = header_leaves(grid({
        0: [(1, "million AMD", 1, 6)],
        1: [(0, "", 2, 1), (1, "Total", 2, 2), (3, "Micro", 1, 2), (5, "Large", 2, 2)],
        2: [(3, "Total"), (4, "Of which with 0 wage-earners")]}).rows[0], 7)
    assert (leaves, common) == ([], ["million AMD"])
    leaves, _ = header_leaves([c for r, cs in grid({
        1: [(1, "Total", 2, 2), (3, "Micro", 1, 2), (5, "Large", 2, 2)],
        2: [(3, "Total"), (4, "Of which with 0 wage-earners")]}).rows.items() for c in cs], 7)
    assert [(leaf.first, leaf.last, size_class(leaf.path)) for leaf in leaves] == [
        (1, 2, "total"), (3, 3, "micro"), (4, 4, "emp_0"), (5, 6, "large")]


@pytest.mark.parametrize("path, size", [
    (("Including", "SME, Total"), "sme"), (("Including", "Including", "Micro"), "micro"),
    (("այդ թվում", "ՓՄՁ ընդամենը"), "sme"), (("գերփոքր և փոքր",), "micro_small"),
    (("Micro", "Including", "with 1-4 Employees"), "emp_1_4"), (("With 20 and more employees",), "emp_20plus"),
    (("20 և ավելի աշխատող ունեցողներ",), "emp_20plus"), (("Ընդամենը",), "total"), (("Aragatsotn",), None),
])
def test_size_class(path, size):
    assert size_class(path) == size


def test_sex_and_residence():
    assert sex_area("Ընդամենը Total") == ("total", "total")
    assert sex_area("Կին Women") == ("female", "total")
    assert sex_area("Տղամարդ Men") == ("male", "total")
    assert sex_area("Գյուղ Rural") == ("total", "rural")
    assert sex_area("Working Age Population") is None


def test_sector_of_banner():
    assert sector_of("P U B L I C %") == "public"
    assert sector_of("NON - P U B L I C") == "non_public"
    assert sector_of("Ո Չ Պ Ե Տ Ա Կ Ա Ն") == "non_public"
    assert sector_of("ՊԵՏԱԿԱՆ, ընդամենը") == "public"
    assert sector_of("State (total)") == "public"  # the English edition of 2026
    assert sector_of("non-state (total)") == "non_public"
    assert sector_of("Public administration and defence") is None


# ----------------------------------------------------------------------------------------- sbs

def test_sbs_columns_by_label_and_year_of_the_title():
    b = SBSBuilder()
    sections = "BCDEFGHIJLMNPQR"
    rows = {0: [(0, ""), (1, "Number of economic entities"), (2, "Turnover excluding VAT"), (3, "")]}
    for i, s in enumerate(sections, 1):
        rows[i] = [(0, f"{s}. անվանում"), (1, f"{i} 000"), (2, "X" if s == "C" else f"{i}.5"),
                   (3, f"{s}. {SECTION_NAMES[s]}")]
    t = table(1, "Table 9. Economic entities of the Republic of Armenia in 2023 by NACE Rev. 2")
    obs = list(b.choose(b.candidates([(t, grid(rows))])))
    got = {(o.indicator, o.dims["nace"]): o.value for o in obs}
    assert got["enterprises", "C"] == 2000.0
    assert got["turnover", "B"] == 1.5
    assert ("turnover", "C") not in got  # X: not applicable
    assert {o.period_end.year for o in obs} == {2023}


# ----------------------------------------------------------------------------------------- sme

def sme_rows(sections: str, shift: float = 0) -> dict[int, list[tuple]]:
    rows = {0: [(0, "", 2, 1), (1, "Total", 2, 1), (2, "Micro", 1, 2), (4, "Small", 2, 1), (5, "Medium-Sized", 2, 1),
                (6, "Large", 2, 1)],
            1: [(2, "Total"), (3, "Of which with 0 wage-earners")]}
    for i, s in enumerate(sections, 2):
        rows[i] = [(0, f"{s}. {SECTION_NAMES[s]}"), (1, "14"), (2, "8"), (3, "5"), (4, "3"), (5, "2"), (6, "1")]
    n = len(sections)
    rows[n + 2] = [(0, "TOTAL"), *((c, str(int(v * n + shift))) for c, v in enumerate((14, 8, 5, 3, 2, 1), 1))]
    return rows


SME_SECTIONS = "BCDEFGHIJLMN"


def test_caption_year_and_subject():
    headings: dict[str, int] = {}
    text = ("8. Business Demographic Overview of Economic Entities in the Republic of Armenia in 2023 Table 8.1. Newly "
            "established economic entities by NACE Rev.2 sections and by size of economic entities")
    c, = captions_of(text, headings)
    assert (c.subject.code, c.rows, c.year) == ("enterprises_new", "nace", 2023)
    c, = captions_of("Table 8.4. Economic entities that terminated by regions (marzes)", headings)
    assert (c.subject.code, c.rows, c.year) == ("enterprises_closed", "marz", 2023)
    c, = captions_of("Աղյուսակ 9.2. Ավելացված արժեքի հարկն ըստ ՏԳՏԴ խմբ.2 բաժինների, 2022թ.", headings)
    assert (c.subject.code, c.rows, c.year) == ("tax_vat", "nace", 2022)
    c, = captions_of("Table 7.2. Structure of gross value added by NACE Rev.2 sections, 2023", headings)
    assert c.subject.code == ""  # a derived table


def test_caption_that_slipped_to_the_next_table():
    b = SMEBuilder()
    marz = {0: [(1, "Total"), (2, "Micro")], 1: [(0, "Yerevan"), (1, "10"), (2, "5")]}
    tables = [
        (table(1, "Table 3.1. Number of economic entities by NACE Rev.2 sections, 2022"), grid(sme_rows(SME_SECTIONS))),
        (table(2, "Figure 5. Structure, 2021"), grid(sme_rows(SME_SECTIONS))),
        (table(3, "Table 4.1. Turnover by NACE Rev.2 sections, 2022 million AMD Table 4.2. Turnover by regions "
                  "(marzes), 2022"), grid(marz)),
    ]
    captions = b.assign_captions(tables)
    assert {k: v.subject.code for k, v in captions.items()} == {1: "enterprises", 2: "turnover"}
    assert b.stats["captions_taken_from_next_table"] == 1


def test_sizes_when_the_group_of_the_micro_total_is_lost():
    b = SMEBuilder()
    head = {0: [(1, "Total"), (2, "Total"), (3, "Micro", 1, 2), (5, "Large", 1, 1)],
            1: [(3, "with 0 wage-earners"), (4, "with 1-4 Employees")]}
    cols, _ = b.columns(grid(head), head, lambda leaf: size_class(leaf.path), b._repair_sizes)
    assert [k for _leaf, k in cols] == ["total", "micro", "emp_0", "emp_1_4", "large"]


def test_values_of_a_word_row_follow_the_order_of_columns():
    rows = sme_rows(SME_SECTIONS)
    rows[3] = [(0, "C. Manufacturing", 1, 2), (2, "14"), (3, "8"), (5, "5"), (6, "3"), (7, "2"), (9, "1")]
    b = SMEBuilder()
    t = table(1, "Table 3.1. Number of economic entities by NACE Rev.2 sections, 2022")
    got = {(o.dims["nace"], o.dims["size"]): o.value for o in b.choose(b.candidates([(t, grid(rows))]))}
    assert [got["C", s] for s in ("total", "micro", "emp_0", "small", "medium", "large")] == [14, 8, 5, 3, 2, 1]


def test_edition_whose_sums_match_wins():
    title = "Table 3.1. Number of economic entities by NACE Rev.2 sections, 2022"
    b = SMEBuilder()
    wrong = (table(1, title, "xlsx", "hy", sha256="a"), grid(sme_rows(SME_SECTIONS, shift=7)))
    right = (table(2, title, "docx", "en", sha256="b"), grid(sme_rows(SME_SECTIONS)))
    obs = list(b.choose(b.rank_by_sums(b.candidates([wrong, right]))))
    total = next(o for o in obs if o.dims == {"nace": "total", "size": "total"})
    assert (total.value, total.source_sha256) == (14 * len(SME_SECTIONS), "b")
    assert b.stats["conflicts.enterprises"] == 6
    assert len(obs) == 6 * (len(SME_SECTIONS) + 1)  # one value, however many files repeat it


def test_size_defects():
    good = {("C", "total"): 10.0, ("C", "sme"): 9.0, ("C", "large"): 1.0, ("total", "total"): 10.0,
            ("total", "sme"): 9.0, ("total", "large"): 1.0}
    assert size_defects(good) == 0
    assert size_defects(good | {("total", "large"): 3.0}) == 2


def test_space_out_of_place_is_told_by_the_total():
    def obs(size, text, value, nace="I", indicator="turnover"):
        return Obs(indicator, {"nace": nace, "size": size}, "year", date(2020, 1, 1), date(2020, 12, 31), value, 1,
                   value_text=text)
    parts = [obs("micro", "25 459.9", 25459.9), obs("small", "36 853.3", 36853.3), obs("medium", "29 428.8", 29428.8),
             obs("large", "45 940.5", 45940.5)]
    whole = obs("total", "1 376 82.5", 137682.5)
    b = SMEBuilder()
    assert b.single_numbers([whole, *parts]) == [whole, *parts]
    assert b.stats == {"cells_confirmed_by_the_total": 1}
    # another total, no total at all, averages, which do not add up: not known to be one number
    for row in ([obs("total", "1 376 83.9", 137683.9), *parts], [obs("total", "1 376 82.5", 137682.5), *parts[:2]],
                [obs("total", "76 71", 7671.0, indicator="wage_average"), *parts]):
        b = SMEBuilder()
        assert b.single_numbers(row) == row[1:]
        assert b.stats["cells_with_several_numbers"] == 1


def test_dash_is_zero_for_counts_and_nothing_for_averages():
    b = SMEBuilder()
    rows = sme_rows(SME_SECTIONS)
    rows[2][6] = (6, "-")
    for subject, expected in (("Number of economic entities", 0.0), ("Average monthly nominal wages, AMD", None)):
        t = table(1, f"Table 3.1. {subject} by NACE Rev.2 sections, 2022")
        got = {(o.dims["nace"], o.dims["size"]): (o.value, o.value_text)
               for o in b.choose(b.candidates([(t, grid(rows))]))}
        assert got.get(("B", "large")) == (None if expected is None else (expected, "-"))


# ------------------------------------------------------------------------------- labour market

def employed_rows(values: list[str], first_row: int = 0) -> dict[int, list[tuple]]:
    rows = {first_row: [(0, "A-U"), (1, "Ընդամենը"), *((i, v) for i, v in enumerate(values, 2)), (9, "Total")]}
    for r, (s, name) in enumerate(SECTION_NAMES.items(), first_row + 1):
        rows[r] = [(0, s), (1, "անվանում"), *((i, f"{r}.{i}") for i in range(2, 2 + len(values))), (9, name)]
    return rows


HEADER = {0: [(0, "ՏԳՏԴ (խմբ.2) NACE (rev.2)", 2, 1), (2, "Ընդամենը Total", 1, 2), (4, "Տղամարդ Men", 1, 2),
              (6, "Կին Women", 1, 2)],
          1: [(2, "2021"), (3, "2022"), (4, "2021"), (5, "2022"), (6, "2021"), (7, "2022")]}


def test_header_in_a_table_of_its_own():
    b = LabourMarketBuilder()
    values = ["1 088.3", "1 134.8", "594.3", "637.9", "494.0", "496.9"]
    shares = (table(3, "Ընդամենի նկատմամբ, % As share of the total, %"), grid(employed_rows(["100"] * 6)))
    tables = [(table(1), grid(HEADER)), (table(2, "1 000 մարդ persons"), grid(employed_rows(values))),
              (table(4), grid(HEADER)), shares]
    obs = list(b.choose(b.candidates(tables)))
    assert {o.indicator for o in obs} == {"employed"}
    assert len(obs) == 22 * 6
    total = {(o.period_end.year, o.dims["sex"]): o.value for o in obs if o.dims["nace"] == "total"}
    assert total[2021, "total"] == 1088.3
    assert total[2022, "female"] == 496.9
    assert b.stats["tables_shares"] == 1


def test_table_without_years_is_skipped():
    b = LabourMarketBuilder()
    head = {0: [(0, "ՏԳՏԴ NACE"), (2, "Ընդամենը Total"), (3, "Տղամարդ Men"), (4, "Կին Women")]}
    body = employed_rows(["1 048.5", "601.1", "447.4"])
    assert not list(b.choose(b.candidates([(table(1), grid(head)), (table(2, "1000 մարդ persons"), grid(body))])))
    assert b.stats["tables_without_year"] == 1


def test_excel_sheet_takes_the_first_run_of_sections():
    rows = {0: [(1, "6. Social-Demographic Profile of Employed persons, 2024 (Main Job)", 1, 11)],
            1: [(2, "Working Age Population"), (3, "by Sex", 1, 2), (6, "Total"), (7, "by Sex", 1, 2)],
            2: [(3, "Men"), (4, "Women"), (7, "Men"), (8, "Women")],
            3: [(2, "1 000 persons", 1, 3), (6, "1 000 persons", 1, 3)],
            4: [(0, 1), (1, "Total National Employment"), (2, 2463.1), (3, 1133.7), (4, 1329.3), (6, 1186.7),
                (7, 669.7), (8, 517)],
            5: [(1, "by types of industry")]}
    for r, (s, name) in enumerate(SECTION_NAMES.items(), 6):
        rows[r] = [(0, s), (1, name), (6, float(r)), (7, r / 2), (8, r / 2)]
    rows[27] = [(1, "by major sectors of industry")]
    rows[28] = [(0, "A"), (1, "Agriculture"), (6, 999.0), (7, 1.0), (8, 1.0)]
    b = LabourMarketBuilder()
    t = table(1, rows[0][0][1], "xlsx")
    got = {(o.dims["nace"], o.dims["sex"]): o.value for o in b.choose(b.candidates([(t, grid(rows, True))]))}
    assert got["total", "total"] == 1186.7  # not the working age population
    assert got["A", "total"] == 6.0
    assert len(got) == 22 * 3


def test_labour_cost_of_two_years_side_by_side():
    names = ("Wages/salarys and other payments equal to it", "Employer expenses for social protection",
             "TOTAL EXPENSES")
    rows = {0: [(1, "Average monthly expenses per employee, 2023", 1, 4), (7, "2. Average Monthly Labour Cost", 1, 4)],
            1: [(c, n) for c, n in enumerate(names, 2)] + [(c, n) for c, n in enumerate(names, 8)],
            2: [(0, "NACE rev.2"), (2, "AMD", 1, 3), (6, "NACE rev.2"), (8, "AMD", 1, 3)],
            3: [(0, "A-S"), (1, "Total"), (2, 90), (3, 10), (4, 100), (6, "A-S"), (7, "Total"), (8, 95), (9, 11),
                (10, 106)]}
    for r, s in enumerate("ABCDEFGHIJKLMNOPQRS", 4):
        rows[r] = [(0, s), (1, SECTION_NAMES[s]), (2, r), (3, 1), (4, r + 1), (6, s), (7, SECTION_NAMES[s]), (8, r + 5),
                   (9, 2), (10, r + 7)]
    rows[24] = [(6, "NACE rev.2"), (8, "%, 2024/2023", 1, 3)]
    rows[25] = [(6, "A-S"), (7, "Total"), (8, 105.5), (9, 110.0), (10, 106.0)]
    b = LabourMarketBuilder()
    got = {(o.period_end.year, o.dims["nace"], o.dims["component"]): o.value
           for o in b.choose(b.candidates([(table(1, "", "xlsx"), grid(rows, True))]))}
    assert got[2023, "total", "total"] == 100
    assert got[2024, "total", "total"] == 106  # the change in % below is not read
    assert got[2024, "J", "wages"] == 18


TOURISM_CODES = ("4911, 4930, 5011", "5610, 5629, 5630.", "9000,9102, 9103.", "5510. 5520, 5590", "7911, 7912, 7990.")


def test_employed_in_tourism_by_year():
    """The block in per cent has its heads in another order: only the thousand persons are read."""
    shuffled = (TOURISM_CODES[3], TOURISM_CODES[1], TOURISM_CODES[0], TOURISM_CODES[4], TOURISM_CODES[2])
    rows = {0: [(1, "4. Employed Persons in the Tourism Sector by Year, 2020-2025 (Main Job)", 1, 9)],
            1: [(3, "Total employment"), (4, "Total"), *enumerate(TOURISM_CODES, 5), (11, "Total"),
                *enumerate(shuffled, 12), (18, "% of Total Employment in the Same Group")],
            3: [(2, "1 000 persons", 1, 8), (11, "% = 100", 1, 6)],
            4: [(1, 2025), (2, "Total"), (3, 1198.1), (4, 109.3), (5, 41.6), (6, 36.5), (7, 17.4), (8, 9.3), (9, 4.45),
                (18, 9.1)],
            5: [(2, "Yerevan city"), (3, 451), (4, 57.6), (5, 20.3), (6, 19.4), (7, 10.9), (8, 3.4), (9, 3.6),
                (11, 52.7), (12, 48.8), (13, 53.2), (14, 62.6), (15, 36.6), (16, 80.9), (18, 12.8)],
            6: [(2, "Marzes"), (3, 747.1), (4, 51.7), (5, 21.3), (6, 17.1), (7, 6.5), (8, 5.9), (9, 0.85), (18, 6.9)],
            7: [(1, 2024), (2, "Total"), (3, 1186.7), (4, 100.5), (5, 33), (6, 36.5), (7, 19.5), (8, 9), (9, 2.5),
                (18, 8.5)]}
    b = LabourMarketBuilder()
    obs = list(b.choose(b.candidates([(table(1, "", "xlsx"), grid(rows, True))])))
    got = {(o.period_end.year, o.dims["region"], o.dims["tourism"]): o.value for o in obs if o.indicator == "tourism_employed"}
    assert len(got) == 4 * 6
    assert got[2025, "total", "total"] == 109.3  # not the total employment before it
    assert got[2025, "total", "accommodation"] + got[2025, "total", "travel"] == pytest.approx(13.75)
    assert (got[2025, "yerevan", "transport"], got[2025, "marzes", "travel"], got[2024, "total", "culture"]) == (20.3, 0.85, 19.5)
    rate = {(o.period_end.year, o.dims["region"]): o.value for o in obs if o.indicator == "tourism_employment_rate"}
    assert rate == {(2025, "total"): 9.1, (2025, "yerevan"): 12.8, (2025, "marzes"): 6.9, (2024, "total"): 8.5}


def test_profile_of_the_employed_in_tourism():
    heads = [(c + k, text) for c in (2, 8) for k, text in enumerate(("Total", "by Sex", "", "by Residency"))]
    spans = [(c, text, 1, 2 if text.startswith("by") else 1) for c, text in heads if text]
    rows = {0: [(1, "2. Persons employed in the tourism sector1 by socio-demographic characteristics, 2025 (Main Job)", 1, 12)],
            1: spans,
            2: [(c + k, text) for c in (3, 9) for k, text in enumerate(("Men", "Women", "Urban", "Rural"))],
            3: [(2, "1 000 persons", 1, 5), (8, "1 000 persons", 1, 5)],
            4: [(1, "Total National Employment"), *enumerate((1198.1, 697.5, 500.6, 754.6, 443.5), 2),
                *enumerate((109.26, 73.7, 35.56, 89.81, 19.44), 8)],
            5: [(1, "15-24"), *enumerate((77.5, 47.8, 29.7, 47.1, 30.4), 2), *enumerate((9.8, 6.5, 3.4, 8.1, 1.7), 8)],
            6: [(1, "Yerevan city"), *enumerate((451, 249, 201.9, 451, "x"), 2), *enumerate((57.6, 38.9, 18.7, 57.6, "x"), 8)],
            7: [(0, 5), (1, "Informal Employment"), *enumerate((328.9, 223.9, 104.9, 111.6, 217.3), 2),
                *enumerate((23, 19.7, 3.23, 17.1, 5.9), 8)],
            8: [(1, "Average monthly net wage (employees), AMD"), *enumerate((179197, 208931, 143578, 186381, 156513), 2),
                *enumerate((178888, 196130, 150502, 181887, 161170), 8)],
            9: [(0, TOURISM_CODES[4]), (1, "Travel agencies"), *enumerate((4.45, 1.32, 3.14, 4.03, 0.42), 8)]}
    b = LabourMarketBuilder()
    got = {(o.indicator, tuple(o.dims.values())): o.value
           for o in b.choose(b.candidates([(table(1, "", "xlsx"), grid(rows, True))]))}
    assert got["tourism_employed", ("total", "total", "female", "total")] == 35.56
    assert got["tourism_employed", ("travel", "total", "total", "rural")] == 0.42
    assert got["tourism_employed_by_trait", ("age_15_24", "male", "total")] == 6.5
    assert got["tourism_employed_by_trait", ("informal", "total", "total")] == 23
    assert got["tourism_net_wage", ("total", "total")] == 178888  # of tourism, not of all the employees
    assert ("tourism_employed", ("total", "yerevan", "total", "rural")) not in got  # "x"
