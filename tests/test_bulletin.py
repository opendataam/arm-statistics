"""Units, shares and Russian names of the generic bulletin builder."""

from collections import Counter
from datetime import date

from armstat.series.align import TableCells, align_positions, align_table
from armstat.series.bulletin import SVBuilder, find_unit, find_units, join_split_words, loose_key, title_unit
from armstat.series.matching import Group, cluster, make_signature
from armstat.series.subjects import cut_beginnings, subject_of

REGIONS = [("Ընդամենը", "Всего"), ("ք. Երևան", "г. Ереван"), ("Արագածոտն", "Арагацотн"), ("Շիրակ", "Ширак"),
           ("Սյունիք", "Сюник")]
WAGES = [(298879.0, 307631.0, 102.9), (347002.0, 355563.0, 102.5), (157078.0, 165109.0, 105.1),
         (150454.0, 160789.0, 106.9), (306283.0, 345048.0, 112.7)]


def _obs(rows, labels, first_row, col_labels):
    return [{"row": first_row + i, "col": c + 1, "row_label": labels[i], "row_label_inherited": False,
             "row_group": None, "col_label": col_labels[c], "value": v, "value_text": str(v)}
            for i, vals in enumerate(rows) for c, v in enumerate(vals)]


def test_units():
    assert find_unit("ընթացիկ գներով, մլն.դրամ")[0] == "mln_amd"
    assert find_unit("դրամական փոխանցումներ")[0] is None  # "monetary", not drams
    assert find_unit("մարդկային կապիտալ")[0] is None  # "human", not persons
    assert find_unit("մլն. խոր. մ")[0] == "mln_m3"
    assert find_unit("մլն տոննա-կմ")[0] == "mln_tkm"
    assert find_unit("Գրանցված դեպքերի քանակը, միավոր")[0] == "units"
    assert find_unit("ՀՀ վարչատարածքային միավորների և սեռի")[0] is None  # administrative units
    assert find_units("մլն դրամ") == ["mln_amd"]  # the compound unit hides "դրամ"
    assert find_unit("(հազար մարդ)")[0] == "th_persons"  # "thousand" written in full
    assert find_unit("(1 000 մարդ/person)")[0] == "th_persons"
    assert find_unit("100 000 բնակչի հաշվով")[0] == "per_100k"
    assert find_unit("միլիոն դրամ")[0] == "mln_amd"
    assert find_unit("Կենցաղային ժամացույցներ հատ")[0] == "pcs"
    assert find_unit("Ձու, մլն. հատ")[0] == "mln_pcs"
    assert find_unit("Աղյուսակի հատված")[0] is None  # "section", not pieces
    assert title_unit("ՀՀ արտաքին առևտուրն ըստ առանձին երկրների հազ. դոլար") == "th_usd"
    assert title_unit("Աշխատողների թվաքանակը (հազ. մարդ) և միջին աշխատավարձը (դրամ)") is None  # two units
    assert title_unit("Հիվանդությունների բացարձակ և հարաբերական ցուցանիշները, միավոր") is None  # mixed
    assert title_unit("ամսվա վերջի դրությամբ, մլն. դրամ Ֆինանսական շուկայի տոկոսադրույքները %") is None


def test_russian_rows_are_aligned_by_values_not_position():
    cols = ["Ընդամենը, դրամ | 2025թ.", "Ընդամենը, դրամ | 2026թ.", "% | 2026թ. / 2025թ."]
    hy = TableCells.from_obs(_obs(WAGES, [h for h, _ in REGIONS], 7, cols))
    # the Russian sheet has one title row less and the regions in another order
    order = [0, 1, 3, 2, 4]
    ru = TableCells.from_obs(_obs([WAGES[i] for i in order], [REGIONS[i][1] for i in order], 6,
                                  ["Всего, драм | 2025г.", "Всего, драм | 2026г.", "% | 2026г. / 2025г."]))
    other = TableCells.from_obs(_obs([(1.0, 2.0, 3.0)], ["Прочее"], 6, ["x", "y", "z"]))
    stats = Counter()
    al = align_table(hy, [(11, 1, other), (12, 2, ru)], hy_table_no=1, stats=stats)
    assert al is not None and al.ru_table_id == 12  # chosen by values although table_no differs
    assert stats["ru_table_other_no"] == 1
    assert {hy.row_labels[r]: name for r, name in al.rows.items()} == dict(REGIONS)
    assert al.cols[1].startswith("Всего, драм")
    assert align_table(hy, [(11, 1, other)], hy_table_no=1) is None  # no shared values: no names


def test_offset_places_rows_with_repeated_values():
    hy = {1: (1.0, 2.0), 2: (0.0,), 3: (0.0,), 4: (5.0, 6.0), 5: (0.0, 0.0)}
    ru = {2: (1.0, 2.0), 3: (0.0,), 4: (0.0,), 5: (5.0, 6.0), 6: (0.0, 0.0), 7: (9.0,)}
    assert align_positions(hy, ru) == {1: 2, 2: 3, 3: 4, 4: 5, 5: 6}


def _run(builder, title, unit, rows, labels, col_labels):
    t = {"table_id": 1, "title": title, "caption": None, "unit": unit, "period_end": date(2026, 9, 30),
         "period_start": date(2026, 1, 1), "section": "411", "pub_id": 1, "sha256": "x", "sheet_name": "Sheet1",
         "table_no": 1}
    g = Group(uid=1, section="411", code="411.test")
    return list(builder._table(t, g, _obs(rows, labels, 5, col_labels), None, None))


