from armstat.extract.grid import Grid, make_cell, normalise
from armstat.extract.numbers import parse_number
from armstat.extract.textfix import fix_text
from armstat.filetypes import sniff_bytes


def test_armscii_repair():
    text, fix = fix_text("(Áëï Ëáßáñ³óí³Í 10 ËÙμ»ñÇ)")
    assert fix == "armscii"
    assert text == "(ըստ խոշորացված 10 խմբերի)"
    text, fix = fix_text("Ð²Ú²êî²Ü")
    assert (text, fix) == ("ՀԱՅԱՍՏԱՆ", "armscii")


def test_cp1251_repair():
    assert fix_text("Ñîäåðæàíèå") == ("Содержание", "cp1251")


def test_unicode_untouched():
    for s in ["Հայաստան", "«Пример»", "Total 123", "Площадь, км²"]:
        assert fix_text(s) == (s, None)


def test_legacy_font_hint():
    text, fix = fix_text("³", font_name="ArialArmenianMT")
    assert (text, fix) == ("ա", "armscii")


def test_parse_number():
    assert parse_number("103\xa0597.4") == 103597.4
    assert parse_number("1 234,5") == 1234.5
    assert parse_number("12.3*") == 12.3
    assert parse_number("−5.0") == -5.0
    assert parse_number("-") is None
    assert parse_number("x") is None
    assert parse_number("2026թ.") is None
    assert parse_number(7) == 7.0


def test_revised_values_are_numbers():
    # the lozenge of a revised value, or what the Symbol font leaves of it
    assert parse_number("793 602◊") == 793602
    assert parse_number("-0.04 ◊") == -0.04
    assert parse_number("1,504,962◊") == 1504962
    assert parse_number("188 521.1\uf0b2") == 188521.1
    assert parse_number("138919\x97") == 138919
    # with a footnote before or after it
    assert parse_number("98.6*◊") == parse_number("98.6 ◊**") == parse_number("98.6◊1") == 98.6
    # a revised year is a heading, but a year has no thousand separator
    assert parse_number("2024◊") is None
    assert parse_number("2022 \uf0b2") is None
    assert parse_number("1 990◊") == 1990
    # two numbers in one cell
    assert parse_number("2010 2011 2012●") is None
    assert parse_number("99.5◊ 12") is None


def test_year_like_numbers():
    from armstat.extract.numbers import is_year_like

    assert is_year_like(2024.0) and is_year_like(2024.0, "2024")
    assert not is_year_like(1990.0, "1 990") and not is_year_like(2000.0, "2000.0")
    assert all(is_year_like(2002.0, t) for t in ("2002***", "2002 *", "2002¹", "200\n2", "20 02"))
    assert not is_year_like(2012.0, "+2012") and not is_year_like(2005.0, "2,005") and not is_year_like(2030.0, "2 030*")
    assert not is_year_like(2101.0) and not is_year_like(2024.5)


def test_the_last_year_of_a_heading_of_revised_years():
    # only 2026 has no mark, and the title names a year far from it
    g = _grid([["ВВП по КДЕС 2010"], [None, "2024◊", None, "2025◊", None, "2026", None],
               [None, "I", "II", "I", "II", "I◊", "II"], ["ВВП", 2509.1, 2535.2, 2708.1, 2790.2, 2975.6, 3086.4]])
    for c in g.cells:
        if c.row == 1:
            c.col_span = 2
    obs = {o["col"]: o["col_label"] for o in normalise(g).observations}
    assert obs == {1: "2024◊ | I", 2: "2024◊ | II", 3: "2025◊ | I", 4: "2025◊ | II", 5: "2026 | I◊", 6: "2026 | II"}


def test_a_year_of_the_heading_written_as_a_figure():
    g = _grid([[None, "2010", "2 011", "2012"], ["Ереван", 5.1, 7.2, 8.3], ["Лори", 1.1, 2.2, 3.3]])
    assert {o["col"]: o["col_label"] for o in normalise(g).observations} == {1: "2010", 2: "2 011", 3: "2012"}
    g = _grid([["Женщины", "1 990", "2 011"], ["Мужчины", 5.1, 7.2]])  # both are figures
    assert len(normalise(g).observations) == 4


