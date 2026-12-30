"""The crop of the tables of sown areas, yield and harvest (``fsp``, ``crop_harvest``)."""

from datetime import date

from armstat.series.bulletin import CropHarvestBuilder, FspBuilder
from armstat.series.crops import (
    CropHarvestHeadings,
    FspHeadings,
    block,
    complete_measures,
    find_section,
    heading_rows,
    numbers_of,
    page_sections,
    under_two_headings,
)

MARZES = ["ՀՀ ընդամենը", "Արարատ", "Գեղարքունիք", "Լոռի"]
POTATOES = "Կարտոֆիլի ցանքատարածությունները, միջին բերքատվությունը և համախառն բերքը"
MELONS = "Բոստանային մշակաբույսերի ցանքատարածությունները, միջին բերքատվությունը և համախառն բերքը"


def _cells(rows, table_id=1):
    """Cells of a grid from {row: {column: text or number}}."""
    return [{"table_id": table_id, "row": r, "col": c, "row_span": 1, "col_span": 1, "text": str(v),
             "number": float(v) if isinstance(v, int | float) else None}
            for r, row in rows.items() for c, v in row.items()]


def _marz_rows(first, values):
    return {first + i: {0: m, **{c + 1: v for c, v in enumerate(row)}}
            for i, (m, row) in enumerate(zip(MARZES, values, strict=True))}


# ------------------------------------------------------------------ headings

def test_fsp_headings_name_the_crop_and_the_measures():
    def key(text):
        s = FspHeadings.subject(text)
        return s and s.key

    assert key("Աղյուսակ 3.4. Կարտոֆիլի ցանքատարածություններ, միջին բերքատվություն և համախառն բերք, ըստ մարզերի*") \
        == key(f"Աղյուսակ 3.3\n{POTATOES} *") == "potatoes|all"  # the number of the table changes
    assert key("Աղյուսակ 3.2. Հացահատիկային և հատիկաընդեղենային մշակաբույսերի ցանքատարածություններ, միջին "
               "բերքատվություն և համախառն բերք") == "grain|all"
    assert key("Հացահատիկի համախառն բերքը") == "grain|harvest"  # a table of one measure is another table
    assert key("Խաղողի տարածությունները") == "grapes|area"
    assert key("Աղյուսակ 3.9. Պարենամթերքի արտահանումը, ըստ մարզերի") is None
    assert key("47.3 1230 9453 բերքատվությունը (ց/հա) 2003 2004") is None  # a strip of the table itself


def test_fsp_headings_name_the_topic_of_the_other_tables_by_marz():
    def topic(text, of=FspHeadings.subject):
        s = of(text)
        return s and s.topic and s.crop

    cattle = "Աղյուսակ 3.9.\nTable 3.9.\nԽոշոր եղջերավոր անասունների գլխաքանակը հունվարի 1-ի դրությամբ, ըստ մարզերի*"
    assert topic(cattle, FspHeadings.of_section) == topic("Number of cattles as of January 1, by marzes and Yerevan sity*") == "cattle"
    assert topic("Խոշոր եղջրավոր անասունների գլխաքանակը ըստ մարզերի") == "cattle"  # as it was printed in some issues
    assert topic("Պաշտոնապես գրանցված գործազրկության մակարդակն ըստ մարզերի") == "registered_unemployment"
    assert topic("Գործազրկության մակարդակ, ըստ մարզերի և Երևան քաղաքի Unemployment rate by marzes") == "unemployment"
    # a Word issue keeps the last line of a heading; that of the food names it
    assert topic("types of settlement and vulnerable groups (monthly average)* դրամ drams") == "consumer_spending"
    assert topic("Per capita expenditures of the household on food, by marzes, types of settlement and vulnerable groups "
                 "(monthly average)* drams") == "food_spending"
    # a caption may begin with the notes of the table before; a section begins with its heading
    assert topic("* Կովերի գլխաքանակը ճշգրտվել է։ Խոզերի գլխաքանակը հունվարի 1-ի դրությամբ") == "pigs"
    assert topic("Աղյուսակ 2.1 Մակրոտնտեսական ցուցանիշներ … Աղքատության մակարդակը նվազել է", FspHeadings.of_section) is None
    # the year of the data stays in the title, the years of the columns do not
    title = FspHeadings.of_section("Աղյուսակ 3.11. Մորեխների առկայությունը, ըստ մարզերի, 2008թ. 1234 567").title
    assert title.endswith("2008թ. 1234 567") or title.endswith("2008թ.")
    assert FspHeadings.of_section("Աղյուսակ 4.2. Միջին անվանական աշխատավարձն ըստ մարզերի 2001 2002").title.endswith("մարզերի")