def test_structure_tables_give_shares_and_the_unit_line_gives_the_measure():
    b = SVBuilder()
    b.section_names = {}
    cols = ["Արտահանում | 2025թ. հունվար-սեպտեմբեր", "Արտահանում | 2026թ. հունվար-սեպտեմբեր"]
    rows = [(100.0, 100.0), (40.6, 40.7), (59.4, 59.3)]
    labels = ["Ը Ն Դ Ա Մ Ե Ն Ը", "ԱՊՀ ԵՐԿՐՆԵՐ", "ԱՅԼ ԵՐԿՐՆԵՐ"]
    obs = _run(b, "ՀՀ արտաքին և փոխադարձ առևտրի կառուցվածքը", "%", rows, labels, cols)
    assert obs and {o.indicator for o in obs} == {"share"}
    # without the unit line, the total row equal to 100 tells the shares apart
    obs = _run(b, "ՀՀ պետական բյուջեի հիմնական ցուցանիշների կառուցվածքը", None, rows, labels, cols)
    assert {o.indicator for o in obs} == {"share"}
    # a unit line with the measure
    obs = _run(b, "Արդյունաբերական արտադրանքի ծավալը", "նախորդ ամսվա նկատմամբ, %", [(101.2, 99.8)],
               ["Ամբողջ արդյունաբերություն"], ["2026թ. | օգոստոս", "2026թ. | սեպտեմբեր"])
    assert {o.indicator for o in obs} == {"pct_prev"}
    # the unit line wins over the column header: "Total" is not "% of total" here
    obs = _run(b, "Գյուղատնտեսական արտադրանք արտադրողների իրացման գների ինդեքսները ՀՀ մարզերում",
               "նախորդ ամսվա նկատմամբ, %", [(103.2, 110.7)], ["ՀՀ, ընդամենը"],
               ["Ընդամենը", "այդ թվում` | բուսաբուծություն"])
    assert {o.indicator for o in obs} == {"pct_prev"}
    # growth rates in a structure table are not shares
    obs = _run(b, "Արտաքին և փոխադարձ առևտրի ապրանքային կառուցվածքը", "հազ. դոլար",
               [(5614889.1, 5163070.0, 92.0)], ["Ը Ն Դ Ա Մ Ե Ն Ը"], cols + ["Արտահանում | աճի տեմպը, %"])
    assert {(o.indicator, o.dims["unit"]) for o in obs} == {("value", "th_usd"), ("value", "pct")}
    # the unit in the title
    obs = _run(b, "ՀՀ արտաքին առևտուրն ըստ առանձին երկրների հազ. դոլար", None, [(5614889.1, 5163070.0)],
               ["Ընդամենը"], cols)
    assert {(o.indicator, o.dims["unit"]) for o in obs} == {("value", "th_usd")}


def test_figures_that_look_like_a_year_are_values():
    from armstat.series.bulletin import year_cells

    def years(rows, labels, col_labels, inherited=()):
        obs = _obs(rows, labels, 0, col_labels)
        for o in obs:
            o["value_text"] = str(int(o["value"])) if float(o["value"]).is_integer() else str(o["value"])
            o["row_label_inherited"] = o["row"] in inherited
        return year_cells(obs)

    # 1 990 tourists from Ireland
    assert not years([(1187, 1990), (1638, 2032), (15968, 22669)], ["Իռլանդիա", "Պորտուգալիա", "Իտալիա"],
                     ["2024թ.", "2025թ."])
    # a column of years
    assert years([(2004, 5.1), (1998, 7.0), (2011, 3.3)], ["Սևան", "Գավառ", "Մարտունի"], ["", "երկարությունը, կմ"]) \
        == {(0, 1), (1, 1), (2, 1)}
    # the heading repeated between the rows, with or without a label beside it
    rows = [(5, 6, 7), (2023, 2024, 2025), (8, 9, 10), (4, 3, 1)]
    labels = ["Շիրակ", "Շիրակ", "Լոռի", "Տավուշ"]
    columns = ["2023", "2024", "2025"]
    assert years(rows, labels, columns, inherited={1}) == years(rows, labels, columns) == {(1, 1), (1, 2), (1, 3)}
    # the same years over several groups of columns, one cell of the heading broken
    groups = [(34.1, 32.4, 47.8, 44.9, 70.4, 72.3), (2004, 2005, 2004, 2005, 20.052004, 2005), (25, 29, 34, 49, 63, 48)]
    assert years(groups, ["Երևան", "Մարզեր", "Լոռի"], ["ցորեն", "", "գարի", "", "խաղող", ""]) \
        == {(1, 1), (1, 2), (1, 3), (1, 4), (1, 6)}
    assert len(years([(1999, 2001, 1999, 2001), (8, 9, 7, 6)], ["Չափի միավոր", "Լոռի"], ["ա", "բ", "գ", "դ"])) == 4
    # two figures of one row that are not years one after the other
    assert not years([(2001, 1996), (8, 9), (4, 3)], ["Տավուշ", "Շիրակ", "Լոռի"], ["2024թ.", "2025թ."])


def _cells(*rows):
    """Observations from rows (label, {column: text}); a label None: the row has no label of its own."""
    out = []
    for r, (label, cells) in enumerate(rows):
        for c, text in cells.items():
            value = float("".join(text.split())) if any(ch.isdigit() for ch in text) else None
            out.append({"row": r, "col": c, "value": value, "value_text": text, "row_label": label or "",
                        "row_label_inherited": label is None, "col_label": f"այուն {c}"})
    return out


def test_years_with_footnotes_and_years_run_together_are_headings():
    from armstat.series.bulletin import year_cells

    # "2005" with footnote 2, two years in one cell
    figures = ("Լոռի", {1: "104.1", 2: "98.7"})
    assert year_cells(_cells((None, {1: "2006", 2: "20052"}), figures)) == {(0, 1), (0, 2)}
    assert year_cells(_cells((None, {1: "1998", 2: "1999 2000"}), figures)) == {(0, 1), (0, 2)}
    # the row of units is a heading, whatever the order of the years
    assert year_cells(_cells(("Չա- փի միա- վորը", {10: "2012", 11: "2010"}), ("կգ", {10: "3.1", 11: "4.2"}))) \
        == {(0, 10), (0, 11)}
    # a figure of five digits is not a year with a footnote when no year stands beside it
    assert not year_cells(_cells(("Շիրակ", {1: "20052", 2: "19987"}), figures))


def test_years_after_the_figures_of_a_row_name_the_lines_of_a_chart():
    from armstat.series.bulletin import year_cells

    row = {1: "0.3", 2: "0.4", 3: "0.5", 6: "2024", 7: "2025"}
    assert year_cells(_cells(("Շիրակ", row), ("Լոռի", {1: "0.1", 2: "0.2", 3: "0.7"}))) == {(0, 6), (0, 7)}
    # figures of the table itself: no empty column before them
    row = {1: "0.3", 2: "0.4", 3: "0.5", 4: "2024", 5: "2025"}
    assert not year_cells(_cells(("Շիրակ", row), ("Լոռի", {1: "0.1", 2: "0.2", 3: "0.7", 4: "812", 5: "911"})))


def test_a_second_column_of_years_beside_the_first():
    from armstat.series.bulletin import year_cells

    films = [(f"Ֆիլմ {i}", {2: "2019", 3: "2020", 4: str(4000 + i)}) for i in range(3)]
    costs = [(f"Ֆիլմ {i}", {2: "2019", 3: "2000", 4: "2000"}) for i in range(3, 6)]  # 2 000 thousand drams
    other = [("Շիրակ", {3: "84200", 4: "34200"})]
    assert year_cells(_cells(*films, *costs, *other)) == {(r, 2) for r in range(6)} | {(r, 3) for r in range(3)}


def test_prices_near_two_thousand_are_not_a_column_of_years():
    from armstat.series.bulletin import year_cells

    beef = ["2023", "2084", "2031", "2200", "2000", "2000", "2100", "2039", "2000", "1800", "2000", "2000"]
    assert not year_cells(_cells(*((f"Քաղաք {i}", {1: v, 2: "1457"}) for i, v in enumerate(beef))))
    # years of the last century do not make a column of years one of figures
    censuses = ["1979", "1989", "2001", "2011", "1989", "1999", "2009", "1989", "1999", "2009", "2004", "2014"]
    found = year_cells(_cells(*((None, {0: v, 1: "3213"}) for v in censuses)))
    assert found == {(r, 0) for r, v in enumerate(censuses) if int(v) >= 1990}