def test_small_tables_of_one_page_keep_their_first_column_of_figures():
    # the total stands in another column in each block, so it fills few rows of the page
    rows = [["", "", "Всего", "Женщины"]] + [[f"на 1 января {y}г.", None, v, w] for y, v, w in
                                            ((2005, 3215.8, 1660.1), (2006, 3219.2, 1664.9), (2007, 3222.9, 1665.5))]
    rows += [["Ожидаемая продолжительность жизни"]] + [[f"{y}г.", v, None, w] for y, v, w in
                                                      ((2004, 73.4, 76.4), (2005, 73.5, 76.5), (2006, 73.3, 76.4))]
    rows += [["Младенческая смертность"]] + [[f"{y}г.", None, None, v] for y, v in
                                            zip(range(1998, 2006), (14.7, 15.4, 15.6, 15.4, 14.0, 12.0, 11.6, 12.3),
                                                strict=True)]
    obs = {(o["row"], o["col"]): (o["row_label"], o["value"]) for o in normalise(_grid(rows)).observations}
    assert obs[3, 2] == ("на 1 января 2007г.", 3222.9)
    assert obs[5, 1] == ("2004г.", 73.4)
    # small whole numbers beside the labels may be codes: they stay in the label
    rows = [["", "", "Всего"]] + [[f"Услуги {i}", i if i < 4 else None, 10.5 + i] for i in range(1, 13)]
    assert {o["col"] for o in normalise(_grid(rows)).observations} == {2}


def test_first_row_with_a_number_like_a_year_is_data():
    # the only number of the row, far from the year named by the heading
    places = _grid([["Место посещения", "Январь-март 2026г."], ["Тур по Еревану", 2100], ["Гарни-Гегард", 4387],
                    ["Севан", 2484]])
    n = normalise(places)
    assert [(o["row_label"], o["value"]) for o in n.observations][:2] == [("Тур по Еревану", 2100), ("Гарни-Гегард", 4387)]
    assert {o["col_label"] for o in n.observations} == {"Январь-март 2026г."}
    # with a thousand separator it is no year at all
    n = normalise(_grid([["Страна", "Туристы"], ["Ирландия", "1 990"], ["Италия", "22 669"]]))
    assert [o["value"] for o in n.observations] == [1990, 22669]
    # a year under a title of the same years stays a heading
    n = normalise(_grid([["Население, 2024-2025гг."], ["Марз", 2025], ["Ширак", 235537], ["Лори", 222805]]))
    assert [(o["row_label"], o["col_label"]) for o in n.observations] == [("Ширак", "2025"), ("Лори", "2025")]


def test_parse_number_comma_thousands():
    # several comma groups can only be English thousand separators
    assert parse_number("3,018,854") == 3018854
    assert parse_number("−1,504,962*") == -1504962
    assert parse_number("1,234,5") is None
    assert parse_number("102, 104,105") is None
    # one comma is a decimal comma unless the table uses comma thousands
    assert parse_number("387,501") == 387.501
    assert parse_number("387,501", comma_thousands=True) == 387501
    assert parse_number("12,5", comma_thousands=True) == 12.5
    assert parse_number("0,255", comma_thousands=True) == 0.255
    assert parse_number("2,871.1") == 2871.1


def test_comma_kind():
    from armstat.extract.numbers import comma_kind

    assert comma_kind("3,018,854") == "thousands"
    assert comma_kind("387,501") == comma_kind("-17,625¹") == "grouped"
    for text in ("12,5", "0,255", "1,2345", "1 203,161", "1203,161"):
        assert comma_kind(text) == "decimal", text
    for text in ("2,871.1", "1 234", "0,2 մմ-ից ոչ ավել", "6,686\n949", "150,0 17", "102, 104", None, 7):
        assert comma_kind(text) is None, text


def test_uses_comma_thousands():
    from armstat.extract.numbers import uses_comma_thousands

    # English thousands: grouped numbers and no decimal comma, also next to decimal points
    assert uses_comma_thousands(["Total", "387,501", "949", "12 345"])
    assert uses_comma_thousands(["4,672", "1 174.1", "521.1"])
    # a decimal comma anywhere in the table: "202,174" has three decimals
    assert not uses_comma_thousands(["202,174", "13,2", "7,6", "2 667"])
    assert not uses_comma_thousands(["1,48", "838,6", "0,852", "1 203,161"])
    # a leading zero is a decimal comma ("0,255" misprinted in a table of decimal points)
    assert not uses_comma_thousands(["0,255", "0.355", "992.2"])
    assert not uses_comma_thousands(["12,5", "0.5", "-"])
    # a number with several groups proves comma thousands next to percentages "21,6"
    assert uses_comma_thousands(["1,504,962", "18,303", "21,6", "14,8"])
    # one decimal comma per ten grouped numbers is a misprint
    assert uses_comma_thousands(["17,625"] * 10 + ["5,06"])
    assert not uses_comma_thousands(["17,625"] * 9 + ["5,06"])