def test_crop_harvest_headings():
    of = CropHarvestHeadings.of_section
    potatoes = of("5. Կարտոֆիլի ցանքային տարածությունները, համախառն բերքը և միջին\nբերքատվությունը, ըստ մարզերի")
    assert potatoes.measures == "all"
    assert potatoes == of("5. Կարտոֆիլի\nցանքային տարածությունները, համախառն բերքը և միջին\nբերքատվությունը, ըստ մարզերի")
    # a subheading names the crop only; the column below it is not a part of the heading
    carrots = of("6.7 Սեղանի գազար\nՑանքային տարածությունը, հա")
    assert (carrots.key, carrots.title) == (of("6.8 Գազար").key, "Սեղանի գազար")  # numbers change, words hardly
    assert of("6.1 Կաղամբ բոլոր տեսակի\nՑանքային տարածությունը, հա").key == of("6.1 Կաղամբ\nCabbage").key
    assert of("3.2.1 Աշնանացան ցորեն").key != of("3.3.1 Գարնանացան ցորեն").key
    assert of("1.5 տոննա") is None and of("Արարատ 5. ") is None
    # the last heading of a caption: before it stand the notes of the table above
    assert CropHarvestHeadings.subject("* Ներառյալ 1. ջերմոցները 6.2 Վարունգ Cucumber").title == "Վարունգ"


# ------------------------------------------------------------------ the page

def test_the_page_tells_the_heading_by_the_numbers_of_the_table():
    text = ("Արարատ 1111 2222 3333\nԱղյուսակ 3.4\nԿարտոֆիլի ցանքատարածությունները, …\n10574 9453 9933\n"
            "Աղյուսակ 3.5\nԲոստանային մշակաբույսերի ցանքատարածությունները, …\n3386 3333 3853")
    parts = page_sections(text, FspHeadings)
    assert [bool(t) for t, _ in parts] == [False, True, True]
    assert find_section(numbers_of(["10574", "9453", "9933"]), parts) == 1
    assert find_section(numbers_of(["3386", "3333", "3853"]), parts) == 2
    assert find_section(numbers_of(["1111", "2222", "3333"]), parts) == 0  # the end of the table of the page before
    assert find_section(numbers_of(["10574", "9453", "3386", "3853"]), parts) is None
    assert find_section(numbers_of(["7777", "8888"]), parts) is None
    assert find_section(numbers_of(["10574"]), parts) is None  # one number proves nothing


def test_a_grid_under_two_headings():
    a, b = [str(1000 + i) for i in range(20)], [str(2000 + i) for i in range(20)]
    parts = [(None, numbers_of([])), ("A", numbers_of(a)), ("B", numbers_of(b))]
    assert under_two_headings(numbers_of(a + b), parts)
    assert not under_two_headings(numbers_of(a), parts)
    assert not under_two_headings(numbers_of(a[:3] + b[:3]), parts)  # too few to tell


# ------------------------------------------------------------------ the grid

def test_heading_rows():
    cells = _cells({0: {0: 26, 14: "Աղյուսակ", 15: 3.2}, 1: {0: POTATOES}, 2: {1: 2000, 2: 2001}, 3: {0: "Արարատ", 1: 5},
                    4: {0: "Աղյուսակ 3.5. Բոստանային մշակաբույսերի ցանքատարածություններ"}, 5: {0: 1, 1: "Աղյուսակ 3.6"},
                    6: {0: "Արարատ", 1: 7}})
    assert heading_rows(cells, FspHeadings) == [
        (0, 1, f"26 Աղյուսակ 3.2 {POTATOES}"),  # the number apart from the words
        (4, 4, "Աղյուսակ 3.5. Բոստանային մշակաբույսերի ցանքատարածություններ"), (5, 5, "Աղյուսակ 3.6")]