def test_a_table_published_by_mistake_gives_its_place_to_the_right_one():
    from armstat.series.registry import table_corrections

    correction = table_corrections("sv")[0]
    wrong = {"table_id": 1, "sha256": correction["file"], "table_no": correction["table"], "title": "2022թ."}
    other = {"table_id": 2, "sha256": "x", "table_no": 1, "title": "2024թ."}

    class Ctx:
        found = [{"table_id": 3, "sha256": correction["use_file"], "table_no": correction["use_table"], "title": "Վայր"}]

        def tables(self, where):
            assert correction["use_file"] in where
            return [dict(t) for t in self.found]

    b = SVBuilder()
    out = b._correct_tables(Ctx(), [wrong, other])
    assert [t["table_id"] for t in out] == [3, 2]
    assert out[0]["title"] == "Վայր 2023թ. հունվար-դեկտեմբեր"
    # the file was published anew: nothing is replaced
    assert b._correct_tables(Ctx(), [other]) == [other]
    assert b.stats == {"corrections_applied": 1, "corrections_not_applied": 1}


def test_parts_of_a_series_with_and_without_unit_are_joined():
    from armstat.series.build import Obs

    b = SVBuilder()

    def ob(item, unit, month, value):
        return Obs("value", {"section": "411", "table": "t", "item": item, "variable": "-", "unit": unit}, "month",
                   date(2016, month, 1), date(2016, month, 28), value, month)

    obs = [ob("a", "-", 1, 100.0), ob("a", "-", 2, 110.0), ob("a", "mln_usd", 3, 120.0),  # close magnitudes
           ob("b", "-", 1, 120000.0), ob("b", "mln_usd", 3, 120.0),  # thousands, not millions
           ob("c", "-", 3, 50.0), ob("c", "th_t", 3, 50.0),  # the same value in a common period
           ob("d", "-", 3, 10.0), ob("d", "th_t", 3, 50.0)]  # a different value: another series
    b._merge_unknown_units(obs)
    units = {(o.dims["item"], o.period_start.month): o.dims["unit"] for o in obs}
    assert units[("a", 1)] == units[("a", 2)] == "mln_usd"
    assert units[("b", 1)] == "-"
    assert ("c", 3) in units and {o.dims["unit"] for o in obs if o.dims["item"] == "c"} == {"th_t"}
    assert {o.dims["unit"] for o in obs if o.dims["item"] == "d"} == {"-", "th_t"}


def test_bilingual_labels_are_split_into_armenian_and_english():
    from armstat.series.bulletin import split_bilingual

    assert split_bilingual("Աղքատության մակարդակը, % Poverty incidence, %") == (
        "Աղքատության մակարդակը, %", "Poverty incidence, %")
    assert split_bilingual("Կոտայք Kotayk") == ("Կոտայք", "Kotayk")
    # header levels one by one; a level of numbers belongs to both languages
    assert split_bilingual("Բերքատվությունը (ց/հա)** Yield (centner/hectare)** | 2016") == (
        "Բերքատվությունը (ց/հա)** | 2016", "Yield (centner/hectare)** | 2016")
    assert split_bilingual("նախորդ տարին=100.0 | previous year=100.0 | 2021") == (
        "նախորդ տարին=100.0 | 2021", "previous year=100.0 | 2021")
    # footnote numbers stay with their word, Roman numerals are not English words
    assert split_bilingual("Արտահա-նում 1 Export 1") == ("Արտահա-նում 1", "Export 1")
    assert split_bilingual("2026 I եռ./qrtr 1") == ("2026 I եռ.", "qrtr 1")
    assert split_bilingual("Սպառումը | կկալ/օրkcal/day") == ("Սպառումը | կկալ/օր", "kcal/day")
    # an English label keeps its text as the Armenian part (it still needs a key)
    assert split_bilingual("Structure of expenditures %-ով in %")[0] == "Structure of expenditures %-ով in %"
    assert split_bilingual("Արարատ") == ("Արարատ", None)


def _table(**kw):
    return {"table_id": 1, "pub_id": 1, "text_script": "hy", **kw}


def test_every_issue_gives_its_values_in_one_script():
    from armstat.series.bulletin import FspBuilder

    b = FspBuilder()
    tables = [_table(table_id=1, pub_id=1, text_script="hy"), _table(table_id=2, pub_id=1, text_script="mixed"),
              _table(table_id=3, pub_id=2, text_script="mixed")]
    assert [t["table_id"] for t in b._one_script_per_issue(tables)] == [1, 3]
    assert b.stats["tables_other_script_skipped"] == 1
    assert {i.frequency for i in b.indicators} == {"quarterly"}  # from series.toml


def test_bilingual_tables_give_english_names():
    from armstat.series.bulletin import CropHarvestBuilder

    b = CropHarvestBuilder()
    b.section_names = {}
    t = {"table_id": 1, "title": "Համախառն բերքը, տոննա Gross harvest, tonnes", "caption": None, "unit": None,
         "header_text": None, "row_labels": None, "period_end": date(2025, 12, 31), "period_start": date(2025, 1, 1),
         "period_type": "year", "section": "-", "pub_id": 1, "sha256": "x", "sheet_name": "Sheet1", "table_no": 1}
    b._split_table_labels(t)
    obs = _obs([(1200.0,), (800.0,)], ["Արագածոտն Aragatsotn", "Արարատ"], 5, ["Ցորեն Wheat | 2025"])
    obs[1]["row_label_alt"] = "Ararat"
    for o in obs:
        o.setdefault("row_label_alt", None)
        b._split_cell_labels(o)
    out = list(b._table(t, Group(uid=1, section="-", code="-.test"), obs, None, None))
    assert {o.dims["unit"] for o in out} == {"t"}
    items = {v.name_hy: v.name_en for v in b.dim_values["item"].values()}
    assert items == {"Արագածոտն": "Aragatsotn", "Արարատ": "Ararat"}
    assert [v.name_en for v in b.dim_values["variable"].values()] == ["wheat"]  # names of variables are lower case
    assert b.dim_values["table"]["-.test"].name_en == "Gross harvest, tonnes"