def test_comma_thousands_in_cells_and_observations():
    from armstat.extract.run import _tables_rows

    english = _grid([
        ["De jure population", None, None],
        [None, "2011", "2022"],
        ["Republic of Armenia", "3,018,854", "2,932,731"],
        ["Shirak", "251,941", "235,537"],
        ["Vayots Dzor", "52,324", "47,369"],
    ])
    russian = _grid([
        [None, "2024", "2025"],
        ["Индекс", "101,234", "102,5"],
    ])
    out = {"tables": [], "cells": [], "observations": []}
    _tables_rows("sha", "run", [english, russian], out)
    cells = {(c["table_no"], c["text"]): c["number"] for c in out["cells"]}
    assert cells[(1, "251,941")] == 251941
    assert cells[(1, "3,018,854")] == 3018854
    assert cells[(2, "101,234")] == 101.234
    values = {(o["table_no"], o["row_label"], o["col_label"]): (o["value"], o["value_text"])
              for o in out["observations"]}
    assert values[(1, "Shirak", "2011")] == (251941, "251,941")
    assert values[(1, "Republic of Armenia", "2011")] == (3018854, "3,018,854")
    assert values[(2, "Индекс", "2024")] == (101.234, "101,234")


def test_sniff():
    assert sniff_bytes(b"%PDF-1.4") == "pdf"
    assert sniff_bytes(b"7z\xbc\xaf\x27\x1c\x00") == "7z"
    assert sniff_bytes(b"<!DOCTYPE html><html>") == "html"


def _grid(rows):
    g = Grid(source="sheet")
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            if v not in (None, ""):
                g.cells.append(make_cell(r, c, v))
    return g


def test_normalise_simple_table():
    g = _grid([
        ["Public finances", None, None],
        ["mln drams", None, None],
        [None, 2024, 2025],
        ["Total revenues", 100.5, 110.0],
        ["including:", None, None],
        ["taxes", 90, 95.5],
    ])
    n = normalise(g)
    assert n.title == "Public finances"
    assert n.unit == "mln drams"
    assert n.header_rows == [2]
    assert n.stub_cols == [0]
    assert len(n.observations) == 4
    taxes = [o for o in n.observations if o["row_label"] == "taxes"]
    assert taxes[0]["row_group"] == "Total revenues"
    assert {o["col_label"] for o in taxes} == {"2024", "2025"}


def test_normalise_code_column():
    g = _grid([
        ["code", "Name", "Jan", "Feb"],
        ["01", "Food", 1.5, 2.5],
        ["02", "Alcohol", 3.5, 4.5],
    ])
    n = normalise(g)
    assert n.stub_cols == [0, 1]
    assert n.observations[0]["row_label"] == "01 Food"
    assert n.observations[0]["col_label"] == "Jan"


def test_title_spanning_header_is_not_header():
    g = Grid(source="sheet")
    g.cells.append(make_cell(0, 0, "4.2.1. International tourism by countries", col_span=3))
    g.cells.append(make_cell(1, 1, 2024))
    g.cells.append(make_cell(1, 2, 2025))
    g.cells.append(make_cell(2, 0, "Bulgaria"))
    g.cells.append(make_cell(2, 1, 1.5))
    g.cells.append(make_cell(2, 2, 2.5))
    n = normalise(g)
    assert n.header_rows == [1]
    assert n.title == "4.2.1. International tourism by countries"
    assert n.observations[0]["col_label"] == "2024"


