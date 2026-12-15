"""Layouts of the CPI workbooks 2009-2016: column blocks, comparison columns, two-line items."""

from datetime import date

from armstat.series.cpi import M_DEC, M_YOY, M_YTD, CPIBuilder, column_blocks, compare_column


def test_compare_columns():
    assert compare_column("հունվար-փետրվարը | 2009թ.հունվար-փետրվարի | համեմատ") == (M_YTD, 2, 2010)
    assert compare_column("հունվարը | 2009թ. հունվարի | համեմատ") == (M_YOY, 1, 2010)
    assert compare_column("2010 | հունվարը | 2009 դեկտեմբերի համեմատ") == (M_DEC, 1, 2010)
    assert compare_column("մարտը | 2009 դեկտեմբերի համեմատ") == (M_DEC, 3, 2010)
    assert compare_column("2025թ. հունվարը | 2024թ. հունվարի նկատմամբ") == (M_YOY, 1, 2025)
    assert compare_column("2010 | հունվար | 1") is None  # a month, no comparison
    assert compare_column("տարվա սկզբից հաշվարկված ժամանակահատվածը նախորդ տարվա | համապատասխան "
                          "ժամանակահատվածի համեմատ") == (M_YTD, None, None)


def test_column_blocks():
    assert column_blocks([2, 3, 4, 5, 7, 8, 9, 11, 12]) == {2: 0, 3: 0, 4: 0, 5: 0, 7: 1, 8: 1, 9: 1, 11: 2, 12: 2}


def _o(row, col, label, value, inherited=False, col_label=""):
    return {"row": row, "col": col, "row_label": label, "row_label_inherited": inherited, "col_label": col_label,
            "value": value, "value_text": str(value)}


def test_two_line_items_and_name_continuations():
    obs = [_o(10, 3, "պարենային ապրանքներ", 111.5), _o(11, 3, "(ներառյալ ոգելից խմիչք և ծխախոտ)", -2.6),
           _o(13, 3, "հացամթերք", 112.6), _o(14, 3, "հացամթերք", -0.2),  # the second line repeats the name
           _o(16, 3, "ձուկ", 101.0), _o(17, 3, "ձուկ", 0.5, inherited=True),
           _o(20, 3, "234 Ծառայություններ հագուստի կարի պատվերով`", 142.1),
           _o(22, 3, "239 Ծառայություններ բնակարանի վերանորոգման", 104.5), _o(23, 3, "հետ կապված (սպիտակեցում)", 0)]
    stubs = {21: "տղամարդու կոստյումի կար"}  # a continuation on a row without numbers
    line_of, label_of = CPIBuilder._row_lines(obs, two_line=True, stubs=stubs)
    assert (line_of[10], line_of[11]) == (1, 2)
    assert label_of[10] == label_of[11] == "պարենային ապրանքներ (ներառյալ ոգելից խմիչք և ծխախոտ)"
    assert (line_of[13], line_of[14], line_of[17]) == (1, 2, 2)
    assert label_of[20] == "234 Ծառայություններ հագուստի կարի պատվերով` տղամարդու կոստյումի կար"
    assert line_of[23] == 2 and label_of[22].endswith("(սպիտակեցում)")
    # the full name maps "food including alcohol and tobacco" to its own aggregate
    assert CPIBuilder().product(label_of[10], "hy", coicop=False) == "food_alc_tob"
    assert CPIBuilder().product("պարենային ապրանքներ", "hy", coicop=False) == "food"


def test_column_blocks_take_the_measures_of_their_footnote_markers():
    """Table 2 of the 2010-2016 workbooks: December = 100 and months (line 2: change on the previous
    month), then the same months again (line 1: cumulative, line 2: on the same month a year ago)."""
    b = CPIBuilder()
    cols = {3: "2014 | դեկտեմբեր | 12", 4: "2015 | հունվար | 1", 5: "փետրվար | 2",
            7: "2015 | հունվար | 1", 8: "փետրվար | 2"}
    rows = {10: {3: 100, 4: 104.8, 5: 103.9, 7: 105.7, 8: 106.4}, 11: {4: 4.8, 5: -0.9, 7: 5.7, 8: 7.1}}
    obs = [_o(r, c, "Սպառողական գների ինդեքս, ընդամենը", v, inherited=(r == 11), col_label=cols[c])
           for r, vals in rows.items() for c, v in vals.items()]
    notes = ["*) Երկրորդ տողով ` հավելաճը նախորդ ամսվա համեմատ:",
             "**) Առաջին տողով` տարվա սկզբից հաշվարկված ժամանակահատվածը նախորդ տարվա համապատասխան "
             "ժամանակահատվածի համեմատ (աճողական կարգով):",
             "***) Երկրորդ տողով ` յուրաքնչյուր ամիսը նախորդ տարվա համապատասխան ամսվա համեմատ:"]
    markers = [(11, 6, "*"), (10, 9, "**"), (11, 9, "***")]
    t = {"table_id": 1, "title": "ԱՂՅՈՒՍԱԿ 2 ՍՊԱՌՈՂԱԿԱՆ ԳՆԵՐԻ ԻՆԴԵՔՍԸ", "caption": None, "text_script": "hy",
         "period_end": date(2015, 2, 28), "pub_id": 1, "sha256": "x", "sheet_name": "2", "table_no": 1}
    got = {(o.indicator, o.period_start.month): o.value for o in b._table(t, obs, notes, [], markers, {})}
    assert got == {("cpi_dec_index", 1): 104.8, ("cpi_dec_index", 2): 103.9,
                   ("cpi_mom", 1): 4.8, ("cpi_mom", 2): -0.9,
                   ("cpi_ytd_yoy", 1): 5.7, ("cpi_ytd_yoy", 2): 6.4,
                   ("cpi_yoy", 1): 5.7, ("cpi_yoy", 2): 7.1}


def test_a_footnote_names_its_line_wherever_its_marker_stands():
    """Table 1-1 of 2016: the marker of "increment on the previous month" stands on the first line."""
    b = CPIBuilder()
    cols = {2: "2015 | դեկտեմբեր | 12", 3: "2016 | հունվար | 1", 4: "փետրվար | 2"}
    rows = {11: {2: 100, 3: 102.2, 4: 100.8}, 12: {3: 2.2, 4: -1.4}}
    obs = [_o(r, c, "Սպառողական գների ինդեքս, ընդամենը", v, inherited=(r == 12), col_label=cols[c])
           for r, vals in rows.items() for c, v in vals.items()]
    t = {"table_id": 1, "title": "ԱՂՅՈՒՍԱԿ 1-1 ՍՊԱՌՈՂԱԿԱՆ ԳՆԵՐԻ ԻՆԴԵՔՍԸ (ըստ խոշորացված 10 խմբերի)",
         "caption": None, "text_script": "hy", "period_end": date(2016, 2, 29), "pub_id": 1, "sha256": "x",
         "sheet_name": "1-1,1-2", "table_no": 1}
    got = {(o.indicator, o.period_start.month): o.value
           for o in b._table(t, obs, ["*) Հավելաճը նախորդ ամսվա համեմատ:"], [], [(11, 14, "*")], {})}
    assert got == {("cpi_dec_index", 1): 102.2, ("cpi_dec_index", 2): 100.8, ("cpi_mom", 1): 2.2, ("cpi_mom", 2): -1.4}