def test_snapshot_issues_give_values_as_of_their_date():
    from armstat.series.bulletin import PopulationBuilder

    b = PopulationBuilder()
    b.section_names = {}
    t = {"table_id": 1, "title": "ՀՀ մշտական բնակչության թվաքանակը 2026թ. հունվարի 1-ի դրությամբ (մարդ)",
         "caption": None, "unit": None, "period_end": date(2026, 1, 1), "period_start": date(2026, 1, 1),
         "period_type": "date", "section": "-", "pub_id": 1, "sha256": "x", "sheet_name": None, "table_no": 1}
    # a word hyphenated over two header rows is one variable ("Ընդա- | մենը" = "Ընդամենը" = total)
    obs = list(b._table(t, Group(uid=1, section="-", code="-.test"),
                        _obs([(2990500.0, 1909300.0)], ["Հայաստանի Հանրապետություն"], 5,
                             ["Ընդա- | մենը", "Քաղաք"]), None, None))
    assert {(o.period_type, o.period_start, o.period_end) for o in obs} == {("date", date(2026, 1, 1),
                                                                            date(2026, 1, 1))}
    assert {o.indicator for o in obs} == {"value"}
    assert {b.dim_values["variable"].get(o.dims["variable"], None) is None for o in obs} == {True, False}
    assert any(o.dims["variable"] == "-" for o in obs)  # "total" has no variable of its own


def test_tables_without_a_title_are_named_after_the_sheet_or_the_publication():
    from armstat.series.bulletin import IndNace2Builder

    pub = {"pub_title_hy": "Արդյունաբերական կազմակերպությունների հիմնական ցուցանիշները, 2026թ. հունվար-օգոստոս",
           "pub_title_en": "Main Indicators of Industrial Organizations, January-August 2026 (in Armenian)"}
    assert IndNace2Builder._fallback_table_names({"sheet_name": "Sheet1", **pub}) == (
        "Արդյունաբերական կազմակերպությունների հիմնական ցուցանիշները", "Main Indicators of Industrial Organizations")
    assert IndNace2Builder._fallback_table_names({"sheet_name": "Աղյուսակ 3", "text_script": "hy", **pub}) == (
        "Աղյուսակ 3", None)


def test_labels_left_in_legacy_armenian_fonts_are_decoded():
    from armstat.series.bulletin import repair_armscii

    assert repair_armscii("10. ÎáõÉïÇí³ïáñÝ»ñ") == "10. Կուլտիվատորներ"
    assert repair_armscii("Ð³Û³ëï³ÝÇ Ð³Ýñ³å»ïáõÃÛáõÝ | 2007") == "Հայաստանի Հանրապետություն | 2007"
    assert repair_armscii("Ընդամենը | ÁÝ¹³Ù»ÝÁ") == "Ընդամենը | ընդամենը"  # level by level
    for text in ("100 m²", "Café crème", "Արագածոտն", "Total in RA"):
        assert repair_armscii(text) == text


def test_tables_of_a_pdf_by_marz_take_the_last_territory_heading():
    from armstat.series.bulletin import IndNace2MarzBuilder

    b = IndNace2MarzBuilder()
    cols = "Ա 1 3 4 2"  # the row of column numbers above the tables of the continuation pages
    tables = [
        _table(table_id=1, sha256="a", table_no=1, source="pdf", title="ԱՐԴՅՈՒՆԱԲԵՐԱԿԱՆ ԿԱԶՄԱԿԵՐՊՈՒԹՅՈՒՆՆԵՐԻ ..."),
        _table(table_id=2, sha256="a", table_no=2, source="pdf",
               title="1 — 1ա - Աճի տեմպը հաշվարկվում է ... ծավալին Հայաստանի Հանրապետություն"),
        _table(table_id=3, sha256="a", table_no=3, source="pdf", title=cols),
        _table(table_id=4, sha256="a", table_no=4, source="pdf", title="Կոտայք"),
        _table(table_id=5, sha256="a", table_no=5, source="pdf", title=None, caption=cols),
        _table(table_id=10, sha256="a", table_no=6, source="pdf", title="Եր—ան"),  # "և" read as a dash
        _table(table_id=6, sha256="b", table_no=1, source="pdf", title=cols),  # another file: no heading yet
        _table(table_id=8, sha256="b", table_no=2, source="pdf", title="2009թ. / 2008թ.",
               caption="ՀՀ ՎԱՅՈՑ ՁՈՐԻ ՄԱՐԶ"),
        _table(table_id=9, sha256="b", table_no=3, source="pdf", title=None, caption=None),
        _table(table_id=7, sha256="c", table_no=1, source="sheet", sheet_name="Կոտայք", title="Ararat"),
    ]
    b._carry_territories(tables)
    assert [t["title"] for t in tables] == [
        "ԱՐԴՅՈՒՆԱԲԵՐԱԿԱՆ ԿԱԶՄԱԿԵՐՊՈՒԹՅՈՒՆՆԵՐԻ ...",
        "Հայաստանի Հանրապետություն",
        "Հայաստանի Հանրապետություն",
        "Կոտայք",
        "Կոտայք",
        "Երևան",
        cols,
        "Վայոց ձոր",
        "Վայոց ձոր",
        "Ararat",  # workbooks are left alone
    ]


def test_months_under_a_year_heading_take_its_year():
    """Months and quarters in rows under year headings ("2001 թվական", "2000 թվական"), the
    quarter spelled "եոամսյակ" as in some issues: each block gets the year of its heading."""
    b = SVBuilder()
    b.section_names = {}
    t = {"table_id": 1, "title": "Դրամական եկամուտների օգտագործման կառուցվածքը", "caption": None, "unit": None,
         "period_end": date(2001, 9, 30), "period_start": date(2001, 1, 1), "section": "142", "pub_id": 1,
         "sha256": "x", "sheet_name": None, "table_no": 1}
    rows = [("2001 թվական", "հունվար", 8.6), ("2001 թվական", "II եոամսյակ", 7.4),
            ("2000 թվական", "հունվար", 8.1), ("2000 թվական", "II եոամսյակ", 7.7),
            ("%, 2001թ. / 2000թ.", "հունվար", 106.2)]  # a measure group, not a year heading
    obs = [{"row": 5 + i, "col": 1, "row_label": label, "row_label_inherited": False, "row_group": group,
            "col_label": "այլ ծախսեր", "value": v, "value_text": str(v)} for i, (group, label, v) in enumerate(rows)]
    out = {o.value: (o.period_start, o.period_end) for o in b._table(t, Group(uid=1, section="142", code="142.t"),
                                                                      obs, None, None)}
    assert out[8.6] == (date(2001, 1, 1), date(2001, 1, 31))
    assert out[7.4] == (date(2001, 4, 1), date(2001, 6, 30))
    assert out[8.1] == (date(2000, 1, 1), date(2000, 1, 31))
    assert out[7.7] == (date(2000, 4, 1), date(2000, 6, 30))
    assert out[106.2][0].year == 2001