def test_header_cells_merged_over_a_whole_row_keep_the_header():
    """Row 2 has no cell of its own: every header cell above is merged down over it. The header
    goes on above it; a row under one merged title cell still ends the header."""
    g = Grid(source="pdf")
    g.cells += [make_cell(0, 0, "Industrial output by activities", col_span=4, row_span=2),
                make_cell(2, 0, "Activity", row_span=3), make_cell(2, 1, "Actual January-June", col_span=2),
                make_cell(2, 3, "Growth, %", row_span=3), make_cell(3, 1, "2015", row_span=2),
                make_cell(3, 2, "2014", row_span=2)]
    g.cells += [make_cell(5, c, v) for c, v in enumerate(["Ա", 1, 2, 3])]
    g.cells += [make_cell(6, c, v) for c, v in enumerate(["Mining", 120.5, 100.2, 120.3])]
    n = normalise(g)
    assert n.header_rows == [2, 3, 5]
    assert n.title == "Industrial output by activities"
    assert [o["col_label"] for o in n.observations] == [
        "Actual January-June | 2015 | 1", "Actual January-June | 2014 | 2", "Growth, % | 3"]


def test_text_drawn_again_inside_a_merged_header_cell_does_not_end_the_header():
    """"Փաստացի հունվար մարտ" is merged over two rows and three columns; the PDF draws its word
    "հունվար" once more as a cell of the second row. The header still goes up to the months."""
    g = Grid(source="pdf")
    g.cells += [make_cell(0, 0, "Activity", row_span=3), make_cell(0, 1, "Փաստացի հունվար մարտ", row_span=2,
                                                                  col_span=3),
                make_cell(0, 4, "Growth, %", row_span=3), make_cell(1, 2, "հունվար"),
                make_cell(2, 1, "2011թ.", col_span=2), make_cell(2, 3, "2010թ.")]
    g.cells += [make_cell(3, c, v) for c, v in ((0, "Ա"), (1, 1), (3, 2), (4, 3))]
    g.cells += [make_cell(4, 0, "Mining"), make_cell(4, 1, 120.5, col_span=2), make_cell(4, 3, 100.2),
                make_cell(4, 4, 120.3)]
    n = normalise(g)
    assert [o["col_label"] for o in n.observations] == [
        "Փաստացի հունվար մարտ | 2011թ. | 1", "Փաստացի հունվար մարտ | 2010թ. | 2", "Growth, % | 3"]


def test_unit_is_the_first_one_from_the_left():
    g = _grid([["մլն դրամ", "mln drams", None, None], [None, None, 2024, 2025], ["Ընդամենը", "Total", 1.5, 2.5]])
    assert normalise(g).unit == "մլն դրամ"


def test_mixed_unicode_and_armscii():
    text, fix = fix_text("²ñï³¹ñանքÇ (³ßËատաÝքներÇ,Í³é³ÛáõÃÛáõÝներÇ) ծաí³ÉÁ")
    assert fix == "armscii"
    assert text == "Արտադրանքի (աշխատանքների,ծառայությունների) ծավալը"
    # real guillemets around Unicode Armenian are kept
    assert fix_text("«Հայաստան» 2026") == ("«Հայաստան» 2026", None)
    assert fix_text("տարածքը 29.7 հազ. կմ²") == ("տարածքը 29.7 հազ. կմ²", None)


def test_table_cells_are_repaired_by_the_fonts_of_their_spans():
    from armstat.extract.textfix import fix_cell_text

    # short labels in an ArmSCII-8 font are not recognised by their characters alone
    # ("ìàðò" is "март" in cp1251 and "ՎՈՐՑ" in ArmSCII-8) ...
    assert fix_text("êÛáõÝÇù") == ("êÛáõÝÇù", None)
    # ... the spans of the page keep their fonts
    assert fix_cell_text("êÛáõÝÇù", [("êÛáõÝÇù", "Սյունիք")]) == "Սյունիք"
    assert fix_cell_text("10. ÎáõÉïÇí³ïáñÝ»ñ", [("ÎáõÉïÇí³ïáñÝ»ñ", "Կուլտիվատորներ")]) == "10. Կուլտիվատորներ"
    # a bilingual cell: the Russian part, in a cp1251 font, is decoded as Cyrillic
    assert fix_cell_text("êÛáõÝÇù / Ñþíèê", [("êÛáõÝÇù", "Սյունիք")]) == "Սյունիք / Сюник"
    # the span text with other spacing than the cell: the whole cell is in the legacy font
    assert fix_cell_text("àã ²äÐ »ñÏñÝ»ñ", [("àã  ²äÐ", "Ոչ  ԱՊՀ"), ("»ñÏñÝ»ñ", "երկրներ")]) == "Ոչ ԱՊՀ երկրներ"
    # without legacy spans nothing changes
    assert fix_cell_text("ìàðò", []) == "ìàðò"
    assert fix_cell_text("Հայաստան 2026", [("³", "ա")]) == "Հայաստան 2026"


