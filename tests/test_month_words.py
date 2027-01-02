""""մարտ" is March, but also "battle" and the beginning of names: Մարտիրոսյան is a surname, not a month."""
from datetime import date

import pytest

from armstat.series.bulletin import SVBuilder
from armstat.series.matching import Group
from armstat.series.phrases import find_periods, strip_periods


def _periods(text):
    return [(p.year, p.m1, p.m2) for p in find_periods(text)]


@pytest.mark.parametrize("label", [
    "17. Մարտիրոսյան", "16 Մարտիրոսյան", "ՄԱՐՏԻՐՈՍՅԱՆ", "գ. Մարտիրոս", "Մարտիրոսի", "Մարտիրոսովա", "Մարտինյան", "Մարտիկ",
    "46. Մարտին", "46 Մարտին",
    "Սենթ Մարտեն", "Մարտինիկա", "Մարտենյան վառարաններ", "ք. Մարտունի", "Մարտու նի", "Մարտու-նի 72 Գետաբերան", "ՄԱՐՏՈՒՆԻ",
    "Եռամարտ", "Ծանրամարտ", "Ազատ ոճի ըմբշամարտ", "Ավտոմոբիլային մարտկոցներ, հատ", "ՄԱՐՏԿՈՑՆԵՐԻ",
    "այլ պետություններում մարտական գործողությունների ժամանակ", "Կար-գապա-հական գու-մարտա-կում պահելը",
    "Դիմորդը չի կարողացել հաստատել իր ճշմարտացիությունը"])
def test_words_that_begin_like_march(label):
    assert find_periods(label) == [] and strip_periods(label) == label


@pytest.mark.parametrize("label, want", [
    ("մարտ", [(None, 3, 3)]), ("Մարտ", [(None, 3, 3)]), ("ՄԱՐՏ", [(None, 3, 3)]), ("մարտին", [(None, 3, 3)]),
    ("Մարտին", [(None, 3, 3)]), ("2006 մարտին", [(2006, 3, 3)]), ("12. Մարտ", [(None, 3, 3)]), ("5. Հունվար-մարտին", [(None, 1, 3)]),
    ("2006 ՄԱՐՏ | Երևան", [(2006, 3, 3)]), ("2021թ. մարտի 1-ի դրությամբ", [(2021, 3, 3)]), ("2013թմարտը", [(2013, 3, 3)]),
    ("2013 թ. մարտը | 2012թ. մարտինկատմամբ", [(2013, 3, 3), (2012, 3, 3)]),
    ("մարտից", [(None, 3, 3)]), ("2024թ. հունվար-մարտին՝", [(2024, 1, 3)]), ("հունվար- | մարտը", [(None, 1, 3)]),
    # endings printed twice, letters of notes and words glued to the month
    ("2001թ. հունվար-մարտըը 2000թ. հունվար-մարտիի նկատմամբ", [(2001, 1, 3), (2000, 1, 3)]),
    ("2003 թ. հունվար- մարտր◊", [(2003, 1, 3)]), ("2016թ. հունվար-մարտՈ", [(2016, 1, 3)]),
    ("2019թ. հունվար-մարտԱ2", [(2019, 1, 3)]), ("2017թ. մարտը 2016թ. մարտիՈ նկատմամբ", [(2017, 3, 3), (2016, 3, 3)]),
    ("2021թ. մարտՀՀ մարզերի", [(2021, 3, 3)])])
def test_forms_of_march(label, want):
    assert _periods(label) == want


def test_a_surname_keeps_its_label_and_the_period_of_the_table():
    names = ["Գրիգորյան", "Մարտիրոսյան", "Եռամարտ", "Մարտ"]
    obs = [{"row": r, "col": 1, "row_label": f"{r}. {name}", "row_label_inherited": False, "row_group": None,
            "col_label": "2014թ. հունվար-դեկտեմբեր", "value": 100.0 + r, "value_text": str(100 + r)}
           for r, name in enumerate(names, 1)]
    t = {"table_id": 1, "sha256": "x", "table_no": 1, "sheet_name": None, "title": "Նորածինների ազգանունները, 2014թ.",
         "caption": None, "unit": None, "pub_id": 1, "period_end": date(2014, 12, 31), "published_date": date(2015, 1, 31),
         "section": "6200"}
    b = SVBuilder()
    b.section_names = {}
    out = {o.value: o for o in b._table(t, Group(uid=1, section="6200", code="6200.t"), obs, None, None)}
    got = {v: (o.period_start.month, o.period_end.month, getattr(b.dim_values["item"].get(o.dims["item"]), "name_hy", None))
           for v, o in out.items()}
    assert got == {101: (1, 12, "1. Գրիգորյան"), 102: (1, 12, "2. Մարտիրոսյան"), 103: (1, 12, "3. Եռամարտ"),
                   104: (3, 3, None)}  # a month is a period, not an item