def test_continued_tables_take_the_column_labels_of_their_first_page():
    """A PDF table over several pages repeats only the column numbers ("Ա | 1 | 2 | 3 | 4") on
    the following pages; they take the labels of the first page by number, and the numbers
    leave the labels, since the same column has another number in other issues."""
    from armstat.series.bulletin import IndNace5Builder, _follows

    b = IndNace5Builder()
    b.section_names = {}
    first = ["Փաստացի հունվար-հունիս | 2022թ. | 2", "Փաստացի հունվար-հունիս | 2021թ. | 3", "Աճի տեմպը, %-ով | 4"]
    meta = {"pub_id": 1, "period_start": date(2022, 1, 1), "period_end": date(2022, 6, 30), "section": "-",
            "sheet_name": None, "caption": None, "unit": None, "source": "pdf", "text_script": "hy", "sha256": "a"}
    pages = [  # (title, first column, values, column labels)
        ("2022թ. / 2021թ.", 2, (100.0, 90.0, 111.1), first),
        (None, 2, (50.0, 40.0, 125.0), ["2", "3", "4"]),
        (None, 2, (0.0, 0.0, 0.0), ["2 | 2050 | 2000", "3 | X****)", "4 | #Type! | -"]),  # a data row taken as header
        (None, 1, (7.0, 20.0, 10.0, 200.0), ["1", "2", "3", "4"]),  # the code column numbered too
        (None, 0, (1.0, 2.0, 3.0, 4.0), ["Ա", "2", "3 | 1910", "4 | - | 4.7 անգամ"]),  # stub letter, growth in words
        ("Արտադրանքը", 1, (7.0, 8.0), ["Քանակը", "Արժեքը"]),  # a table of its own, without numbers
        (None, 1, (5.0, 6.0), ["2", "3"]),  # its next page: by position
        (None, 1, (1.0, 2.0, 3.0), ["2", "3", "4"]),  # other columns: nothing to follow
    ]
    tables, rows = [], []
    for i, (title, c0, values, labels) in enumerate(pages, start=1):
        tables.append({**meta, "table_id": i, "table_no": i + 1, "title": title})
        for c, (v, label) in enumerate(zip(values, labels, strict=True)):
            rows.append({"table_id": i, "row": 4, "col": c0 + c, "row_label": "Մշակող արդյունաբերություն",
                         "row_label_inherited": False, "row_group": None, "col_label": label, "value": v,
                         "value_text": str(v)})
    b._column_headers(tables, rows)

    def labels(tid):
        return [o["col_label"] for o in rows if o["table_id"] == tid]

    carried = ["Փաստացի հունվար-հունիս | 2022թ.", "Փաստացի հունվար-հունիս | 2021թ.", "Աճի տեմպը, %-ով"]
    assert labels(1) == labels(2) == labels(3) == carried
    assert labels(4) == ["1", *carried]
    assert labels(5) == ["Ա", *carried]
    assert labels(7) == ["Քանակը", "Արժեքը"]
    assert labels(8) == ["2", "3", "4"]
    # the code and count columns numbered on the following pages only
    assert _follows({3: "a", 4: "b", 5: "c"}, [1, 2, 3, 4, 5])
    assert not _follows({3: "a", 4: "b", 5: "c"}, [4, 5, 6, 7])

    page1 = periods_of(b, tables[0], [o for o in rows if o["table_id"] == 1])
    page4 = periods_of(b, tables[3], [o for o in rows if o["table_id"] == 4])
    # the months over the years take the year below them, not the one of the column on the left
    assert page1[100.0][2:] == (date(2022, 1, 1), date(2022, 6, 30))
    assert page1[90.0][2:] == (date(2021, 1, 1), date(2021, 6, 30))
    assert (page4[20.0], page4[10.0], page4[200.0]) == (page1[100.0], page1[90.0], page1[111.1])
    # another issue, where "Փաստացի" is column 3: the same variable
    rows2 = _obs([(1.0, 2.0)], ["Մշակող արդյունաբերություն"], 4,
                 ["Փաստացի հունվար-հունիս | 2010թ. | 3", "Փաստացի հունվար-հունիս | 2009թ. | 4"])
    t2 = {**meta, "table_id": 9, "sha256": "b", "table_no": 2, "title": None,
          "period_start": date(2010, 1, 1), "period_end": date(2010, 6, 30)}
    for o in rows2:
        o["table_id"] = 9
    b._column_headers([t2], rows2)
    assert periods_of(b, t2, rows2)[1.0][1] == page1[100.0][1]


def periods_of(b, t, rows):
    """{value: (indicator, variable, start, end)} of one table."""
    return {o.value: (o.indicator, o.dims["variable"], o.period_start, o.period_end)
            for o in b._table(t, Group(uid=1, section="-", code="-.t"), rows, None, None)}


def test_months_over_a_year_take_it_unless_it_is_compared_with():
    """"հունվար-հունիս" over "2021թ." is January-June 2021 even after a column of 2022; over
    "2021թ. նկատմամբ, %" it is the period of the issue, compared with 2021."""
    b = SVBuilder()
    b.section_names = {}
    t = {"table_id": 1, "title": "Արտադրանքը", "caption": None, "unit": None, "period_start": date(2022, 1, 1),
         "period_end": date(2022, 6, 30), "section": "121", "pub_id": 1, "sha256": "x", "sheet_name": None,
         "table_no": 1}
    out = periods_of(b, t, _obs([(5.0, 4.0)], ["Արտադրանք"], 3, ["Ծավալը | հունվար-հունիս | 2022թ.",
                                                                  "Ծավալը | հունվար-հունիս | 2021թ."]))
    assert out[5.0][2:] == (date(2022, 1, 1), date(2022, 6, 30))
    assert out[4.0][2:] == (date(2021, 1, 1), date(2021, 6, 30))
    out = periods_of(b, t, _obs([(125.0,)], ["Արտադրանք"], 3, ["հունվար-հունիս | 2021թ. նկատմամբ, %"]))
    assert out[125.0][2:] == (date(2022, 1, 1), date(2022, 6, 30))


def test_a_heading_with_a_year_for_each_of_its_columns_dates_them_in_order():
    """Industry bulletins of 2005-2010: one ruled cell "Փաստացի հունվար-ապրիլ 2006թ. 2005թ." over
    the two columns, the years not split between them."""
    b = SVBuilder()
    b.section_names = {}
    t = {"table_id": 1, "title": None, "caption": None, "unit": None, "period_start": date(2006, 1, 1),
         "period_end": date(2006, 4, 30), "section": "121", "pub_id": 1, "sha256": "x", "sheet_name": None,
         "table_no": 1}
    heading = "Փաստացի հունվար ապրիլ 2006թ. 2005թ."
    out = periods_of(b, t, _obs([(5.0, 4.0, 125.0)], ["Արտադրանք"], 3, [heading, heading, "Աճի տեմպը, %-ով"]))
    assert out[5.0][2:] == (date(2006, 1, 1), date(2006, 4, 30))
    assert out[4.0][2:] == (date(2005, 1, 1), date(2005, 4, 30))
    assert out[5.0][1] == out[4.0][1]  # one variable, not "#1" and "#2"