def test_block_repairs_the_row_of_years_and_drops_column_numbers():
    years = {1: 1999, 2: 2000, 3: 20011}  # "2001" with the footnote 1
    n = block("pdf", _cells({4: years, **_marz_rows(5, [(300, 310, 290), (10, 14, 12), (130, 14, 150), (70, 61, 50)])}), 4, 9)
    assert {o["col"]: o["col_label"] for o in n.observations} == {1: "1999", 2: "2000", 3: "2001"}
    assert min(o["row"] for o in n.observations) == 5  # rows of the grid, not of the block

    cells = _cells({0: {1: 1999, 2: 2000, 3: "2001 2002"}, **_marz_rows(1, [(300, 310, 290), (10, 14, 12), (130, 14, 150), (70, 61, 50)])})
    for c in cells:
        if c["col"] == 3:  # two numbers run together
            c["number"] = 20012002.0 if c["row"] == 0 else 1279601439130.0
    n = block("pdf", cells, 0, 5)
    assert {o["col"]: o["col_label"] for o in n.observations} == {1: "1999", 2: "2000"}

    header = {0: {1: "Ցանքային տարածությունը, հա", 2: "Հավաքված բերքը, ցենտներ"}, 1: {0: "Ա", 1: 1, 2: 2}}
    n = block("sheet", _cells({**header, **_marz_rows(2, [(300, 310), (10, 14), (130, 14), (70, 61)])}), 0, 6)
    assert {o["row"] for o in n.observations} == {2, 3, 4, 5}


def test_measures_above_a_part_of_their_years():
    labels = {1: "Տարածությունները (հա) | 2000", 2: "2001", 3: "2000", 4: "Բերքատվությունը (ց/հա) | 2001",
              5: "Համախառն | 2000", 6: "բերքը (ց) | 2001"}
    assert complete_measures(labels) == {
        1: "Տարածությունները (հա) | 2000", 2: "Տարածությունները (հա) | 2001", 3: "Բերքատվությունը (ց/հա) | 2000",
        4: "Բերքատվությունը (ց/հա) | 2001", 5: "Համախառն բերքը (ց) | 2000", 6: "Համախառն բերքը (ց) | 2001"}
    assert complete_measures({1: "2000", 2: "2001"}) == {}  # one run: the measure is in the title
    assert complete_measures({1: "Ցանքային տարածությունը", 2: None}) == {}


# ------------------------------------------------------------------ the builder

class _Context:
    def __init__(self, cells, pages=None):
        self.cells, self.pages = cells, pages or {}

    def staging_cells(self, tables, if_merged=()):
        ids = {t["table_id"] for t in [*tables, *if_merged]}
        return [dict(c) for c in self.cells if c["table_id"] in ids]

    def staging_pages(self, tables):
        return self.pages

    def staging_observations(self, tables):
        return [{"table_id": t["table_id"], **o} for t in tables
                for o in block(t["source"], self.staging_cells([t]), 0, 99).observations]


def _table(table_id, **kw):
    return {"table_id": table_id, "sha256": f"f{table_id}", "table_no": 1, "sheet_name": None, "title": None, "caption": None,
            "unit": None, "source": "pdf", "page_no": 1, "n_cols": 7, "pub_id": table_id, "section": "-", "text_script": "hy",
            "header_text": "Ցանքատարածությունները (հա) | Բերքատվությունը (ց/հա) | 2000 | 2001", "n_numbers": 24,
            "row_labels": " | ".join(MARZES), "published_date": date(2005, 1, table_id), **kw}


HEADER = {1: {1: "Ցանքատարածությունները (հա)", 2: "Ցանքատարածությունները (հա)", 3: "Բերքատվությունը (ց/հա)",
              4: "Բերքատվությունը (ց/հա)"}, 2: {1: 2000, 2: 2001, 3: 2000, 4: 2001}}
