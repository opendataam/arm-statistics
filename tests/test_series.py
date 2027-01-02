from datetime import date

from armstat.series.cpi import M_BASE, M_DEC, M_MOM, M_YOY, M_YTD, classify_measure
from armstat.series.labels import find_city, find_month, find_quarter, find_year
from armstat.series.periods import normalise_title, parse_title_period
from armstat.series.registry import classify, file_section, issue_periods, publication_series, sheet_key


def test_title_periods():
    p = parse_title_period("Consumer price index in the Republic of Armenia in January-September of 2026")
    assert (p.type, p.start, p.end) == ("ytd", date(2026, 1, 1), date(2026, 9, 30))
    assert parse_title_period("Socio-Economic Situation of RA, January 2026").label == "2026-01"
    p = parse_title_period("Number of Permanent Population of RA as of 1 October in 2026")
    assert (p.type, p.start) == ("date", date(2026, 10, 1))
    assert parse_title_period("Food Security and Poverty, January - December 2025").label == "2025"
    assert parse_title_period("National Accounts of Armenia, 1990-1993").label == "1990-1993"
    assert parse_title_period("Small and medium entrepreneurship 2025(2024)").label == "2024"
    assert parse_title_period("Catalogue") is None


def test_an_issue_with_a_wrong_period_in_its_title():
    wrong = issue_periods()[1141]["title_en"]
    period = lambda pub_id, title: publication_series([{"pub_id": pub_id, "title_en": title}])[0]["period_end"]  # noqa: E731
    assert period(1141, wrong) == date(2010, 3, 31)
    # the title was corrected, or it is another issue: the title tells
    assert period(1141, "Construction in the Republic of Armenia, January-June 2010") == date(2010, 6, 30)
    assert period(962, wrong) == date(2009, 3, 31)
    assert all(parse_title_period(c["period"]) for c in issue_periods().values())


def test_series_classification():
    assert classify("Socio- Economic Situation of RA, January-October 2019 (Armenian, Russian)") == "sv"
    assert classify("SOCIAL- ECONOMY SITUATION OF RA , JANUARY-AUGUST 2001") == "sv"
    assert classify("Consumer price indexes (prices) in the Republic of Armenia, January 2017") == "cpi"
    # each agricultural census is a series of its own
    assert classify("Main Findings Agricultural Census 2014 of the Republic of Armenia") == "agri_census_2014"
    assert classify("The Main Results of the 2014 Comprehensive Agricultural Census of the Republic of Armenia "
                    "for Lori Marz") == "agri_census_2014"
    assert classify("2024 Agricultural Census of the Republic of Armenia") == "agri_census_2024"
    assert classify("The Main Results of the 2024 Compre hensive Agricultural Census of the Republic of Armenia "
                    "for Vayots Dzor Marz") == "agri_census_2024"
    assert classify("Main Indicators of Industrial Organizations by Economic Activities (5-digit code)") == "ind_nace5"
    assert classify("Main Indicators of Industrial Organizations by Economic Activities (two-digit code), "
                    "by Marzes and Yerevan city") == "ind_nace2_marz"
    # a marz edition whose English title leaves out the marzes: the Armenian title tells
    two_digit = "Main Indicators of Industrial Organizations by Economic Activities (two-digit code), for March 2012"
    assert classify(two_digit) == "ind_nace2"
    assert classify(two_digit, "Արդյունաբերական կազմակերպությունների հիմնական ցուցանիշներն ըստ տնտեսական "
                               "գործունեության երկնիշ դասակարգման, ըստ մարզերի և ք. Երևանի") == "ind_nace2_marz"
    assert classify(two_digit, "Արդյունաբերական կազմակերպությունների հիմնական ցուցանիշներն ըստ տնտեսական "
                               "գործունեության երկնիշ դասակարգման") == "ind_nace2"
    assert classify("Social Situation of RA in 2025") == "social_situation"
    assert classify("Report on Ageing Survey in RA") == "other"


def test_template_keys():
    assert file_section("sv_09_26a_121.xlsx") == "121"
    assert file_section("cpi_03_2018.xls") == ""
    assert sheet_key("Sheet 3") == ""
    assert sheet_key("TABLE 3") == "table 3"
    a = normalise_title("Արդյունաբերական արտադրանքի ծավալը, 2025թ. հունվար-մարտ")
    b = normalise_title("Արդյունաբերական արտադրանքի ծավալը, 2026թ. հունվար-հունիս")
    assert a == b == "արդյունաբերական արտադրանքի ծավալը"