def test_years_listed_in_a_top_header_cell():
    """Editions of 2002-2009: the months take the first year of "… հունիս 2006թ. 2005թ.", and
    the column of 2006 may repeat its year below the cell."""
    b = SVBuilder()
    b.section_names = {}
    t = {"table_id": 1, "title": None, "caption": None, "unit": None, "period_start": date(2006, 1, 1),
         "period_end": date(2006, 6, 30), "section": "121", "pub_id": 1, "sha256": "x", "sheet_name": None,
         "table_no": 1}
    top = "Փաստացի հունվար հունիս 2006թ. 2005թ."
    out = periods_of(b, t, _obs([(5.0, 4.0, 125.0)], ["Արտադրանք"], 3, [f"{top} | 2006թ.", top, "Աճի տեմպը, %-ով"]))
    assert out[5.0][2:] == (date(2006, 1, 1), date(2006, 6, 30))
    assert out[4.0][2:] == (date(2005, 1, 1), date(2005, 6, 30))
    years = SVBuilder._years_listed_in_top_cell
    assert years({2: f"{top} | 2006թ. |", 3: f"{top} | 3"}) == {2: 2006, 3: 2005}  # a lost column number
    # not a list: a comparison of two years over the columns of one measure
    assert years({11: "2015թ. IV եռամսյակ | 2014թ. համապատասխան ժամանակաշրջանի նկատմամբ, % | շենքերի քանակը",
                  12: "2015թ. IV եռամսյակ | 2014թ. համապատասխան ժամանակաշրջանի նկատմամբ, % | շենքերի քանակը"}) == {}
    assert years({5: "%, 2023թ. / 2022թ. | ընդամենը", 6: "%, 2023թ. / 2022թ. | պետական"}) == {}
    assert years({2: "2003թ. 2002թ. | 2004թ.", 3: "2003թ. 2002թ."}) == {}  # a column below naming another year

def test_a_year_alone_in_an_issue_ending_before_december_is_its_months():
    """"2011թ." and "2010թ." over the columns of the January-June 2011 issue, the line of months
    lost to the title: January-June of each year, not the whole years."""
    b = SVBuilder()
    b.section_names = {}
    t = {"table_id": 1, "title": "հունվար", "caption": None, "unit": None, "period_type": "ytd",
         "period_start": date(2011, 1, 1), "period_end": date(2011, 6, 30), "section": "121", "pub_id": 1,
         "sha256": "x", "sheet_name": None, "table_no": 1}
    out = periods_of(b, t, _obs([(5.0, 4.0, 125.0)], ["Արտադրանք"], 3, ["2011թ.", "2010թ.", "Աճի տեմպը, %-ով"]))
    assert out[5.0][2:] == (date(2011, 1, 1), date(2011, 6, 30))
    assert out[4.0][2:] == (date(2010, 1, 1), date(2010, 6, 30))
    # in a yearly issue the years stay whole years
    t2 = {**t, "period_type": "year", "period_start": date(2011, 1, 1), "period_end": date(2011, 12, 31)}
    out = periods_of(b, t2, _obs([(5.0, 4.0)], ["Արտադրանք"], 3, ["2011թ.", "2010թ."]))
    assert out[4.0][2:] == (date(2010, 1, 1), date(2010, 12, 31))
    # two years compared in a monthly issue: the month of each year
    t3 = {**t, "period_type": "month", "period_start": date(2023, 9, 1), "period_end": date(2023, 9, 30)}
    out = periods_of(b, t3, _obs([(250000.0, 112.5)], ["Ընդամենը"], 3, ["Ընդամենը, դրամ", "%, 2023թ. / 2022թ. | ընդամենը"]))
    assert out[112.5][0] == "pct_yoy" and out[112.5][2:] == (date(2023, 9, 1), date(2023, 9, 30))
    out = periods_of(b, t3, _obs([(250000.0, -1250.0)], ["Ընդամենը"], 3,
                                 ["Ընդամենը, դրամ", "2023թ. բացարձակ փոփոխությունը 2022թ. նկատմամբ"]))
    assert out[-1250.0][0] == "abs_yoy" and out[-1250.0][2:] == (date(2023, 9, 1), date(2023, 9, 30))