AREAS = [(34202, 31752, 85.1, 114.6), (1091, 904, 187.2, 213.1), (9933, 10484, 96.1, 122.1), (10017, 8162, 74.2, 98.1)]
SMALL = [(3386, 3333, 156.1, 165.1), (488, 542, 188.2, 178.5), (0, 0, 0, 0), (17, 18, 23.6, 51.6)]


def _words(values):
    return "2000 2001 2000 2001 " + " ".join(str(v) for row in values for v in row)


def test_tables_with_equal_rows_and_columns_are_told_apart_by_the_page():
    """The captions are the same or lost, the page has the headings."""
    grid = {**HEADER, **_marz_rows(3, AREAS)}
    small = {**HEADER, **_marz_rows(3, SMALL)}
    tables = [_table(1, caption="34202 1091 9933"), _table(2, caption="3386 488"), _table(3, caption="34202 31752"),
              _table(4, caption="85.1 187.2")]
    pages = {("f1", 1): f"Աղյուսակ 3.4\n{POTATOES}\n{_words(AREAS)}", ("f2", 1): f"Աղյուսակ 3.5\n{MELONS}\n{_words(SMALL)}",
             ("f3", 1): f"Աղյուսակ 3.3\n{POTATOES}\n{_words(AREAS)}", ("f4", 1): "a scan without a text"}
    ctx = _Context(_cells(grid, 1) + _cells(small, 2) + _cells(grid, 3) + _cells(grid, 4), pages)
    builder = FspBuilder()
    tables = builder._prepare_tables(ctx, tables)
    code = {t: g.code for t, g in builder._cluster(tables).items()}
    assert code[1] == code[3] and len({code[1], code[2], code[4]}) == 3  # the fourth joins none of the crops
    assert builder.stats["tables_crop_unknown"] == 1
    assert [t["title"] for t in tables[:2]] == [POTATOES, MELONS]


def test_a_grid_with_two_tables_is_split():
    grid = {0: {0: 26, 3: "Աղյուսակ", 4: 3.4}, 1 + 0: {0: POTATOES}}
    grid |= {r + 1: row for r, row in HEADER.items()} | _marz_rows(4, AREAS)
    grid |= {8: {3: "Աղյուսակ", 4: 3.5}, 9: {0: MELONS}} | {r + 9: row for r, row in HEADER.items()} | _marz_rows(12, SMALL)
    ctx = _Context(_cells(grid))
    builder = FspBuilder()
    tables = builder._prepare_tables(ctx, [_table(1)])
    assert [t["subject"].key for t in tables] == ["potatoes|all", "melons|all"]
    groups = builder._cluster(tables)
    assert len({g.code for g in groups.values()}) == 2
    by_table = {t["table_id"]: t["subject"].crop for t in tables}
    got = {(by_table[o["table_id"]], o["row_label"], o["col_label"]): (o["value"], o["row"])
           for o in builder._observations(ctx, tables)}
    assert got["potatoes", "Գեղարքունիք", "Ցանքատարածությունները (հա) | 2001"] == (10484, 6)  # the row in the grid
    assert got["melons", "ՀՀ ընդամենը", "Ցանքատարածությունները (հա) | 2000"] == (3386, 12)


def test_the_table_above_the_first_heading_of_a_grid_is_kept():
    grid = {**HEADER, **_marz_rows(3, AREAS), 7: {0: f"Աղյուսակ 3.5 {MELONS}"}}
    grid |= {r + 7: row for r, row in HEADER.items()} | _marz_rows(10, SMALL)
    pages = {("f1", 1): f"Աղյուսակ 3.4\n{POTATOES}\n{_words(AREAS)}\nԱղյուսակ 3.5\n{MELONS}\n{_words(SMALL)}"}
    tables = FspBuilder()._prepare_tables(_Context(_cells(grid), pages), [_table(1)])
    assert [t["subject"].key for t in tables] == ["potatoes|all", "melons|all"]