def test_labels():
    assert (find_year("2010 | հունվար | 1"), find_month("2010 | հունվար | 1")) == (2010, 1)
    assert find_month("2022 | XII") == 12
    assert find_month("2026 ՍԵՊՏԵՄԲԵՐ | Հրազդան") == 9
    assert find_quarter("2026թ. I եռամսյակը") == 1
    assert find_quarter("2022 IV quarter") == 4
    assert find_city("2022 December | Yerevan") == "yerevan"
    assert find_city("ՀՀ, | ընդամենը") == "AM"


def test_cpi_measures():
    assert classify_measure("(percentage change over 1 month)") == (M_MOM, None)
    assert classify_measure("(December 2021=100)") == (M_DEC, None)
    assert classify_measure("(2025թ. դեկտեմբերը=100)") == (M_DEC, None)
    assert classify_measure("հավելաճը նախորդ ամսվա համեմատ") == (M_MOM, None)
    assert classify_measure("յուրաքանչյուր ամիսը նախորդ տարվա համապատասխան ամսվա համեմատ") == (M_YOY, None)
    assert classify_measure("տարվա սկզբից հաշվարկված ժամանակահատվածը ... (աճողական կարգով)") == (M_YTD, None)
    assert classify_measure("2016թ-ի դեկտեմբերի համեմատ") == (M_DEC, None)
    assert classify_measure("2010թ-ի համեմատ") == (M_BASE, "2010")
    assert classify_measure("ՀԱՅԱՍՏԱՆԻ ՀԱՆՐԱՊԵՏՈՒԹՅՈՒՆՈՒՄ 2015թ.=100") == (M_BASE, "2015")


def test_period_phrases():
    from armstat.series.phrases import find_periods

    ps = find_periods("2026թ. | հունվար- | սեպտեմբերը | 2025թ. | հունվար- | սեպտեմբերի նկատմամբ, %")
    assert [(p.year, p.m1, p.m2, p.kind) for p in ps] == [(2026, 1, 9, "ytd"), (2025, 1, 9, "ytd")]
    assert [(p.m1, p.m2, p.kind) for p in find_periods("I եռամսյակ")] == [(1, 3, "quarter")]
    assert [(p.year, p.kind) for p in find_periods("2025 թվական")] == [(2025, "year")]
    ps = find_periods("январь-сентябрь 2026г. в % к январю-сентябрю 2025г.")
    assert [(p.year, p.m1, p.m2) for p in ps] == [(2026, 1, 9), (2025, 1, 9)]
    # a sign of minus in the place of the dash (sv 1792, 2072)
    for text, year, last in (("2016թ. հունվար−հունիս", 2016, 6), ("2018թ. հունվար₋օգոստոս", 2018, 8)):
        assert [(p.year, p.m1, p.m2, p.kind) for p in find_periods(text)] == [(year, 1, last, "ytd")]


def test_bulletin_measures():
    from armstat.series.bulletin import SVBuilder, loose_key
    from armstat.series.phrases import find_periods

    b = SVBuilder()

    def m(label):
        measure, target, ref = b._measure(label, find_periods(label), "")
        return measure, (target.year, target.m1, target.m2) if target else None, \
            (ref.year, ref.m1, ref.m2) if ref else None

    assert m("%-ով | 2025թ. սեպտեմբերի նկատմամբ") == ("ref_explicit", None, (2025, 9, 9))
    assert m("նախորդ տարվա նկատմամբ | 2026թ. | հունվար") == ("yoy", (2026, 1, 1), None)
    assert m("Ընդամենի | նկատմամբ, % | 2026թ. | հունվար- | սեպտեմբեր")[0] == "share"
    assert m("նախորդ տարվա դեկտեմբերի նկատմամբ | Սպառողական գների ինդեքս")[0] == "dec"
    assert m("2026թ սեպտեմբեր, | ընդամենը, | մլն. դրամ") == ("level", (2026, 9, 9), None)
    p = find_periods("2026թ. սեպտեմբեր 2025թ. սեպտեմբերի")
    assert b._relation(p[0], p[1]) == "yoy"
    p = find_periods("2026թ. սեպտեմբեր 2026թ. օգոստոսի")
    assert b._relation(p[0], p[1]) == "prev"
    assert loose_key("B+C+D+E Ամբողջ արդյունաբերություն", drop_code=True) == \
        loose_key("Ամբողջ արդյունաբերությունը", drop_code=True)
    assert loose_key("(ընթացիկ գներով) նկատ- մամբ") == "ընթացիկգներովնկատմամբ"