def test_absolute_changes_are_differences_not_percentages():
    """"Բացարձակ փոփոխությունը" (absolute change) is a difference in the unit of the level, stored as
    abs_yoy (against the same period of the previous year) or abs_ref (against the period in
    `reference`), never as pct_*; "բացարձակ ցուցանիշի փոփոխությունը, %" (the change of the absolute
    number, in %) stays a percentage and "բացարձակ թվաքանակ" (absolute number) a level."""
    b = SVBuilder()
    b.section_names = {}

    def out(t, rows, labels, cols):
        return {o.value: (o.indicator, o.period_start, o.period_end, o.dims.get("reference"), o.dims["unit"])
                for o in b._table(t, Group(uid=1, section="420", code="420.t"), _obs(rows, labels, 3, cols),
                                  None, None)}

    t = {"table_id": 1, "title": "2019 թվականի հունվար-սեպտեմբերի ՀՀ վճարային հաշվեկշիռը", "caption": None,
         "unit": "մլն. դոլար", "period_type": "ytd", "period_start": date(2019, 1, 1),
         "period_end": date(2019, 11, 30), "section": "420", "pub_id": 1, "sha256": "x", "sheet_name": None,
         "table_no": 1}
    # the balance of payments: the difference of the level columns of the same months a year apart
    bop = ["2018թ. հունվար-սեպտեմբեր", "2019թ. III եռամսյակ", "2019թ. հունվար-սեպտեմբեր", "Բացարձակ փոփոխությունը"]
    got = out(t, [(4785.43, 2102.28, 5116.86, 331.43), (5550.35, 2345.39, 5844.39, 294.04)], ["Կրեդիտ", "Դեբետ"], bop)
    assert got[331.43] == ("abs_yoy", date(2019, 1, 1), date(2019, 9, 30), None, "mln_usd")
    assert got[5116.86][0] == "value"
    # values that are not the differences of the pair: the periods stay unknown
    got = out(t, [(4785.43, 2102.28, 5116.86, 12.5)], ["Կրեդիտ"], bop)
    assert got[12.5][0] == "abs_ref" and got[12.5][3] == "-"
    # both periods named, both in the genitive: the first is the target, the second the reference
    got = out(t, [(-17.65,)], ["Ուղղակի ներդրումներ"],
              ["2008թ. I կիսամյակի բացարձակ փոփոխությունը 2007թ. I կիսամյակի նկատմամբ"])
    assert got[-17.65] == ("abs_yoy", date(2008, 1, 1), date(2008, 6, 30), None, "mln_usd")
    # the target alone in the genitive: the reference is still the period "նկատմամբ" follows
    got = out(t, [(0.3,)], ["Բանկեր"], ["2004թ. սեպտեմբերի վերջի բացարձակ փոփոխությունը 2004թ. հունիսի վերջի նկատմամբ"])
    assert got[0.3] == ("abs_ref", date(2004, 9, 1), date(2004, 9, 30), "2004-06", "mln_usd")
    got = out(t, [(5.01,)], ["Բանկեր"], ["2004թ. մարտի վերջի բացարձակ փոփոխու թյունը 2003թ. տարեվերջի նկատմամբ"])
    assert got[5.01][1:4] == (date(2004, 3, 1), date(2004, 3, 31), "2003-01..2003-12")
    # the relation named in words, the target from the title
    got = out(t, [(2.5,)], ["Կրեդիտ"], ["Բացարձակ փոփոխությունը նախորդ տարվա նկատմամբ"])
    assert got[2.5] == ("abs_yoy", date(2019, 1, 1), date(2019, 9, 30), None, "mln_usd")
    # neither periods nor a pair of level columns: the reference is not named
    got = out(t, [(1.25,)], ["Կրեդիտ"], ["Ընդամենը բացարձակ փոփոխությունը"])
    assert got[1.25][0] == "abs_ref" and got[1.25][3] == "-"
    # months in rows: each month against the same month of the year compared with
    t3 = {**t, "title": "Միջին տոկոսադրույքները", "unit": "%", "period_type": "month",
          "period_start": date(2004, 2, 1), "period_end": date(2004, 2, 29)}
    got = out(t3, [(10.5, 12.0, -1.5), (10.0, 12.5, -2.5)], ["2004թ. հունվար", "փետրվար"],
              ["2004թ.", "2003թ.", "2004թ. տվյալների բացարձակ փոփոխությունը 2003թ. տվյալների նկատմամբ"])
    assert got[-2.5] == ("abs_yoy", date(2004, 2, 1), date(2004, 2, 29), None, "pct")
    # demography: the change of the absolute number in % is a ratio; the absolute number a level
    t2 = {**t, "title": "ՀՀ բնակչության բնական շարժը", "unit": None, "period_type": "year",
          "period_start": date(2019, 1, 1), "period_end": date(2019, 12, 31)}
    got = out(t2, [(38254.0, 97.9)], ["Ծնունդներ"],
              ["Բացարձակ թվաքանակ, մարդ | 2019թ.", "Բացարձակ ցուցանիշի փոփոխությունը նախորդ տարվա նկատմամբ, %"])
    assert got[38254.0][0] == "value" and got[97.9][0] == "pct_yoy"
    # ... also when the heading lost its "%" and the values are the ratios of the pair
    got = out(t2, [(14273.0, 13122.0, 91.9), (169.0, 189.0, 111.8)], ["Ծնվածներ", "Մեռելածիններ"],
              ["Բացարձակ թվաքանակ, մարդ | 2018թ.", "Բացարձակ թվաքանակ, մարդ | 2019թ.",
               "2019թ. բացարձակ ցուցանիշի փոփոխությունը"])
    assert got[91.9] == ("pct_yoy", date(2019, 1, 1), date(2019, 12, 31), None, "-")
    assert not {v for v in got.values() if v[0].startswith("abs")}


def test_a_month_hyphenated_over_two_lines_is_still_a_month():
    """"փետր- վար" (a header line break) is February, not a year alone to be read as the months
    of the issue; with the months named, a year alone is not taken for them either."""
    b = SVBuilder()
    b.section_names = {}
    t = {"table_id": 1, "title": "Գները", "caption": None, "unit": None, "period_type": "ytd",
         "period_start": date(2008, 1, 1), "period_end": date(2008, 3, 31), "section": "13", "pub_id": 1,
         "sha256": "x", "sheet_name": None, "table_no": 1}
    out = periods_of(b, t, _obs([(212.0, 215.0, 999.0)], ["Կարտոֆիլ"], 3,
                                ["2008թ. | փետր- վար", "2008թ. | մարտ", "2008թ."]))
    assert out[212.0][2:] == (date(2008, 2, 1), date(2008, 2, 29))
    assert out[215.0][2:] == (date(2008, 3, 1), date(2008, 3, 31))
    assert 999.0 not in out  # the whole year 2008, after the issue
    # two months stay a range, with their case endings too
    out = periods_of(b, t, _obs([(103.2,)], ["շաքարավազ"], 3, ["2008թ. հունվար- մարտը 2007թ. հունվար- մարտի նկատմամբ"]))
    assert out[103.2][2:] == (date(2008, 1, 1), date(2008, 3, 31))
    assert join_split_words("2000թ. | հունվար- դեկտեմ- բեր") == "2000թ. | հունվար- դեկտեմբեր"


def test_the_first_day_after_the_issue_is_the_end_of_its_period():
    """"ապրիլի 1-ի դրությամբ" in the issue of January-March was read as April, after the issue, and
    the whole table was left out."""
    def dates(title, end):
        t = {"table_id": 1, "title": title, "caption": None, "unit": None, "period_start": date(2000, 1, 1),
             "period_end": end, "section": "16", "pub_id": 1, "sha256": "x", "sheet_name": None, "table_no": 1}
        b = SVBuilder()
        b.section_names = {}
        return {(o.period_start, o.period_end) for o in b._table(
            t, Group(uid=1, section="16", code="16.t"), _obs([(5.0, 7.0)], ["Աճուրդ"], 3, ["Ընդամենը", "Մրցույթ"]), None, None)}

    title = "Ձեռնարկությունների սեփականաշնորհման ընթացքը 2000թ. ապրիլի 1-ի դրությամբ"
    assert dates(title, date(2000, 3, 31)) == {(date(2000, 1, 1), date(2000, 3, 31))}
    assert dates(title, date(2000, 6, 30)) == {(date(2000, 4, 1), date(2000, 4, 30))}  # within the issue: as before
    assert dates(title, date(2000, 2, 29)) == set()  # after the issue
    # a bold heading made of copies of its lines
    copies = "արդյունքները 2000թ. ապրիլի 1 արդյունքները 2000թ. ապրիլի 1-ի դրությամբ ի դրությամբ"
    assert dates(copies, date(2000, 3, 31)) == {(date(2000, 1, 1), date(2000, 3, 31))}
    assert dates("Սեփականաշնորհում 2001թ. հունվարի 1-ի դրությամբ", date(2000, 12, 31)) == {
        (date(2000, 1, 1), date(2000, 12, 31))}