def test_legacy_cyrillic_fonts():
    from armstat.extract.textfix import fix_cell_text

    # short Russian words in an 8-bit Cyrillic font are not recognised by their characters
    assert fix_text("Àâñòðèÿ") == ("Àâñòðèÿ", None)
    assert fix_text("Àâñòðèÿ", font_name="BalticaCyrillic") == ("Австрия", "cp1251")
    assert fix_text("ÿíâàðü-îêòÿáðü 2005ã.", font_name="TimesLatRus") == ("январь-октябрь 2005г.", "cp1251")
    assert fix_text("Австрия", font_name="BalticaCyrillic") == ("Австрия", None)  # already Unicode
    assert fix_text("ÎáõÉïÇí", font_name="ArialLatArm")[1] == "armscii"  # LatArm is Armenian
    assert fix_cell_text("Àâñòðèÿ", [("Àâñòðèÿ", "Австрия")]) == "Австрия"


def test_words_left_over_in_a_legacy_cell():
    from armstat.extract.textfix import fix_cell_text

    # the first span is split differently in the cell text; its words are decoded too
    assert fix_cell_text("Ýñ³ÝóÇóª\nÏ³Ý³Ûù", [("Ýñ³ÝóÇó", "նրանցից"), ("Ï³Ý³Ûù", "կանայք")]) == "նրանցից՝\nկանայք"


def test_a_short_word_is_not_replaced_inside_other_words():
    from armstat.extract.textfix import fix_cell_text

    # the one-letter word "â" ("в") of a span is not replaced inside the other words, which are
    # then decoded whole ("ïðîèçâîäñòâî", not "ïðîèçвîäñòвî")
    assert fix_cell_text("ïðîèçâîäñòâî â ÿíâàðå", [("â", "в")]) == "производство в январе"
    assert fix_cell_text("Â ÿíâàðå 2005ã.", [("Â", "В"), ("ã", "г")]) == "В январе 2005г."
    # a word whose first letter is in another (Unicode) font is still replaced
    assert fix_cell_text("количество оêîí÷åííûõ дел", [("êîí÷åííûõ", "конченных")]) == "количество оконченных дел"
    # Armenian: the "¨" inside "ºñ¨³Ý" is a letter of that word, decoded with the whole word
    assert fix_cell_text("ºñ¨³Ý ¨ Þ÷ñ³Ï", [("¨", "և"), ("Þ÷ñ³Ï", "Շփրակ")]) == "Երևան և Շփրակ"


def test_cell_text_in_other_fonts_next_to_legacy_spans():
    from armstat.extract.textfix import fix_cell_text

    # none of the spans is in the text (the caption above a table is in other fonts): its words
    # are still decoded, Russian by their bytes and the rest as Armenian
    pairs = [("Ð²Ø²Ê²èÜ", "ՀԱՄԱԽԱՌՆ"), ("ÂÍÓÒÐÅÍÍÅÃÎ", "ВНУТРЕННЕГО")]
    assert fix_cell_text("ÚÆÜ Ð²ÞÆìÜºð ЕТА АРМЕНИИ îäû", pairs) == "ՅԻՆ ՀԱՇԻՎՆԵՐ ЕТА АРМЕНИИ оды"
    # a footnote mark on a number is not an Armenian letter
    assert fix_cell_text("45.2²", pairs) == "45.2²"
    assert fix_cell_text("1000 m²", pairs) == "1000 m²"
    # a bilingual caption with more Russian spans than Armenian: each word by its own bytes
    pairs = [("ââîäà", "ввода"), ("øêîë", "школ"), ("ïî", "по"), ("Ù³ñ½áí", "մարզով")]
    assert fix_cell_text("Ù³ñ¹³ëÇñ³Ï³Ý û·ÝáõÃÛ³Ý ³ÛÉ ÙÇçáóÝ»ñÇ äðóãèõ ñðåäñòâ ãóìàíèòàðíîé ïîìîùè", pairs) \
        == "մարդասիրական օգնության այլ միջոցների других средств гуманитарной помощи"


