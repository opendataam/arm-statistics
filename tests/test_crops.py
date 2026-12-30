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
    assert key("Աղյուսակ 3.9. Խոշոր եղջերավոր անասունների գլխաքանակը հունվարի 1-ի դրությամբ, ըստ մարզերի") is None
    assert key("47.3 1230 9453 բերքատվությունը (ց/հա) 2003 2004") is None  # a strip of the table itself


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

    def staging_cells(self, tables):
        ids = {t["table_id"] for t in tables}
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
    """Livestock in the grid of a crop is a table of its own; a table without a crop is matched as in
    every bulletin, whatever the crops are."""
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
    assert grape_table["subject"].key == "grapes|all" and cattle_table["subject"] is None
    assert groups[2].code == groups[3].code == alone[2].code
    assert len({groups[t["table_id"]].code for t in tables}) == 3
    years = {o["col_label"] for o in builder._observations(ctx, tables) if o["table_id"] == cattle_table["table_id"]}
    assert years == {"2000", "2001", "2002", "2003"}  # its own years, not those of the grapes
