"""A number before the name of a row is a code in one table ("10 Food") and a part of the name in another ("10-49 persons")."""
from datetime import date

import pytest

from armstat.series.bulletin import SVBuilder, loose_key, row_key
from armstat.series.matching import Group

SIZES = ["6-15 մարդ (փոքր)", "16-30 մարդ (միջին)", "31 և ավելի մարդ (խոշոր)"]
NEW_SIZES = ["10-49 մարդ (փոքր)", "50-249 մարդ (միջին)", "250 և ավելի մարդ (խոշոր)"]


def _obs(rows, col_label="Ընդամենը", group=None):
    return [{"row": r, "col": 2, "row_label": label, "row_label_alt": None, "row_group": group, "row_label_inherited": False,
             "col_label": col_label, "value": v, "value_text": None} for r, (label, v) in enumerate(rows.items(), 1)]


def _items(*issues, groups=(None,)):
    """{value: name of its item} of one table in several issues, and {value: code of the item}."""
    b = SVBuilder()
    b.section_names = {}
    names, codes = {}, {}
    for i, rows in enumerate(issues, 1):
        t = {"table_id": i, "sha256": f"f{i}", "table_no": 1, "sheet_name": None, "title": "Ծառայությունների ծավալը", "caption": None,
             "unit": None, "source": "docx", "pub_id": i, "section": "6200", "header_text": "Ընդամենը", "period_type": "month",
             "period_start": date(2014, 2 + i, 1), "period_end": date(2014, 2 + i, 30 + i % 2)}
        obs = [{**o, "row": o["row"] + 20 * k} for k, g in enumerate(groups) for o in _obs(rows[k] if g else rows, group=g)]
        for o in b._table(t, Group(uid=1, section="6200", code="6200.t"), obs, None, None):
            codes[o.value] = o.dims["item"]
            names[o.value] = b.dim_values["item"][codes[o.value]].name_hy if codes[o.value] != "-" else None
    return names, codes


def test_old_and_new_size_classes_are_different_series():
    """Small enterprises had 6 to 15 workers, then 10 to 49: figures of two classes stood in one series under one name."""
    names, codes = _items(dict(zip(SIZES, (1.1, 1.2, 1.3), strict=True)), dict(zip(NEW_SIZES, (2.1, 2.2, 2.3), strict=True)))
    assert [names[v] for v in (1.1, 1.2, 1.3)] == SIZES and [names[v] for v in (2.1, 2.2, 2.3)] == NEW_SIZES
    assert len(set(codes.values())) == 6


def test_an_age_is_the_same_series_in_whatever_row_it_stands():
    names, codes = _items({"7 տարեկան": 1.7, "8 տարեկան": 1.8, "9 տարեկան": 1.9}, {"9 տարեկան": 2.9, "30-65 տարեկան": 2.3})
    assert codes[1.9] == codes[2.9] and names[1.9] == "9 տարեկան" and names[2.3] == "30-65 տարեկան"
    assert len(set(codes.values())) == 4


def test_groups_of_months_keep_the_size():
    """Months under "6-15 persons" and, below, under "16-30 persons"."""
    months = ({"Հունվար": 1.1, "Փետրվար": 1.2}, {"Հունվար": 2.1, "Փետրվար": 2.2})
    names, codes = _items(months, groups=("6-15 մարդ", "16-30 մարդ"))
    assert (names[1.1], names[2.1]) == ("6-15 մարդ", "16-30 մարդ") and codes[1.1] == codes[1.2] != codes[2.1] == codes[2.2]


@pytest.mark.parametrize(("a", "b"), [
    ("31 և ավելի մարդ (խոշոր)", "250 և ավելի մարդ (խոշոր)"), ("101 և ավելի", "250 և ավելի"), ("60 և բարձր", "65 և-բարձր"),
    ("6-15 մարդ (փոքր)", "10-49 մարդ (փոքր)"), ("0-4 տարեկան մահեր", "1-4 տարեկան մահեր"), ("60+ տարեկան", "61+ տարեկան"),
    ("18 տարե-կան և բարձր", "30 տարեկան և բարձր"), ("16-24 տարեկաններ", "26-60 տարեկաններ"), ("0.5 դրույքով", "0.75 դրույքով"),
    ("1-3 ամիս", "4-6 ամիս"), ("1-2 տարի", "6-10 տարի"), ("1 տարուց ավել", "3 տարուց ավել"), ("2 սենյակ", "3 սենյակ"),
    ("1-6 տարեկան", "16 տարեկան"), ("1 - 6 տարեկան", "16 տարեկան"), ("1.5 մ", "15 մ"), ("60 տարեկան", "60+ տարեկան"),
    ("0 երեխա", "1 երեխա"), ("25-100 մ", "101-200 մ"), ("501-600 հազ. դրամ", "601-700 հազ. դրամ"), ("0-27 օրական", "0-6 օրական"),
    ("2008 թ. հունվարի 1-ի դրությամբ", "2009 թ. հունվարի 1-ի դրությամբ")])
def test_quantities_tell_the_rows_apart(a, b):
    assert row_key(a) != row_key(b)


@pytest.mark.parametrize(("a", "b"), [
    ("10 Սննդամթերքի արտադրություն", "Սննդամթերքի արտադրություն"), ("B+C+D+E Ամբողջ արդյունաբերություն", "Ամբողջ արդյունաբերությունը"),
    ("1.1 Դրամով", "1.2 Դրամով"), ("7 մետաղական հանքաքարի արդյունահանում", "07 մետաղական հանքաքարի արդյունահանում"),
    ("10 կրթություն", "09 Կրթություն"), ("2.4. մինչև 18 տարեկան երեխա", "3.4. մինչև 18 տարեկան երեխա"), ("1. տարիքային", "1.1. տարիքային"),
    ("11. Երեխայի ծննդյան նպաստ", "Երեխայի ծննդյան նպաստ"), ("4 Մանե", "8 Մանե"), ("63-355 մմ առանցքով", "մմ առանցքով"),
    ("08 Բնակարանային տնտեսություն", "Բնակարանային տնտեսություն"), ("26.52 ժամացույցների արտադրություն", "ժամացույցների արտադրություն")])
def test_codes_are_dropped_as_before(a, b):
    assert row_key(a) == row_key(b)


@pytest.mark.parametrize(("a", "b"), [
    ("10 – 49 մարդ (փոքր)", "10-49 մարդ (փոքր)"), ("10-49մարդ", "10-49 մարդ"), ("31 և ավե- լի մարդ", "31 և ավելի մարդ"),
    ("0,5 դրույքով", "0.5 Դրույքով"), ("18 տարե-կան և բարձր", "18 տարեկան և բարձր"), ("65 և-բարձր", "65 և բարձր"),
    ("2008թ. հունվարի 1-ի դրությամբ", "2008 թ. հունվարի 1-ի դրությամբ")])
def test_one_quantity_printed_in_two_ways_is_one_row(a, b):
    assert row_key(a) == row_key(b)


def test_names_without_a_number_are_keyed_as_before():
    """"Annual" and "aged" are one Armenian word: the row "Annual" of the national accounts was named "aged 18-29"."""
    assert row_key("Տարեկան") == loose_key("Տարեկան") != row_key("18-29 տարեկան")
    assert row_key(None) == row_key("") == ""


def test_points_keep_any_number():
    assert row_key("117 մակերևույթից", points=True) != row_key("131 մակերևույթից", points=True)
    assert row_key("117 մակերևույթից") == row_key("131 մակերևույթից")