def test_table_matching():
    from armstat.series.bulletin import loose_key
    from armstat.series.matching import Idf, cluster, make_signature, similarity, stitch_similarity

    def sig(title, rows, header=""):
        return make_signature(title, " | ".join(rows), header, loose_key)

    excel = sig("4. ԱՐՏԱՔԻՆ ՀԱՏՎԱԾ 4.1.1 Արտաքին և փոխադարձ առևտուր",
                ["Արտահանում", "Ներմուծում", "Առևտրաշրջանառություն", "Հաշվեկշիռ"], "2026թ. սեպտեմբեր")
    word = sig("4.1.1 Արտաքին առևտուր Արտաքին առևտրաշրջանառությունը",
               ["Արտահանումը", "Ներմուծումը", "Առևտրաշրջանառությունը", "Հաշվեկշիռը"], "2014թ. սեպտեմբեր")
    other = sig("ՀՀ արտաքին առևտուրն ըստ առանձին երկրների", ["Ռուսաստան", "Չինաստան", "Իրան", "Վրաստան"])
    idf = Idf([excel, word, other])
    assert similarity(excel, word, idf) > similarity(excel, other, idf)
    assert stitch_similarity(excel, other, idf) == 0.0  # different rows: never linked
    # two issues apart in time with different formats end up in one group (stitching)
    tables = [
        {"table_id": 1, "pub_id": 10, "published_date": date(2026, 9, 1), "section": "411", "table_no": 1, "sig": excel},
        {"table_id": 2, "pub_id": 1, "published_date": date(2014, 9, 1), "section": "411", "table_no": 1, "sig": word},
        {"table_id": 3, "pub_id": 10, "published_date": date(2026, 9, 1), "section": "411", "table_no": 2, "sig": other},
    ]
    groups = cluster(tables)
    assert groups[1] is groups[2]
    assert groups[3] is not groups[1]


def test_tables_with_months_in_rows_are_told_apart_by_title():
    from armstat.series.bulletin import loose_key
    from armstat.series.matching import Idf, make_signature, similarity

    months = " | ".join(["Հունվար", "Փետրվար", "Մարտ", "I եռամսյակ", "Ապրիլ"])
    hdr = "ընթացիկ գներով | նախորդ ժամանակաշրջանի նկատմամբ"
    total = make_signature("Առևտրի շրջանառությունը և ինդեքսները, 2023թ.", months, hdr, loose_key)
    cars = make_signature("Ավտոմեքենաների առևտրի շրջանառությունը և դրա ինդեքսները, 2023թ.", months, hdr,
                          loose_key)
    total_2022 = make_signature("Առևտրի շրջանառությունը և դրա ինդեքսները, 2022թ.", months, hdr, loose_key)
    assert not total.rows  # months are not row signatures
    idf = Idf([total, cars, total_2022])
    assert similarity(total, total_2022, idf) > similarity(total, cars, idf)


def test_month_ranges_without_the_hyphen():
    from armstat.series.phrases import find_periods

    def spans(text):
        return [(p.year, p.m1, p.m2) for p in find_periods(text)]

    # PDF extraction sometimes loses the hyphen of "հունվար-սեպտեմբեր"
    assert spans("Փաստացի հունվար սեպտեմբեր | 2019թ.")[0] == (None, 1, 9)
    # a month with a case ending is not the start of a range: "November to October", "January to December"
    assert spans("2021թ. | նոյեմբերը | հոկտեմբերի | նկատմամբ, | %") == [(2021, 11, 11), (None, 10, 10)]
    assert spans("2026թ. հունվարը դեկտեմբերի նկատմամբ") == [(2026, 1, 1), (None, 12, 12)]


def test_cities_in_capitals():
    # capitals spell the ligature "և" as "ԵՎ"; the source misspells Vanadzor once
    assert find_city("ԱՂՅՈՒՍԱԿ 2-1 ԵՐԵՎԱՆ ՔԱՂԱՔԻ") == "yerevan"
    assert find_city("ԱՂՅՈՒՍԱԿ 7-2 ԻՋԵՎԱՆ ՔԱՂԱՔԻ") == "ijevan"
    assert find_city("ԱՂՅՈՒՍԱԿ 4-2 ՎԱՆԱՉՈՐ ՔԱՂԱՔԻ") == "vanadzor"
    assert find_city("ԵՎՐՈ") is None