def test_armscii_ligature_ev():
    from armstat.extract.textfix import decode_armscii

    # the legacy fonts have "և" at 0xA8 ("¨"), not the em dash of the ArmSCII-8 standard
    assert decode_armscii("ºñ¨³Ý") == "Երևան"
    assert decode_armscii("Î³Ã ¨ Ï³ÃÝ³ÙÃ»ñù") == "Կաթ և կաթնամթերք"
    assert fix_text("ºñ¨³Ý", font_name="ArialArmenian") == ("Երևան", "armscii")


def test_a_word_cut_by_the_cell_edge_is_decoded_by_its_span():
    from armstat.extract.textfix import fix_cell_text

    # the cell shows the start of the words of its spans ("ØÇñ·" = "Միրգ", "Fruit")
    pairs = [("ØÇñ· (μ³óÇ Ë³ÕáÕÇó)", "Միրգ (բացի խաղողից)"), ("ØÇñ·", "Միրգ"), ("òáñ»Ý", "Ցորեն")]
    assert fix_cell_text("ØÇñ\nFrui\nòáñ\nWh", pairs) == "Միր\nFrui\nՑոր\nWh"
    # a row code cut from the label is not a number with a footnote
    assert fix_cell_text("21²", [("21²ÛÉ ï³ñµ»ñ", "21Այլ տարբեր"), ("21²ÛÉ", "21Այլ")]) == "21Ա"
    # the end of a word, and a one-letter word that Russian text does not have
    assert fix_cell_text("»Ý", [("òáñ»Ý", "Ցորեն")]) == "են"
    assert fix_cell_text("»", [("»íñá", "եվրո")]) == "ե"
    assert fix_cell_text("I »\n2002", [("I »é³ÙëÛ³Ï", "I եռամսյակ"), ("»é³ÙëÛ³Ï", "եռամսյակ")]) == "I ե\n2002"
    # the guillemet at the start of the word is a letter of it, not a quote
    pairs = [("ÐÇÝ· ï³ñ»Ï³Ý ¨ ó³Íñ »ñ»Ë³Ý»ñ", "Հինգ տարեկան և ցածր երեխաներ"), ("»ñ»Ë³Ý»ñ", "երեխաներ")]
    assert fix_cell_text("ÐÇÝ· ï³ñ»Ï³Ý ¨ ó³Íñ »ñ»Ë³", pairs) == "Հինգ տարեկան և ցածր երեխա"
    # a Russian one-letter word is left to the other rules
    assert fix_cell_text("â ãîäó", [("âîäà", "вода"), ("ãîäó", "году")]) == "в году"
    # a decoded cut word does not turn the "»" ("ե") of the other words of the cell into a quote
    assert fix_cell_text("ØÇñ\n»ñÏñáñ¹", [("ØÇñ·", "Միրգ")]) == "Միր\nերկրորդ"


def test_a_span_over_two_cells_repairs_both():
    from armstat.extract.pdf import _spans_in
    from armstat.extract.textfix import fix_cell_text

    legacy = [((60.0, 100.0, 180.0, 110.0), "Î³Õ³Ùµ ÊÝÓáñ", "Կաղամբ Խնձոր")]
    left, right, below = (55.0, 99.0, 120.0, 111.0), (120.0, 99.0, 200.0, 111.0), (55.0, 112.0, 200.0, 122.0)
    assert fix_cell_text("Î³Õ³Ùµ", _spans_in(legacy, left)) == "Կաղամբ"
    assert fix_cell_text("ÊÝÓáñ", _spans_in(legacy, right)) == "Խնձոր"
    assert _spans_in(legacy, below) == []