def test_blocks_of_a_sheet_and_the_rows_on_the_next_page():
    def crop(first, heading, values):
        return {first: {0: heading}, first + 1: {1: "Ցանքային տարածությունը, հա", 2: "Հավաքված բերքը, ցենտներ"},
                first + 2: {1: 1, 2: 2}, **_marz_rows(first + 3, values)}

    a, b = [(2660, 90), (1090, 41), (51, 12), (42, 13)], [(921, 77), (203, 71), (52, 14), (43, 15)]
    # the blocks stand in another order in the second workbook
    one = crop(0, "6.7 Գազար\nCarrot", a) | crop(8, "6.8 Սոխ\nOnion", b)
    two = crop(0, "6.7 Գլուխ սոխ\nOnion", b) | crop(8, "6.8 Սեղանի գազար\nCarrot", a)
    ctx = _Context(_cells(one, 1) + _cells(two, 2))
    builder = CropHarvestBuilder()
    tables = builder._prepare_tables(ctx, [_table(i, source="sheet", sheet_name="Sheet5") for i in (1, 2)])
    groups = builder._cluster(tables)
    assert [groups[t["table_id"]].code for t in tables] == [groups[tables[i]["table_id"]].code for i in (0, 1, 1, 0)]
    values = {o["value"] for o in builder._observations(ctx, tables)}
    assert values == {v for row in a + b for v in row}  # without the column numbers 1 and 2

    # a table of a PDF goes on above the first heading of the next page
    head = {0: {1: "Ցանքային տարածությունը, հա", 2: "Հավաքված բերքը, ցենտներ"}}
    ctx = _Context(_cells({**head, **_marz_rows(1, a)}, 1) + _cells({0: {0: "Տավուշ", 1: 77, 2: 88}}, 2),
                   {("f", 1): f"6.7 Գազար\n{_words(a)}", ("f", 2): "Տավուշ 77 88\n6.8 Սոխ\n921 77 203 71"})
    kw = {"sha256": "f", "pub_id": 1, "n_cols": 3, "header_text": None}
    builder = CropHarvestBuilder()
    tables = builder._prepare_tables(ctx, [_table(1, **kw), _table(2, **kw, table_no=2, page_no=2) | {"row_labels": "Տավուշ"}])
    groups = builder._cluster(tables)
    assert groups[1] is groups[2]
    assert {o["col_label"] for o in builder._observations(ctx, tables) if o["row_label"] == "Տավուշ"} == {
        "Ցանքային տարածությունը, հա", "Հավաքված բերքը, ցենտներ"}


def test_the_other_tables_keep_their_groups():
    """Livestock in the grid of a crop is a table of its own; a table without a crop or a topic is
    matched as in every bulletin, whatever the crops are."""
    cattle = "Խոշոր եղջերավոր անասունների գլխաքանակը հունվարի 1-ի դրությամբ*"
    grapes = "Խաղողի տարածությունները, միջին բերքատվությունը և համախառն բերքը*"
    grid = {0: {0: f"Աղյուսակ 3.8. {grapes}"}, **HEADER, **_marz_rows(3, AREAS), 7: {0: f"35 Աղյուսակ 3.9. {cattle}"},
            8: {1: 2000, 2: 2001, 3: 2002, 4: 20031}, **_marz_rows(9, [(71428, 77687, 79908, 88982), (512, 498, 530, 541),
                                                                     (6120, 6233, 6390, 6411), (4087, 4120, 4333, 4390)])}
    plain = {0: {1: 2000, 2: 2001}, 1: {0: "Արական", 1: 151, 2: 156}, 2: {0: "Իգական", 1: 161, 2: 166}}
    ctx = _Context(_cells(grid, 1) + _cells(plain, 2) + _cells(plain, 3))
    tables = [_table(1), *(_table(i, title="Բնակչության թվաքանակն ըստ սեռի", header_text="2000 | 2001",
                                  row_labels="Արական | Իգական", n_numbers=4) for i in (2, 3))]
    others = FspBuilder()
    alone = others._cluster(others._prepare_tables(ctx, [dict(t) for t in tables[1:]]))
    builder = FspBuilder()
    tables = builder._prepare_tables(ctx, tables)
    groups = builder._cluster(tables)
    grape_table, cattle_table = tables[:2]
    assert grape_table["subject"].key == "grapes|all" and cattle_table["subject"].crop == "cattle"
    assert groups[2].code == groups[3].code == alone[2].code
    assert len({groups[t["table_id"]].code for t in tables}) == 3
    years = {o["col_label"] for o in builder._observations(ctx, tables) if o["table_id"] == cattle_table["table_id"]}
    assert years == {"2000", "2001", "2002", "2003"}  # its own years, not those of the grapes