def test_a_title_with_several_dates_gives_the_one_of_the_table():
    """Not the date of a law named above the table, nor the period compared with; and a typo in the
    second month of a range does not leave the first one alone."""
    def dates(title, start, end):
        t = {"table_id": 1, "title": title, "caption": None, "unit": None, "period_start": start,
             "period_end": end, "section": "52", "pub_id": 1, "sha256": "x", "sheet_name": None, "table_no": 1}
        b = SVBuilder()
        b.section_names = {}
        return {(o.period_start, o.period_end) for o in b._table(
            t, Group(uid=1, section="52", code="52.t"), _obs([(5.0, 7.0)], ["Շիրակ"], 3, ["Ընդամենը", "Քաղաքային"]), None, None)}

    # issues 531 and 231: the law on the marzes of 4 December 1995
    law = "հիմք է հանդիսացել 1995թ. դեկտեմբերի 4-ին ընդունված ՀՀ օրենքը: ՀՀ վարչատարածքային բաժանումը ըստ մարզերի, "
    year = (date(2002, 1, 1), date(2002, 12, 31))
    assert dates(law + "2003թ. հունվարի 1-ի դրությամբ", *year) == {year}
    assert dates("Իրավիճակը 2003թ. հունվարի 1-ի դրությամբ " + law + "2003թ. հունվարի 1-ի դրությամբ", *year) == {year}
    # issue 76: 1999 in % of 1998
    cis = "1999թ. ՀՈՒՆՎԱՐ-ԴԵԿՏԵՄԲԵՐԻՆ ԱՊՀ ԵՐԿՐՆԵՐԻ ՑՈՒՑԱՆԻՇՆԵՐԸ (տոկոսներով 1998թ. հունվար-դեկտեմբերի նկատմամբ)"
    assert dates(cis, date(1999, 1, 1), date(1999, 12, 31)) == {(date(1999, 1, 1), date(1999, 12, 31))}
    # an issue with a wrong year in the catalog (1141 of construction): the values are not lost
    index = "2010թ. հունվար-մարտը 2009թ. հունվար- մարտի նկատմամբ, %"
    q1 = (date(2009, 1, 1), date(2009, 3, 31))
    assert dates(index, *q1) == {q1}
    assert dates(index, date(2010, 1, 1), date(2010, 3, 31)) == {(date(2010, 1, 1), date(2010, 3, 31))}
    # issue 262: lines of the headings of the columns in a wrong order
    mixed = "2005 ն / 2006թ. հունվարը թ. դեկտեմբերի 2005թ. հունվարի 2002թ. նկատմամբ կատմամբ նկատմամբ"
    assert dates(mixed, date(2006, 1, 1), date(2006, 1, 31)) == {(date(2006, 1, 1), date(2006, 1, 31))}
    # the month has a Latin "h": only the year is read, and it is the one of the issue
    latin = "2023թ. hունվար-մարտը 2022թ. հունվար-մարտի նկատմամբ, %"
    assert dates(latin, date(2023, 1, 1), date(2023, 3, 31)) == {(date(2023, 1, 1), date(2023, 3, 31))}
    # the only period named is kept even when it is compared with: as before
    assert dates("Աճը 1998թ. հունվար-մարտի նկատմամբ", date(1999, 1, 1), date(1999, 3, 31)) == {
        (date(1998, 1, 1), date(1998, 3, 31))}
    # issue 286: a letter of "հունիսին" is missing
    assert dates("ՑՈՒՑԱՆԻՇՆԵՐԸ 2005թ. հունվար-հունսին", date(2005, 1, 1), date(2005, 6, 30)) == {
        (date(2005, 1, 1), date(2005, 6, 30))}


PART_TIME = "Համատեղությամբ և կապալային կամ քաղաքացիաիրավական պայմանագրով աշխատողների"
WAGE = "միջին ամսական անվանական աշխատավարձն ըստ տնտեսական գործունեության տեսակների, 2014թ. մարտ"


def test_the_beginning_of_a_cut_word_heading_is_in_the_text():
    text = "\n".join(["1.4.2. Աշխատանքի վարձատրություն", "Ապրիլ\t286\t101.4", f"{PART_TIME} ", "միջին ամսական անվանական "
                      "աշխատավարձն", " ըստ տնտեսական գործունեության տեսակների, 2014թ. մարտ", "      դրամ", "Ընդամենը\t1",
                      "ա) պետական", "Ընդամենը\t2", "բ) մասնավոր", "Ընդամենը\t3", "մլն դրամ", "Ընդամենը\t4"])
    captions = [f"{WAGE} դրամ", "ա) պետական", None, "բ) մասնավոր", "մլն դրամ"]
    assert cut_beginnings(text, captions) == {0: PART_TIME}
    # after a row of a table there is nothing to add
    assert cut_beginnings(f"Ընդամենը\t1\n{WAGE}", [WAGE]) == {}


def test_subjects_of_the_wage_tables():
    assert subject_of("142", f"{PART_TIME} {WAGE}") == "part_time_wage"
    assert subject_of("142", "1.4.2. Աշխատանքի վարձատրություն և աշխատողների թվաքանակ Միջին ամսական անվանական "
                             "աշխատավարձն ըստ սեռի") == "wage"
    assert subject_of("142", "Աշխատողների թվաքանակն ըստ աշխատողների սեռի 2024թ. հունիս") == "employees"
    assert subject_of("142", "Միջին ամսական անվանական աշխատավարձերի կին / տղամարդ հարաբերակցությունը") == "wage_ratio"
    # the heading of the section alone, and a table of both
    assert subject_of("142", "1.4.2. Աշխատանքի վարձատրություն և  աշխատողների թվաքանակ") is None
    assert subject_of("142", "Կազմակերպությունների թիվը, աշխատողների թվաքանակը և միջին ամսական անվանական "
                             "աշխատավարձն ըստ կազմակերպության չափի") is None
    assert subject_of("142", "1. ԻՐԱԿԱՆ ՀԱՏՎԱԾ") is None
    assert subject_of("121", f"{PART_TIME} {WAGE}") is None


def test_tables_with_different_subjects_are_not_put_together():
    from dataclasses import replace

    def table(i, year, title):
        sig = make_signature(title, "Ընդամենը | Գյուղատնտեսություն | Կրթություն", "պետական | ոչ պետական", loose_key)
        return {"table_id": i, "pub_id": year, "published_date": date(year, 3, 1), "section": "142", "table_no": 1,
                "sig": replace(sig, subject=subject_of("142", title))}

    # an issue each: without the subjects all three are one table
    titles = [f"{PART_TIME} {WAGE}", "1. ԻՐԱԿԱՆ ՀԱՏՎԱԾ", WAGE.capitalize()]
    groups = cluster([table(i, 2012 + i, t) for i, t in enumerate(titles)])
    assert groups[0] is not groups[2]
    assert {groups[0].subject, groups[2].subject} == {"part_time_wage", "wage"}
    plain = [table(i, 2012 + i, t) for i, t in enumerate(titles)]
    for t in plain:
        t["sig"] = replace(t["sig"], subject=None)
    groups = cluster(plain)
    assert groups[0] is groups[2]