def test_a_span_is_glued_only_to_letters_of_its_encoding():
    from armstat.extract.textfix import fix_cell_text

    # the ArmSCII-8 quotes "§" and "¦" around a cp1251 span are no cp1251 letters (staging pdf=5 had
    # "водка §Þðèé Долгорукий¦")
    words = [("Þðèé Äîëãîðóêèé", "Юрий Долгорукий"), ("Þðèé", "Юрий"), ("Äîëãîðóêèé", "Долгорукий"), ("¦", "»")]
    pairs = [("âîäêà", "водка"), ("§", "«"), *words]
    assert fix_cell_text("âîäêà §Þðèé Äîëãîðóêèé¦", pairs) == "водка «Юрий Долгорукий»"
    pairs = [("ûÕÇ §", "օղի «"), ("ûÕÇ", "օղի"), ("§", "«"), *words]
    assert fix_cell_text("ûÕÇ §Þðèé Äîëãîðóêèé¦", pairs) == "օղի «Юрий Долгорукий»"
    # the micro sign of another font is no cp1251 letter either (it is the ArmSCII-8 "բ")
    pairs = [("Óäåëüíàÿ ýëåêòðî-", "Удельная электро-"), ("Óäåëüíàÿ", "Удельная"), ("ýëåêòðî-", "электро-"),
             ("ïðîâîäèìîñòü,", "проводимость,"), ("Ñèì/ñì", "Сим/см")]
    assert fix_cell_text("Óäåëüíàÿ ýëåêòðî-\nïðîâîäèìîñòü,\nμÑèì/ñì", pairs) \
        == "Удельная электро-\nпроводимость,\nμСим/см"
    # letters of the same encoding still glue: "â" ("в") inside "ïðîèçâîäñòâî", "¨" ("և") inside "ºñ¨³Ý"
    assert fix_cell_text("ïðîèçâîäñòâî â ÿíâàðå", [("â", "в")]) == "производство в январе"
    assert fix_cell_text("ºñ¨³Ý ¨ Þ÷ñ³Ï", [("¨", "և"), ("Þ÷ñ³Ï", "Շփրակ")]) == "Երևան և Շփրակ"
    # a kerned span of one letter or mark: the words are decoded whole, the "»" ("ե") at the start
    # of a word is no quote
    pairs = [("ÀÝ", "Ըն"), ("¹", "դ"), ("³Ù»Ý", "ամեն"), ("Á", "ը"), ("ù", "ք"), ("³Ý", "ան"), ("Ç", "ի"),
             ("±", "՞"), ("Ï", "կ"), ("Ýá", "նո"), ("çÇó", "ջից"), ("»", "ե"), ("ñ", "ր"), ("Ë", "խ"),
             ("³ áõÝ»", "ա ունե"), ("³", "ա"), ("áõÝ»", "ունե"), ("ó", "ց"), ("É", "լ")]
    assert fix_cell_text("ÀÝ¹³Ù»ÝÁ ù³ÝÇ± ÏÝáçÇó »ù »ñ»Ë³ áõÝ»ó»É:", pairs) == "Ընդամենը քանի՞ կնոջից եք երեխա ունեցել:"
    # Armenian punctuation that the cell text moves to the start of the next word
    pairs = [("¹ñ³ÝóÇóª Áëï  å³ï×³éÝ»ñÇ.", "դրանցից՝ ըստ  պատճառների."), ("¹ñ³ÝóÇóª", "դրանցից՝"), ("Áëï", "ըստ"),
             ("å³ï×³éÝ»ñÇ.", "պատճառների.")]
    assert fix_cell_text("¹ñ³ÝóÇó ªÁëï å³ï×³éÝ»ñÇ.", pairs) == "դրանցից ՝ըստ պատճառների."


def test_mac_cyrillic():
    from armstat.extract.textfix import (
        decode_mac_cyrillic,
        fix_mac_cyrillic,
        is_legacy_cyrillic_font,
        is_mac_cyrillic_font,
        mac_cyrillic_evidence,
    )

    # the Baltica fonts of Mac documents; the Windows ones are cp1251
    assert all(map(is_mac_cyrillic_font, ["BalticaPlain", "BalticaBold", "BalticaItalic", "ABCDEF+BalticaBold"]))
    assert not any(map(is_mac_cyrillic_font, ["Baltica", "Baltica-Italic", "BalticaCyrillic", "RussianBaltica"]))
    assert is_legacy_cyrillic_font("Baltica-Italic")
    # spans keep the ligature "ﬂ" ("я"), table cells expand it to "fl"; "р" (0xF0) comes as "ð"
    assert fix_mac_cyrillic("Ì‡·Î˛‰ÂÌËﬂ") == ("наблюдения", "maccyr")
    assert decode_mac_cyrillic("flÌ‚‡ð¸") == "январь"
    assert decode_mac_cyrillic("ÇÂÎËÍÓ·ðËÚ‡ÌËﬂ") == "Великобритания"
    assert decode_mac_cyrillic("“ëéñàÄãúçé-ùäéçéåàóÖëäéÖ") == "“СОЦИАЛЬНО-ЭКОНОМИЧЕСКОЕ"
    assert fix_mac_cyrillic("2002") == ("2002", None)
    assert fix_mac_cyrillic("Всего") == ("Всего", None)
    # letters that only Mac-Cyrillic has decide; capitals read better as Mac-Cyrillic, and the
    # cp1251 text of a Windows "BalticaBold" reads better as cp1251
    assert mac_cyrillic_evidence("ÔÎÓ˘‡‰¸") > 0
    assert mac_cyrillic_evidence("ëéñàÄãúçé") > 0
    assert mac_cyrillic_evidence("Îáúåìû ïàññàæèðîïåðåâîçîê") < 0


