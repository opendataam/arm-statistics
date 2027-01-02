"""The series of observation points keep the numbers of the points: "117 from the surface" is not "131 from the surface"."""
from calendar import monthrange
from datetime import date

import pytest

from armstat.extract.grid import names_points
from armstat.series.bulletin import SVBuilder

HEADER = "Անվանումը | Դիտակետի համարը | Դիտակետը (հատվածքը) | Լուծված թթվածին, մգ/լ"
SURFACE = ["117 մակերևույթից", "119 մակերևույթից", "131 մակերևույթից"]


def _table(i, header=HEADER, rows=SURFACE, title="Սևանա լճի ջրի որակը", **kw):
    """A table of the issue for the month ``i``."""
    end = date(2015, i, monthrange(2015, i)[1])
    return {"table_id": i, "sha256": f"f{i}", "table_no": 1, "sheet_name": None, "title": title, "caption": None, "unit": None,
            "source": "docx", "pub_id": i, "section": "54", "header_text": header, "row_labels": " | ".join(rows),
            "published_date": end, "period_type": "month", "period_start": date(2015, i, 1), "period_end": end, **kw}


def _names(tables, rows):
    """{value: (code of the item, its name)} of the series made of the tables; ``rows``: {table: {label: value}}."""
    b = SVBuilder()
    b.section_names = {}
    groups = b._cluster(tables)
    out = {}
    for t in tables:
        obs = [{"row": r, "col": 3, "row_label": label, "row_label_alt": None, "row_group": None, "row_label_inherited": False,
                "col_label": "Լուծված թթվածին, մգ/լ", "value": v, "value_text": None}
               for r, (label, v) in enumerate(rows[t["table_id"]].items(), 1)]
        for o in b._table(t, groups[t["table_id"]], obs, None, None):
            out[o.value] = (o.dims["item"], b.dim_values["item"][o.dims["item"]].name_hy)
    return out


def test_every_point_has_its_own_series_and_name():
    out = _names([_table(1)], {1: dict(zip(SURFACE, (8.1, 8.2, 8.3), strict=True))})
    assert [out[v][1] for v in (8.1, 8.2, 8.3)] == SURFACE
    assert len({code for code, _ in out.values()}) == 3


def test_a_point_is_the_same_in_every_issue_whatever_points_stand_beside_it():
    """Point 131 was the first row in one issue and the third in another, and had the code of point 117 there."""
    out = _names([_table(1), _table(2)], {1: dict(zip(SURFACE, (8.1, 8.2, 8.3), strict=True)),
                                          2: {"131 մակերևույթից -": 9.3, "117 մակերևույթից -": 9.1}})
    assert out[8.3] == out[9.3] and out[8.1] == out[9.1] and out[8.1] != out[8.3]


def test_an_issue_without_the_header_is_read_as_the_others():
    """Section 540, October 2015: the row with the headers of the numbers was not read as one of the header."""
    out = _names([_table(1), _table(2, header="Լուծված թթվածին, մգ/լ")],
                 {1: dict(zip(SURFACE, (8.1, 8.2, 8.3), strict=True)), 2: {"131 մակերևույթից": 9.3, "119 մակերևույթից": 9.2}})
    assert out[9.3] == out[8.3] and out[9.2] == out[8.2] and len(set(out.values())) == 3


def test_the_code_of_a_classification_is_still_dropped():
    """"10 Food" of one issue is "Food" of another."""
    rows = ["10 Սննդամթերքի արտադրություն", "11 Խմիչքների արտադրություն"]
    kw = {"header": "Արտադրանքի ծավալը, մլն դրամ", "title": "Արդյունաբերական արտադրանքն ըստ տեսակների"}
    out = _names([_table(1, rows=rows, **kw), _table(2, rows=[x[3:] for x in rows], **kw)],
                 {1: dict(zip(rows, (5.1, 5.2), strict=True)), 2: {x[3:]: v for x, v in zip(rows, (6.1, 6.2), strict=True)}})
    assert out[5.1][0] == out[6.1][0] and out[5.2][0] == out[6.2][0] != out[5.1][0]


@pytest.mark.parametrize("header", ["Դիտակետի համարը", "Դիտա-\nկետի հա- մարը", "Դիտակետի համարը քարտեզի վրա", "Դիտակայանի համարը",
                                    "Номер наблюдательного пункта"])
def test_headers_that_name_the_points(header):
    assert names_points(header)


@pytest.mark.parametrize("header", [None, "", "Դիտակետը (հատվածքը)", "Դիտակետերի քանակը", "Դիտակայանների քանակը, միավոր", "Հ/Հ",
                                    "Նմուշների քանակը", "Число наблюдательных пунктов", "Номер"])
def test_headers_that_do_not(header):
    assert not names_points(header)