def test_tables_of_other_topics_are_told_apart():
    """The number of cows and of pigs: the same marzes and years; the captions of a turned page were lost."""
    cows, pigs = "Կովերի գլխաքանակը հունվարի 1-ի դրությամբ, ըստ մարզերի", "Խոզերի գլխաքանակը հունվարի 1-ի դրությամբ, ըստ մարզերի"
    years = {1: {1: 2003, 2: 2004}}
    n_cows, n_pigs = [(283000, 290100), (33100, 34500), (42900, 43700), (41800, 42200)], [(111000, 85400), (14300, 9800), (5400, 4400), (8200, 7300)]
    a, b = _cells({**years, **_marz_rows(2, n_cows)}, 1), _cells({**years, **_marz_rows(2, n_pigs)}, 2)
    a3, b4 = [{**c, "table_id": 3} for c in a], [{**c, "table_id": 4} for c in b]
    pages = {("f1", 1): f"Աղյուսակ 3.10\n{cows}\n2003 2004 {_words(n_cows)}", ("f1", 2): f"Աղյուսակ 3.11\n{pigs}\n2003 2004 {_words(n_pigs)}"}
    kw = {"header_text": "2003 | 2004", "n_numbers": 8}
    tables = [_table(1, sha256="f1", caption="283000 33100", pub_id=1, **kw),
              _table(2, sha256="f1", caption="111000 14300", pub_id=1, table_no=2, page_no=2, **kw),
              _table(3, source="docx", caption="Number of cows as of January 1, by marzes*", **kw),
              _table(4, source="docx", caption="Number of pigs as of January 1, by marzes*", **kw)]
    ctx = _Context(a + b + a3 + b4, pages)
    builder = FspBuilder()
    tables = builder._prepare_tables(ctx, tables)
    code = {t: g.code for t, g in builder._cluster(tables).items()}
    assert code[1] == code[3] != code[2] == code[4]
    assert [t["title"] for t in tables[:2]] == [cows, pigs]
    assert {t["section"] for t in tables} == {"-"}


def test_the_rest_of_a_table_has_the_topic_of_the_table_before():
    """"Աղյուսակ 3.9.-ի շարունակություն" and "Աղյուսակ 5.11.-ի շարունակություն" have equal titles, rows and columns."""
    tables = []
    for pub in (1, 2):
        for no, caption in enumerate(("Poverty incidence by marzes*", "Աղյուսակ 5.11.-ի շարունակություն",
                                      "Monthly average nominal wages by marzes", "Աղյուսակ 4.2.-ի շարունակություն"), 1):
            tables.append(_table(pub * 10 + no, source="docx", sha256=f"f{pub}", pub_id=pub, table_no=no, caption=caption,
                                 header_text="2003 | 2004", published_date=date(2010, pub, 1)))
    builder = FspBuilder()
    tables = builder._prepare_tables(_Context([]), tables)
    assert [t["subject"].crop for t in tables[:4]] == ["poverty", "poverty", "wages", "wages"]
    code = {t: g.code for t, g in builder._cluster(tables).items()}
    assert [code[10 + n] for n in range(1, 5)] == [code[20 + n] for n in range(1, 5)]
    assert not {code[11], code[12]} & {code[13], code[14]}


def test_a_topic_needs_the_marzes():
    t = _table(1, source="docx", caption="Աղքատության մակարդակն ըստ բնակավայրի տեսակի", row_labels="Քաղաք | Գյուղ")
    assert "subject" not in FspBuilder()._prepare_tables(_Context([]), [t])[0]