def test_mac_cyrillic_table_cells():
    from armstat.extract.textfix import fix_cell_text

    # real cells of sv PDFs, with the Mac-Cyrillic spans of the page in the form of the cell text
    pairs = [("Ó·˘‡fl", "общая"), ("(ÔÓÎÂÁÌ‡fl)", "(полезная)"), ("ÔÎÓ˘‡‰¸,", "площадь,"), ("Í‚.Ï", "кв.м")]
    assert fix_cell_text("Ó·˘‡fl\n(ÔÓÎÂÁÌ‡fl)\nÔÎÓ˘‡‰¸,\nÍ‚.Ï", pairs) == "общая\n(полезная)\nплощадь,\nкв.м"
    pairs = [("ŸüÌ‚‡ð¸-", "ўЯнварь-"), ("ÙÂ‚ð‡Î¸", "февраль"), ("2002„.", "2002г.")]
    assert fix_cell_text("ŸüÌ‚‡ð¸-\nÙÂ‚ð‡Î¸\n2002„.", pairs) == "ўЯнварь-\nфевраль\n2002г."
    # words left over: by the letters that only Mac-Cyrillic has, or by the majority of the spans
    pairs = [("ëéñàÄãúçé", "СОЦИАЛЬНО"), ("ÍÇÚ", "кВт")]
    assert fix_cell_text("flÌ‚‡ð¸ 2002„.\nÍÇÚ.\nëéñàÄã", pairs) == "январь 2002г.\nкВт.\nСОЦИАЛ"
    # a word cut by the cell edge, and a cp1251 word next to Mac-Cyrillic spans of another cell
    pairs = [("5. ëéñàÄãúçO-ÑÖåéÉêÄîàóÖëäàâ ëÖäíéê", "5. СОЦИАЛЬНO-ДЕМОГРАФИЧЕСКИЙ СЕКТОР"),
             ("ëÖäíéê", "СЕКТОР"), ("Áðîì", "Бром")]
    assert fix_cell_text("éê Áðîì", pairs) == "ОР Бром"
    # a bilingual cell: the Armenian part stays ArmSCII-8
    pairs = [("ÀÝ¹³Ù»ÝÁ", "Ընդամենը"), ("ÇÒÂ„Ó", "Всего")]
    assert fix_cell_text("ÀÝ¹³Ù»ÝÁ / ÇÒÂ„Ó", pairs) == "Ընդամենը / Всего"


def test_libreoffice_gets_a_valid_profile_address_and_a_hung_run_is_killed(tmp_path, monkeypatch):
    """On Windows "file://C:\\..." is no address: LibreOffice waited for ever on an error message."""
    import subprocess

    from armstat.extract import word

    calls, killed = [], []

    class Hung:
        pid = 1

        def __init__(self, cmd, **_kw):
            calls.append(cmd)

        def wait(self, timeout=None):
            if timeout is not None:
                raise subprocess.TimeoutExpired("soffice", timeout)

    monkeypatch.setattr(word, "SOFFICE", "soffice")
    monkeypatch.setattr(word.subprocess, "Popen", Hung)
    monkeypatch.setattr(word, "_kill_tree", lambda proc: killed.append(proc.pid))
    source = tmp_path / "a.doc"
    source.write_bytes(b"x")
    assert word.convert_to_docx([("a", source)], tmp_path / "out", timeout=1) == {}
    profile = next(a for a in calls[0] if a.startswith("-env:UserInstallation="))
    assert profile.startswith("-env:UserInstallation=file:///")
    assert "\\" not in profile
    assert killed == [1]