def test_products_of_the_livestock_are_tables_of_their_own():
    """The blocks have equal rows; the block of the milk goes on at the top of the next page."""
    sold, milk, eggs = "Իրացվել է անասուն և թռչուն սպանդի համար (կենդանի քաշով, հազ. տոննա1)", "Կաթ (հազ.տոննա)", "Ձու (մլն.հատ)"
    marz = {name: i for i, name in enumerate(["ՀՀ ընդամենը", "Արարատ", "Գեղարքունիք", "Լոռի", "Կոտայք", "Շիրակ"], 1)}

    def rows(first, names, base):
        return {first + i: {0: n, 1: base + marz[n], 2: base + marz[n] + 0.5} for i, n in enumerate(names)}

    names, years = list(marz), {1: 2004, 2: 2005}
    page1 = {0: {0: sold}, 1: years, **rows(2, names, 100), 8: {0: milk}, **rows(9, names[:3], 200)}
    page2 = {0: years, **rows(1, names[3:], 200), 4: {0: eggs}, **rows(5, names, 300)}
    ctx = _Context(_cells(page1, 1) + _cells(page2, 2))
    kw = {"source": "docx", "sha256": "f", "pub_id": 1, "n_cols": 3, "header_text": "2004 | 2005"}
    tables = [_table(1, caption="Livestock production by marzes", row_labels=" | ".join(names), **kw),
              _table(2, caption="Աղյուսակ 3.21.-ի շարունակություն", row_labels=" | ".join(names), table_no=2, **kw)]
    builder = FspBuilder()
    tables = builder._prepare_tables(ctx, tables)
    assert [t["subject"].crop for t in tables] == ["livestock_sold", "milk", "milk", "eggs"]
    groups = builder._cluster(tables)
    codes = [groups[t["table_id"]].code for t in tables]
    assert codes[1] == codes[2] and len(set(codes)) == 3
    code = {t["table_id"]: groups[t["table_id"]].code for t in tables}
    got = {(code[o["table_id"]], o["row_label"]): o["value"] for o in builder._observations(ctx, tables) if o["col"] == 1}
    assert len(got) == 18  # nothing is lost
    assert [got[codes[i], "Լոռի"] for i in (0, 1, 3)] == [104, 204, 304]
    assert (tables[0]["unit"], tables[3]["unit"]) == (sold, eggs)


def test_a_continued_table_has_the_heading_of_its_number():
    """The table before is not always the one that goes on; the heading of the number is in the text."""
    text = ("(Աղյուսակ 3.9): Այսպես Աղյուսակ 3.9. Մորեխների առկայությունը, ըստ մարզերի, 2008թ. 5 7 "
            "Աղյուսակ 3.10. Պարենի սպառումն ըստ մարզերի* 11 Աղյուսակ 3.9.-ի շարունակություն 8")
    assert FspHeadings.numbered(text) == {"3.9": "Մորեխների առկայությունը, ըստ մարզերի, 2008թ. 5 7",
                                          "3.10": "Պարենի սպառումն ըստ մարզերի"}
    assert FspHeadings.continued("42 Աղյուսակ 3.10.-ի շարունակություն Table 3.10. continuation") == "3.10"
    assert FspHeadings.continued("Աղյուսակ 3.10. Պարենի սպառումն") is None
    kw = {"source": "docx", "sha256": "f", "pub_id": 1, "header_text": "2003 | 2004"}
    tables = [_table(1, caption="Unemployment rate by marzes", **kw), _table(2, caption="Prices", row_labels="Հաց | Կաթ", table_no=2, **kw),
              _table(3, caption="Աղյուսակ 3.9.-ի շարունակություն", table_no=3, **kw),
              _table(4, caption="Աղյուսակ 3.10.-ի շարունակություն", table_no=4, **kw),
              _table(5, caption="Աղյուսակ 7.7.-ի շարունակություն", table_no=5, **kw)]
    builder = FspBuilder()
    tables = builder._prepare_tables(_Context([], {("f", 1): text}), tables)
    assert [t["subject"].crop if t.get("subject") else None for t in tables] == [
        "unemployment", None, "locusts", "պարենիսպառումնըստմարզերի", "պարենիսպառումնըստմարզերի"]
    assert tables[2]["title"].startswith("Մորեխների") and "2008թ." in tables[2]["title"]
    code = {t: g.code for t, g in builder._cluster(tables).items()}
    # there is no heading 7.7: the topic of the table before, but equal rows of one issue are two tables
    assert len(set(code.values())) == 5
