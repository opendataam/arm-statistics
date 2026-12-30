"""Territorial reference, name matching, territorial builders and the territory layer."""

from collections import Counter
from datetime import date

import duckdb
import pytest

from armstat.config import SQL_DIR, Paths, get_paths
from armstat.extract.grid import Grid, apply_comma_thousands, make_cell
from armstat.series.build import Dimension, Indicator, Obs, SeriesBuilder, _create_series_view, _write
from armstat.series.phrases import find_periods
from armstat.series.territorial import (
    AgriCensusBuilder,
    MarzesBuilder,
    PopulationCensusBuilder,
    ethnicity_group,
    ethnicity_of,
    norm_col,
    parse_count,
)
from armstat.territories import (
    TerritoryIndex,
    area_of,
    build_territories,
    link_series_db,
    load_territories,
    name_forms,
    parse_label,
)


@pytest.fixture(scope="module")
def idx():
    return TerritoryIndex()


# --------------------------------------------------------------------------- reference

def test_reference_has_all_levels():
    counts = Counter(t.type for t in load_territories())
    assert counts == {"country": 1, "capital": 1, "marz": 10, "yerevan_district": 12, "city": 48, "region": 37,
                      "community": 70}
    assert counts["city"] + counts["capital"] == 49  # Yerevan is a city too


def test_reference_is_consistent(idx):
    terr = load_territories()
    codes = [t.code for t in terr]
    assert len(codes) == len(set(codes))
    for t in terr:
        if t.type == "country":
            continue
        assert t.parent in idx.by_code, t.code
        if t.type == "marz":
            assert t.iso == t.code and t.parent == "AM"
        if t.type == "city":
            assert idx.get(t.community).type == "community" and idx.get(t.community).marz == t.marz, t.code
            if t.region:
                assert idx.get(t.region).type == "region" and idx.get(t.region).marz == t.marz, t.code
    centers = [t for t in terr if t.center]
    assert len(centers) == 10 and len({t.marz for t in centers}) == 10
    # every enlarged community with a city in it is named after one of its cities or is Nairi / Ani
    for t in terr:
        if t.type == "community":
            assert t.code.startswith(t.parent + ".community.")


def test_city_codes_follow_cpi_slugs(idx):
    for slug in ("armavir", "artashat", "ashtarak", "charentsavan", "dilijan", "gavar", "goris", "gyumri",
                 "hrazdan", "ijevan", "kapan", "martuni", "sevan", "talin", "vagharshapat", "vanadzor",
                 "yeghegnadzor"):
        assert sum(1 for t in idx.territories if t.type == "city" and t.code.endswith("." + slug)) == 1, slug


# --------------------------------------------------------------------------- names

@pytest.mark.parametrize("label", [
    "ք. Արտաշատ", "ք.Արտաշատ", "ք.Արտաշատ (մարզկենտրոն)", "Ք. ԱՐՏԱՇԱՏ", "ք. Արտաշատ[1]", "ք. Արտաշատ 2",
    "t.Artashat", "Artashat town (marz centre)", "t.Artashat (marz center)", "Արտաշատ քաղաք",
])
def test_city_spellings(idx, label):
    assert idx.resolve(label) == "AM-AR.city.artashat"


@pytest.mark.parametrize("label, code", [
    ("Ալավերդի համայնք[1]", "AM-LO.community.alaverdi"),
    ("Ալավերդու համայնք", "AM-LO.community.alaverdi"),
    ("Alaverdi community[2]", "AM-LO.community.alaverdi"),
    ("Ամասիաի համայնք (գյուղական բնակավայրեր)", "AM-SH.community.amasia"),
    ("Նոր Հաճընի համայնք", "AM-KT.community.nor-hachn"),
    ("Լերմոնտովոյի համայնք (գյուղական բնակավայրեր)", "AM-LO.community.lermontovo"),
    ("Գավառի համայնք (մարզկենտրոն)", "AM-GR.community.gavar"),
    ("Արագածոտնի մարզ3", "AM-AG"),
    ("ԱՐԱԳԱԾՈՏՆԻ ՄԱՐԶ", "AM-AG"),
    ("Aragatsotn Marz3", "AM-AG"),
    ("Արագածոտն, որից՝", "AM-AG"),
    ("Արագածոտնի", "AM-AG"),
    ("Վայոց ձորի մարզ", "AM-VD"),
    ("Ք. ԵՐԵՎԱՆ", "AM-ER"),
    ("ք. Երևան", "AM-ER"),
    ("c.Yerevan", "AM-ER"),
    ("Հայաստանի Հանրապետություն", "AM"),
    ("ՀՀ", "AM"),
    ("Ընդամենը ՀՀ", "AM"),
    ("Դավիթաշեն", "AM-ER.district.davtashen"),
    ("Մալաթիա-Սեբաստիա", "AM-ER.district.malatia-sebastia"),
    ("Կրասնոսելսկի տարածաշրջան", "AM-GR.region.chambarak"),
    ("Ճամբարակի տարածաշրջան", "AM-GR.region.chambarak"),
    ("Տաուշի տարածաշրջան", "AM-TV.region.tavush"),
    ("Էջմիածնի տարածաշրջան", "AM-AV.region.ejmiatsin"),
    ("Մեղրու տարածաշրջան (Մեղրու", "AM-SU.region.meghri"),
    ("Akhuryan district", "AM-SH.region.akhuryan"),
    ("ք. Էջմիածին", "AM-AV.city.vagharshapat"),
    ("ք. Ւջևան", "AM-TV.city.ijevan"),
    ("ք Մեղրի", "AM-SU.city.meghri"),
])
def test_spellings(idx, label, code):
    assert idx.resolve(label) == code


def test_kind_markers_and_hints(idx):
    assert idx.resolve("Արարատ") == "AM-AR"  # a bare name: the marz first
    assert idx.resolve("Արարատ", hint="city") == "AM-AR.city.ararat"
    assert idx.resolve("Արարատ համայնք") == "AM-AR.community.ararat"
    assert idx.resolve("Արարատի տարածաշրջան") == "AM-AR.region.ararat"
    assert idx.resolve("ք. Արարատ") == "AM-AR.city.ararat"
    assert idx.resolve("Աշտարակ", hint="region") == "AM-AG.region.ashtarak"
    # marz names before the city (bilingual price tables)
    assert idx.resolve("ԱՐԱԳԱԾՈՏՆ Աշտարակ Ashtarak", hint="city") == "AM-AG.city.ashtarak"
    assert idx.resolve("ARAGATSOTN Ապարան Aparan", hint="city") == "AM-AG.city.aparan"
    assert idx.resolve("Արարատ Մասիս", hint="city") == "AM-AR.city.masis"
    assert idx.resolve("Կապան Kapan", hint="city") == "AM-SU.city.kapan"
    assert idx.resolve("Վաղարշապատ Vagharshapat ք.Վաղարշապատ t.Vagharshapat", hint="city") == \
        "AM-AV.city.vagharshapat"
    # not territories of the reference
    assert idx.resolve("գ. Ոսկեհատ") is None
    assert idx.resolve("Դիլիջան-գյուղեր (նախկինում՝ քաղխորհրդին ենթակա) [1]") is None
    assert idx.resolve("Կենտրոն 1 գոտի") is None
    assert idx.resolve("գյուղական բնակավայրեր") is None
    assert idx.resolve("") is None


@pytest.mark.parametrize("label", [
    # water monitoring rows: river, post number, distance from a town, chemical
    "Արաքս 30 ք.Ագարակից 2.5 կմ հարավ-արևելք 10 Նատրիում",
    "Արաքս 29 ք.Ագարակից 2 կմ հարավ - 5.2 41.0 0.240 201.4 462.1 55.3",
    "Փամբակ 4 ք.Վանաձորից 4.5 կմ ներքև",
    "Ախուրյան 34 ք.Գյումրիից 5 կմ ներքև 7 ամոնիում իոն",
    "Եղեգիս 89 ք.Մեղրիից 0.5 կմ վերև -",
    "Վեդի 82 ք.Արարատից 2 կմ ներքև 1 երկաթ",
    "Հրազդան 55 ք.Երևանից 9 կմ ներքև, Դարբնիկ գյուղի մոտ",
    # bare names of communities: rivers, reservoirs, stations, villages, pre-reform regions
    "Արաքս", "Փամբակ", "Ախուրյան", "Ախուրյանի", "Անի", "15 Անի", "Գառնի", "Տաթև", "Եղեգիս",
    "Վայոց ձոր Արենի",  # the weather station of Areni under its marz
    # two cells run together, headings
    "Թալին 103 727 ք. Գյումրի", "ՀՀ մարզեր և ք.Երևան",
])
def test_rows_that_only_start_with_a_name(idx, label):
    assert idx.resolve(label) is None


def test_communities_need_their_marker(idx):
    assert idx.resolve("Արաքս համայնք") == "AM-AV.community.araks"
    assert idx.resolve("Փամբակի համայնք") == "AM-LO.community.pambak"
    assert idx.resolve("Ախուրյանի համայնք") == "AM-SH.community.akhuryan"
    assert idx.resolve("Ախուրյան", hint="community") == "AM-SH.community.akhuryan"
    assert idx.resolve("Ախուրյան", hint="region") == "AM-SH.region.akhuryan"
    assert idx.resolve("Ախուրյանի տարածաշրջան") == "AM-SH.region.akhuryan"
    assert idx.resolve("Ջերմուկ") == "AM-VD.city.jermuk"  # the city before the community, as before
    assert idx.resolve("Ջերմուկի համայնք") == "AM-VD.community.jermuk"


def test_the_whole_label_after_stripping(idx):
    assert idx.resolve("այդ թվում՝ ք. Երևան") == "AM-ER"
    assert idx.resolve("այդ թվում` Արագածոտն") == "AM-AG"
    assert idx.resolve("♦Արագածոտնի մարզ - 50") == "AM-AG"
    assert idx.resolve("1 2 9 Արագածոտն") == "AM-AG"
    assert idx.resolve("ù . Երևան") == "AM-ER"  # "ք." of a mis-decoded font: a second script
    assert idx.resolve("Վաղարշապատ ք.Վաղարշապատ") == "AM-AV.city.vagharshapat"  # both parts agree


def test_place_names_are_not_months():
    # "Մարտունի" starts like "մարտ" (March), "Նոյեմբերյան" like "նոյեմբեր" (November)
    for label in ("ք. Մարտունի", "Մարտունու համայնք", "Նոյեմբերյանի տարածաշրջան", "ք. Նոյեմբերյան", "Մայիսյան",
                  "Мартуни"):
        assert find_periods(label) == [], label
    assert [(p.m1, p.m2) for p in find_periods("մարտին")] == [(3, 3)]
    assert [(p.m1, p.m2) for p in find_periods("հունվար-նոյեմբեր")] == [(1, 11)]
    assert [(p.year, p.m1) for p in find_periods("марта 2024")] == [(2024, 3)]


def test_parse_label():
    p = parse_label("Ալագյազի համայնք (գյուղական բնակավայրեր)")
    assert (p.kind, p.key, p.rural) == ("community", "ալագյազի", True)
    assert parse_label("t.Chambarak district").kind == "region"  # the suffix wins over "t."
    assert parse_label("գ. Ոսկեհատ").kind == "village"
    assert "Ամասիայի" in name_forms("Ամասիա") and "Ալավերդու" in name_forms("Ալավերդի")
    assert "Վայոց ձորի" in name_forms("Վայոց ձոր")


@pytest.mark.parametrize("label, area", [
    ("քաղաքային", "urban"), ("այդ թվում քաղաք", "urban"), ("of which urban", "urban"), ("քաղաքային urban", "urban"),
    ("գյու-ղական", "rural"), ("այդ թվում գյուղ", "rural"), ("գյուղական rural", "rural"), ("rural settlements", "rural"),
    ("գ) գյուղական համայնքներ1 միավոր", "rural"), ("բ) քաղաքներ", "urban"), ("ընդամենը total", "total"),
    ("քաղաք #2", None), ("Արտահանում", None), (None, None),
])
def test_area_of(label, area):
    assert area_of(label) == area


def test_norm_col():
    assert norm_col("Գազի ... կմ | տարե- | վերջին") == "Գազի ... կմ տարեվերջին"
    assert norm_col("Տարեվերջին | քաղա- քային") == "Տարեվերջին քաղաքային"


# --------------------------------------------------------------------------- builders

def _cells(rows: list[tuple[str, list[float]]], cols: list[str], first_row: int = 7) -> list[dict]:
    out = []
    for i, (label, values) in enumerate(rows):
        for j, v in enumerate(values):
            out.append({"table_id": 1, "row": first_row + i, "col": j + 1, "row_label": label, "row_label_alt": None,
                        "row_group": None, "row_label_inherited": False, "col_label": cols[j], "value": v,
                        "value_text": str(v)})
    return out


def test_census_table():
    b = PopulationCensusBuilder()
    cols = ["Մշտական բնակչություն | Ընդամենը | 2022թ.", "Մշտական բնակչություն | Տղամարդ | 2022թ.",
            "(մարդ) | Մշտական բնակչություն | Կին | 2022թ."]
    rows = [("ՀՀ", [2932731, 1384481, 1548250]), ("քաղաք", [1871913, 852332, 1019581]),
            ("գյուղ", [1060818, 532149, 528669]), ("ք. Երևան", [1086677, 487141, 599536]),
            ("Աջափնյակ", [111508, 49145, 62363]), ("Արագածոտնի մարզ3", [128941, 63000, 65941]),
            ("քաղաք", [25393, 12000, 13393]), ("գյուղ", [103548, 51000, 52548]),
            ("Աշտարակի համայնք", [62000, 30000, 32000]), ("ք. Աշտարակ (մարզկենտրոն)", [15686, 7500, 8186]),
            ("գյուղական բնակավայրեր", [46314, 22500, 23814]),
            ("Ալագյազի համայնք (գյուղական բնակավայրեր)", [3465, 1700, 1765]),
            ("Արմավիրի մարզ", [253493, 1, 2]), ("Վաղարշապատի համայնք", [47446, 1, 2]),
            ("ք. Էջմիածին", [44837, 1, 2]), ("գ. Ոսկեհատ", [2609, 1, 2])]
    t = {"indicator": "population_permanent", "pub_id": 2623, "sha256": "x", "sheet_name": "nor", "table_no": 1}
    obs = list(b._table(t, _cells(rows, cols)))
    got = {(o.dims["territory"], o.dims["area"], o.dims["sex"]): o.value for o in obs}
    assert all(o.period_start == o.period_end == date(2022, 10, 13) for o in obs)
    assert got[("AM", "total", "total")] == 2932731
    assert got[("AM", "urban", "male")] == 852332
    assert got[("AM-ER.district.ajapnyak", "total", "female")] == 62363
    assert got[("AM-AG", "rural", "total")] == 103548
    assert got[("AM-AG.community.ashtarak", "rural", "total")] == 46314
    assert got[("AM-AG.city.ashtarak", "total", "total")] == 15686
    assert got[("AM-AG.community.alagyaz", "total", "total")] == got[("AM-AG.community.alagyaz", "rural", "total")]
    assert got[("AM-AV.community.vagharshapat", "rural", "total")] == 2609  # the only village of the community
    assert ("AM-AG.city.ashtarak", "rural", "total") not in got


# --------------------------------------------------------------------------- census: ethnicity

@pytest.mark.parametrize("label,code", [
    ("Հայ", "armenian"), ("հայեր", "armenian"), ("եզդի- ներ", "yezidi"), ("Եզդի Yezidi Eзиды", "yezidi"),
    ("Асси- рийцы", "assyrian"), ("Украин- цы", "ukrainian"), ("ուկրաի- նացիներ", "ukrainian"),
    ("հույ- ներ", "greek"), ("Քուրդ Kurd Курды", "kurdish"), ("քրդեր", "kurdish"), ("Другие", "other"),
    ("Այլ Other Другие", "other"), ("Հրաժարվել են պատասխանել Refused to answer Отказались ответить", "refused"),
    ("Հայերեն", None), ("Армянский", None), ("ՀՀ", None), ("Ընդամենը", None), ("Տղամարդ", None),
])
def test_ethnicity_of(label, code):
    assert ethnicity_of(label) == code


def test_ethnicity_groups_and_counts():
    assert ethnicity_group("Տղամարդ Men Мужчины") == ("sex", "male")
    assert ethnicity_group("Կին") == ("sex", "female")
    assert ethnicity_group("Ք ա ղ ա ք U r b a n Город") == ("area", "urban")
    assert ethnicity_group("Գ յ ու ղ") == ("area", "rural")
    assert ethnicity_group("Հայ") is None
    assert parse_count({"text": "3,018,854", "number": 3018854.0}) == 3018854
    assert parse_count({"text": "2 932 731", "number": 2932731.0}) == 2932731
    assert parse_count({"text": "38,9", "number": 38.9}) is None  # not a count
    assert parse_count({"text": "...", "number": None}) is None


def _grid(rows: list[list], spans: dict | None = None) -> list[dict]:
    """Cells of a table given as rows of texts (None: no cell), with the numbers the extraction
    stores ("3,018,854" and "387,501" as thousands); spans: {(row, col): col_span}."""
    g = Grid(source="pdf")
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            if text is not None:
                g.cells.append(make_cell(r, c, text, text, col_span=(spans or {}).get((r, c), 1)))
    apply_comma_thousands(g)
    return [{"row": c.row, "col": c.col, "row_span": c.row_span, "col_span": c.col_span, "text": c.text,
             "number": c.number} for c in g.cells]


def _eth_table(**kw) -> dict:
    t = {"title": "", "pub_id": 1, "sha256": "x", "sheet_name": None, "table_no": 1, "format": "docx",
         "text_script": "hy", "pub_title_hy": "", "pub_title_en": "", "published_date": date(2024, 12, 17)}
    t.update(kw)
    return t


def test_ethnicity_by_marz_in_columns():
    """A handbook table without the census year: ethnicities in the rows, the marzes in the columns."""
    b = PopulationCensusBuilder()
    cells = _grid([["Ազգային կազմը", "ՀՀ RA", "այդ թվում՝ ըստ ք.Երևանի/մարզերի", None, "Ethnicity"],
                   [None, None, "ք. Երևան c.Yerevan", "Արագա-ծոտն/ Aragatsotn", None],
                   ["Ընդամենը ՀՀ", "2 932 731", "1 086 677", "128 941", "Total RA"],
                   ["Հայ", "2 875 697", "1 070 090", "120 878", "Armenian"],
                   ["Եզդի", "31 079", "4 078", "5 723", "Yezidi"],
                   ["Ռուս", "14 076", "8 712", "82", "Russian"],
                   ["Ասորի", "2 755", "162", "6", "Assyrian"]], spans={(0, 2): 2})
    got = {(o.dims["territory"], o.dims["ethnicity"]): o.value for o in b._ethnicity_table(_eth_table(), cells, {})}
    assert got[("AM", "total")] == 2932731
    assert got[("AM-ER", "yezidi")] == 4078
    assert got[("AM-AG", "russian")] == 82
    o = next(b._ethnicity_table(_eth_table(), cells, {}))
    assert o.period_end == date(2022, 10, 13)  # the last census before the 2024 handbook
    assert o.dims["area"] == o.dims["sex"] == "total"


def test_ethnicity_by_marz_in_rows():
    """The 2001 annex: ethnicities in the columns, the marzes in the rows."""
    b = PopulationCensusBuilder()
    cells = _grid([["Մարզերը", "Ընդա- մենը", "այդ թվում` ըստ ազգությունների", None, None, None],
                   [None, None, "հայեր", "ասորի- ներ", "եզդի- ներ", "հույ- ներ"],
                   ["Հայաստանի Հանրապե- տություն", "3213011", "3145354", "3409", "40620", "1176"],
                   ["ք.Երևան", "1103488", "1088389", "239", "4733", "308"],
                   ["Արագածոտն", "138301", "130678", "6", "6405", "3"],
                   ["Վայոց ձոր", "55997", "55877", "4", "0", "..."]], spans={(0, 2): 4})
    t = _eth_table(title="Հավելված 2 ... ըստ ազգությունների (ՀՀ 2001թ. մարդահամարի արդյունքներով)", format="pdf")
    got = {(o.dims["territory"], o.dims["ethnicity"]): o.value for o in b._ethnicity_table(t, cells, {})}
    assert got[("AM", "total")] == 3213011
    assert got[("AM-AG", "yezidi")] == 6405
    assert got[("AM-VD", "yezidi")] == 0
    assert ("AM-VD", "greek") not in got  # "..."
    assert next(b._ethnicity_table(t, cells, {})).period_end == date(2001, 10, 10)


def test_ethnicity_census_volume_pages():
    """Table 5.1 of the 2011 volume, one page per group: "3,018,854"; the age groups say it is the whole
    population; a page of men under the urban page is urban men."""
    b = PopulationCensusBuilder()
    head = [["Ազգությունը , սեռը", "Ընդամենը Total Всего", "Տ ա ր ի ք ը Age Возраст", None],
            [None, None, "0 - 9 10 - 19", None]]
    t = _eth_table(pub_title_en="THE RESULTS OF 2011 POPULATION CENSUS OF THE REPUBLIC OF ARMENIA", format="pdf",
                   text_script="mixed")
    state: dict = {}
    pages = [
        head + [["ՀՀ RA РА", "3,018,854", "387,501", "411,712"], ["Հայ Armenian Армяне", "2,961,801", "1", "2"],
                ["Եզդի Yezidi Eзиды", "35,308", "1", "2"], ["Ռուս Russian Русские", "11,911", "1", "2"],
                ["Ասորի Assyrian Ассирийцы", "2,769", "1", "2"]],
        head + [["Ք ա ղ ա ք U r b a n Город", "1,911,287", "1", "2"], ["Հայ Armenian Армяне", "1,892,991", "1", "2"],
                ["Եզդի Yezidi Eзиды", "5,443", "1", "2"], ["Ռուս Russian Русские", "8,095", "1", "2"],
                ["Ասորի Assyrian Ассирийцы", "481", "1", "2"]],
        head + [["Տղամարդ Men Мужчины", "895,372", "1", "2"], ["Հայ Armenian Армяне", "888,485", "1", "2"],
                ["Եզդի Yezidi Eзиды", "2,641", "1", "2"], ["Ռուս Russian Русские", "2,378", "1", "2"],
                ["Ասորի Assyrian Ассирийцы", "214", "1", "2"]],
    ]
    got = {}
    for page in pages:
        for o in b._ethnicity_table(t, _grid(page, spans={(0, 2): 2, (1, 2): 2}), state):
            got[(o.dims["area"], o.dims["sex"], o.dims["ethnicity"])] = o.value
            assert o.dims["territory"] == "AM" and o.period_end == date(2011, 10, 12)
    assert got[("total", "total", "total")] == 3018854
    assert got[("total", "total", "armenian")] == 2961801
    assert got[("urban", "total", "yezidi")] == 5443
    assert got[("urban", "male", "assyrian")] == 214
    assert len(got) == 15  # the age columns are not read


def test_ethnicity_marz_volume():
    """Table 5.1 of a marz volume (census section): the total column is the marz named in the title."""
    b = PopulationCensusBuilder()
    cells = _grid([["Ազգությունը, սեռը (քաղաք, գյուղ)", "Ընդամենը", "Տարիքը", None],
                   [None, None, "0 - 9", "10 - 19"],
                   ["Լոռու մարզ", "235537", "1", "2"], ["Հայ", "231000", "1", "2"], ["Եզդի", "800", "1", "2"],
                   ["Ռուս", "2500", "1", "2"], ["Հույն", "137", "1", "2"], ["Այլ", "1100", "1", "2"],
                   ["Ք ա ղ ա ք", "120000", "1", "2"], ["Հայ", "117000", "1", "2"], ["Եզդի", "300", "1", "2"],
                   ["Ռուս", "1900", "1", "2"], ["Հույն", "100", "1", "2"], ["Այլ", "700", "1", "2"],
                   ["Գյուղական / Rural / Сельское", "115537", "1", "2"], ["Հայեր / Armenians / Армяне", "114000", "1", "2"]],
                  spans={(0, 2): 2})
    t = _eth_table(pub_title_hy="ՀՀ Լոռու մարզի ցուցանիշները", pub_title_en="Figures of marz of Lori, census 2022",
                   format="xlsx")
    got = {(o.dims["territory"], o.dims["area"], o.dims["ethnicity"]): o.value
           for o in b._ethnicity_table(t, cells, {})}
    assert got[("AM-LO", "total", "total")] == 235537
    assert got[("AM-LO", "urban", "yezidi")] == 300
    assert got[("AM-LO", "rural", "total")] == 115537
    assert got[("AM-LO", "rural", "armenian")] == 114000
    assert {k[0] for k in got} == {"AM-LO"}


def test_ethnicity_page_without_header():
    """A stream PDF page: the header went into the title, "Հրաժարվել են | պատասխանել" is wrapped over
    two rows, "Այլ ազգություն"; the first column is the total as the sum of the age groups."""
    b = PopulationCensusBuilder()
    cells = _grid([["Ընդամենը", "235,537", "30,080", "205,457"], ["Հայ", "231,066", "29,553", "201,513"],
                   ["Ռուս", "3,152", "389", "2,763"], ["Այլ ազգություն", "1,307", "136", "1,171"],
                   ["Հրաժարվել են", None, None, None], ["պատասխանել", "12", "2", "10"],
                   ["Ք ա ղ ա ք", "137,784", "17,587", "120,197"], ["Հայ", "136,129", "17,433", "118,696"],
                   ["Ռուս", "1,655", "154", "1,501"]])
    t = _eth_table(title="Տ ա ր ի ք ը Ազգությունը , սեռը Ընդամենը (քաղաք, գյուղ) 0 - 9 10 - 19",
                   pub_title_en="Figures of marz of Lori, census 2011", format="pdf")
    got = {(o.dims["area"], o.dims["ethnicity"]): o.value for o in b._ethnicity_table(t, cells, {})}
    assert got[("total", "total")] == 235537
    assert got[("total", "other")] == 1307
    assert got[("total", "refused")] == 12
    assert got[("urban", "russian")] == 1655
    assert len(got) == 8  # the age columns are not read


class _EthCtx:
    def __init__(self, tables: dict[str, list[dict]], cells: dict[int, list[dict]]):
        self._tables, self._cells = tables, cells

    def tables(self, extra_where: str = "true", series_code: str | None = None) -> list[dict]:
        return self._tables.get(series_code, [])

    def staging_cells(self, tables: list[dict]) -> list[dict]:
        return [{**c, "table_id": t["table_id"]} for t in tables for c in self._cells[t["table_id"]]]


def test_ethnicity_groups_must_add_up():
    """A group whose ethnicities do not add up to its total (a row lost) is dropped, the others stay."""
    b = PopulationCensusBuilder()
    cells = _grid([["Ազգությունը", "Ընդամենը", "0 - 9", "10 +"],
                   ["Ընդամենը", "1000", "100", "900"], ["Հայ", "950", "95", "855"], ["Եզդի", "30", "3", "27"],
                   ["Ռուս", "15", "1", "14"], ["Այլ", "5", "1", "4"],
                   ["Տղամարդ", "500", "50", "450"], ["Հայ", "470", "47", "423"], ["Ռուս", "10", "1", "9"]])
    t = _eth_table(table_id=7, pub_title_en="Figures of marz of Lori, census 2022", format="xlsx")
    obs = list(b._ethnicity(_EthCtx({"population_census_marz": [t]}, {7: cells})))
    got = {(o.dims["sex"], o.dims["ethnicity"]): o.value for o in obs}
    assert got[("total", "yezidi")] == 30
    assert not any(sex == "male" for sex, _e in got)  # 470 + 10 <> 500
    assert b.stats["ethnicity_groups_not_adding_up"] == 1


def test_ethnicity_table_of_a_part_of_the_population_is_skipped():
    b = PopulationCensusBuilder()
    cells = _grid([["Ազգությունը", "Ընդամենը", "Ամուսնացած", "Այրի"],
                   ["ՀՀ", "2400000", "1300000", "200000"], ["Հայ", "2350000", "1270000", "190000"],
                   ["Եզդի", "25000", "15000", "2000"], ["Ռուս", "12000", "7000", "3000"], ["Ասորի", "2000", "1000", "100"]])
    t = _eth_table(title="ՀՀ 15 և բարձր տարիքի մշտական բնակչությունն ըստ ազգության և ամուսնական կարգավիճակի")
    assert list(b._ethnicity_table(t, cells, {})) == []
    assert b.stats["ethnicity_tables_not_whole_population"] == 1


def _rule_table(title: str, **kw) -> dict:
    t = {"eff_title": title, "part": None, "pub_id": 2696, "sha256": "x", "sheet_name": "Sheet4", "table_no": 4,
         "unit": None, "period_end": date(2024, 12, 31), "published_date": date(2024, 11, 20)}
    t.update(kw)
    return t


def test_rule_builder_gas_columns_in_blocks():
    b = MarzesBuilder()
    # 2015-2016 editions: both subjects in the title only, the columns in two blocks
    title = ("ԳԱԶԻ ՓՈՂՈՑԱՅԻՆ ՑԱՆՑԻ ՄԻԱԳԻԾ ԵՐԿԱՐՈՒԹՅՈՒՆԸ ԵՎ ԳԱԶԱՖԻԿԱՑՎԱԾ ԲՆԱԿԱՐԱՆՆԵՐԻ ԵՎ ԲՆԱԿԵԼԻ ՏՆԵՐԻ ՔԱՆԱԿՆ "
             "ԸՍՏ ՔԱՂԱՔՆԵՐԻ, 2015 թվականին")
    cols = ["տարե- սկզբին at the beginning of the year", "գործարկ-վել է հաշվետու տարում is gasified",
            "տարե- վերջին at the end of the year", "տարե- սկզբին at the beginning of the year",
            "գործարկվել է հաշվետու տարում is gasified", "տարե- վերջին at the end of the year"]
    rows = [("ք.Աշտարակ t.Ashtarak", [98.03, 0.3, 98.33, 5231, 66, 5297]),
            ("ք.Երևան Yerevan city", [1633.99, 9.78, 1643.77, 262868, 4763, 267631])]
    got = {(o.indicator, o.dims["territory"]): (o.value, o.period_type, o.period_end)
           for o, _scaled in b._table(_rule_table(title), _cells(rows, cols))}
    assert got[("gas_network_km", "AM-AG.city.ashtarak")] == (98.33, "date", date(2015, 12, 31))
    assert got[("gasified_dwellings", "AM-AG.city.ashtarak")][0] == 5297
    assert got[("gasified_dwellings_new", "AM-ER")] == (4763, "year", date(2015, 12, 31))
    assert got[("gas_network_new_km", "AM-ER")][0] == 9.78


def test_rule_builder_population_in_thousands():
    b = MarzesBuilder()
    cols = ["Քաղաքի կարգավիճակ ստանալու տարեթիվը", "Հեռավորությունը մինչև Երևան, կմ",
            "Մշտական բնակչության թվաքանակը, 1 000 մարդ | 2023 *", "Մշտական բնակչության թվաքանակը, 1 000 մարդ | 2024"]
    rows = [("Երևան Yerevan", [None, None, 1088.6, 1106.3]), ("Արմավիր Armavir", [1947, 44, 27.5, 28.7]),
            ("Էջմիածին Echmiadzin", [None, 20, 46.4, 46.9])]
    out = list(b._table(_rule_table("ՔԱՂԱՔՆԵՐԸ հունվարի 1-ի դրությամբ"), _cells(rows, cols)))
    got = {(o.dims["territory"], o.period_end): o.value for o, _ in out}
    assert got == {("AM-ER", date(2023, 1, 1)): 1088600, ("AM-ER", date(2024, 1, 1)): 1106300,
                   ("AM-AV.city.armavir", date(2023, 1, 1)): 27500, ("AM-AV.city.armavir", date(2024, 1, 1)): 28700,
                   ("AM-AV.city.vagharshapat", date(2023, 1, 1)): 46400,
                   ("AM-AV.city.vagharshapat", date(2024, 1, 1)): 46900}
    assert all(scaled for _o, scaled in out)
    assert {o.value_text for o, _ in out} >= {"27.5", "1106.3"}  # as published


def test_rule_builder_marz_rows_and_rural_rows():
    from armstat.series.territorial import HousingBuilder

    b = HousingBuilder()
    title = ("Բազմաբնակարան շենքերի բնակարանների քանակն և ընդհանուր մակերեսն ըստ ՀՀ մարզերի և Երևան քաղաքի "
             "տարեվերջին, 2021թ.")
    cols = ["Բնակարանների քանակը, միավոր | ընդամենը", "Բնակարանների քանակը, միավոր | որից՝ քաղաքներում"]
    rows = [("Արարատ", [15555, 13675]), ("ք.Արտաշատ", [5146, 5146]), ("ք.Արարատ", [3758, 3758]),
            ("գյուղեր", [1880, None])]
    got = {(o.dims["territory"], o.dims["area"]): o.value
           for o, _ in b._table(_rule_table(title, period_end=date(2021, 12, 31)), _cells(rows, cols))
           if o.indicator == "multiapartment_dwellings"}
    assert got == {("AM-AR", "total"): 15555, ("AM-AR", "urban"): 13675, ("AM-AR", "rural"): 1880,
                   ("AM-AR.city.artashat", "total"): 5146, ("AM-AR.city.ararat", "total"): 3758}


# --------------------------------------------------------------------------- territory layer

class _GenericPopulation(SeriesBuilder):
    code = "population"
    dimensions = (Dimension("item", "Row"), Dimension("variable", "Column"), Dimension("unit", "Unit"))
    indicators = (Indicator("value", "Value", dimensions=("item", "variable", "unit")),)


class _Census(SeriesBuilder):
    code = "population_census"
    dimensions = (Dimension("territory", "Territory"), Dimension("area", "Area"), Dimension("sex", "Sex"))
    indicators = (Indicator("population_permanent", "Permanent population", unit="persons",
                            dimensions=("territory", "area", "sex")),)


def _series_db(path, builder: SeriesBuilder, obs: list[Obs]) -> None:
    con = duckdb.connect(str(path))
    con.execute((SQL_DIR / "series_schema.sql").read_text(encoding="utf-8"))
    releases = [{"pub_id": p, "published_date": date(2025, 2, 1), "period_label": None, "period_start": None,
                 "period_end": None, "title_hy": None, "title_en": None, "url_en": None}
                for p in sorted({o.pub_id for o in obs})]
    _write(con, builder, releases, obs)
    _create_series_view(con, builder)
    link_series_db(con)
    con.close()


def test_population_of_a_community_from_all_sources(tmp_path):
    (tmp_path / "series").mkdir()
    gen = _GenericPopulation()
    for code, label in (("i1", "ք.Արտաշատ (մարզկենտրոն)"), ("i2", "ք. Արտաշատ"), ("i3", "Արտաշատ համայնք"),
                        ("i4", "Ալավերդի համայնք[1]"), ("i5", "Արտահանում"), ("i6", "Արտաշատի համայնք")):
        gen.add_dim_value("item", code, name_hy=label)
    for code, label in (("v0", "ընդամենը"), ("v1", "քաղաքային"), ("v2", "գյու-ղական"), ("v3", "քաղաք #2")):
        gen.add_dim_value("variable", code, name_hy=label)
    d = date(2025, 1, 1)
    gen_obs = [
        Obs("value", {"item": "i3", "variable": "-", "unit": "th_persons"}, "date", d, d, 100.4, 2732),
        Obs("value", {"item": "i3", "variable": "v1", "unit": "th_persons"}, "date", d, d, 25.1, 2732),
        Obs("value", {"item": "i3", "variable": "v2", "unit": "th_persons"}, "date", d, d, 75.3, 2732),
        Obs("value", {"item": "i3", "variable": "v3", "unit": "th_persons"}, "date", d, d, 1.0, 2732),
        Obs("value", {"item": "i1", "variable": "-", "unit": "th_persons"}, "date", d, d, 25.1, 2732),
        Obs("value", {"item": "i2", "variable": "-", "unit": "persons"}, "date", date(2025, 4, 1),
            date(2025, 4, 1), 25.2, 2750),  # an issue labelled "persons": still thousands
        Obs("value", {"item": "i5", "variable": "-", "unit": "th_persons"}, "date", d, d, 7.0, 2732),
        # the same date on the old census base in the same release; the next date decides
        Obs("value", {"item": "i6", "variable": "-", "unit": "th_persons"}, "date", d, d, 130.0, 2732),
        Obs("value", {"item": "i3", "variable": "-", "unit": "th_persons"}, "date", date(2025, 4, 1),
            date(2025, 4, 1), 100.6, 2750),
    ]
    _series_db(tmp_path / "series" / "population.duckdb", gen, gen_obs)
    census = _Census()
    c = date(2022, 10, 13)
    census_obs = [Obs("population_permanent", {"territory": "AM-AR.community.artashat", "area": a, "sex": "total"},
                      "date", c, c, v, 2623) for a, v in (("total", 100393), ("rural", 75327))]
    census_obs.append(Obs("population_permanent", {"territory": "AM-AR.city.artashat", "area": "total",
                                                    "sex": "total"}, "date", c, c, 25066, 2623))
    for o in census_obs:
        census.add_dim_value("territory", o.dims["territory"])
    _series_db(tmp_path / "series" / "population_census.duckdb", census, census_obs)

    # the series database itself: territory_code x period x value
    con = duckdb.connect(str(tmp_path / "series" / "population.duckdb"), read_only=True)
    links = dict(con.execute("SELECT value_code, territory_code FROM territory_map "
                             "WHERE dimension_code = 'item'").fetchall())
    assert links == {"i1": "AM-AR.city.artashat", "i2": "AM-AR.city.artashat", "i3": "AM-AR.community.artashat",
                     "i4": "AM-LO.community.alaverdi", "i6": "AM-AR.community.artashat"}
    rows = con.execute("""SELECT area, value FROM v_territory_values
                          WHERE territory_code = 'AM-AR.community.artashat' ORDER BY value""").fetchall()
    assert rows == [(None, 1.0), ("urban", 25.1), ("rural", 75.3), ("total", 100.4), ("total", 100.6),
                    ("total", 130.0)]
    con.close()

    stats = build_territories(Paths(tmp_path), link=False)
    assert stats["rows.territories"] == "179"
    con = duckdb.connect(str(tmp_path / "territories.duckdb"), read_only=True)
    got = con.execute("""SELECT source, area, date, value FROM v_population
                         WHERE territory_code = 'AM-AR.community.artashat' ORDER BY date, source, area""").fetchall()
    assert got == [("population_census", "rural", c, 75327.0), ("population_census", "total", c, 100393.0),
                   ("population", "rural", d, 75300.0), ("population", "total", d, 100400.0),
                   ("population", "urban", d, 25100.0), ("population", "total", date(2025, 4, 1), 100600.0)]
    base = con.execute("""SELECT source, census_base, n_values FROM v_population
                          WHERE territory_code = 'AM-AR.community.artashat' AND area = 'total'
                          AND date IN (?, ?) ORDER BY date""", [c, d]).fetchall()
    assert base == [("population_census", 2022, 1), ("population", 2022, 2)]
    city = con.execute("""SELECT source, date, value FROM v_population
                          WHERE territory_code = 'AM-AR.city.artashat' ORDER BY date""").fetchall()
    assert city == [("population_census", c, 25066.0), ("population", d, 25100.0),
                    ("population", date(2025, 4, 1), 25200.0)]
    assert con.execute("SELECT community_code FROM territories WHERE territory_code = 'AM-AR.city.artashat'"
                       ).fetchone()[0] == "AM-AR.community.artashat"
    con.close()


def test_bulletin_rows_linked_to_communities(tmp_path):
    gen = _GenericPopulation()
    labels = {"r1": "Արաքս 30 ք.Ագարակից 2.5 կմ հարավ-արևելք 10 Նատրիում", "r2": "Փամբակ 4 ք.Վանաձորից 4.5 կմ ներքև",
              "r3": "Ախուրյան", "r4": "Աշտարակի համայնք", "r5": "Փամբակ համայնք", "r6": "ք.Աշտարակ"}
    for code, label in labels.items():
        gen.add_dim_value("item", code, name_hy=label)
    old, new = date(2013, 6, 30), date(2025, 1, 1)
    obs = [Obs("value", {"item": code, "variable": "-", "unit": "-"}, "date", d, d, 1.0, 1462)
           for code, d in (("r1", new), ("r2", new), ("r3", new), ("r4", old), ("r5", new), ("r6", old))]
    _series_db(tmp_path / "sv.duckdb", gen, obs)
    con = duckdb.connect(str(tmp_path / "sv.duckdb"), read_only=True)
    links = dict(con.execute("SELECT value_code, territory_code FROM territory_map WHERE dimension_code = 'item'"
                             ).fetchall())
    con.close()
    # rivers and a bare name: nothing; the 2011 census in a 2013 issue: a pre-reform community
    assert links == {"r5": "AM-LO.community.pambak", "r6": "AM-AG.city.ashtarak"}


def _table_11(*rows: list, title: str = "RA Agricultural Census 2024 SECTION XI Table 11 Number of holdings") -> tuple[dict, list[dict]]:
    head = [["RA Agricultural Census 2024"], [None, "Without legal status", None, None, None, "With legal status"],
            [None, "Holdings, total1", "processing industry", "trade", "agrotourism", "Holdings engaged in agrotourism"],
            ["A", "1", "2", "3", "4", "5"]]
    return _eth_table(title=title, sheet_name="2024", format="xlsx", file_name="11.xlsx"), _grid([*head, *rows])


def test_agricultural_census_rows_are_parts_of_the_volume():
    """The first row is the volume's territory; "Armavir" below the marz of Armavir is the community."""
    b = AgriCensusBuilder()
    t, cells = _table_11(["Armavir marz, total", "82", "6", "74", "13", "1"], ["of which by communities:"],
                         ["Armavir", "60", "4", "56", "9", "1"], ["Araqs", "22", "2", "18", "4.0000000000000001", "-"],
                         ["1 This indicator refers to holdings that were engaged in two or more activities"])
    got = {(o.dims["territory"], o.dims["activity"], o.dims["status"]): o.value for o in b._table(t, cells)}
    assert len(got) == 3 * 5
    assert got["AM-AV", "agritourism", "individual"] == 13
    assert got["AM-AV.community.armavir", "agritourism", "individual"] == 9
    assert got["AM-AV.community.araks", "agritourism", "individual"] == 4  # another spelling of the source
    assert got["AM-AV.community.araks", "agritourism", "legal"] == 0  # a dash
    assert b.stats["sums_checked"] == 5 and "sums_that_differ" not in b.stats


def test_agricultural_census_counts_parts_that_do_not_add_up():
    b = AgriCensusBuilder()
    t, cells = _table_11(["c.Yerevan, total", "5", "1", "4", "2", "-"], ["Avan", "2", "1", "1", "-", "-"], ["Kentron", "3", "-", "3", "1", "-"])
    codes = {o.dims["territory"] for o in b._table(t, cells)}
    assert codes == {"AM-ER", "AM-ER.district.avan", "AM-ER.district.kentron"}
    assert b.stats["sums_that_differ"] == 1  # 2 holdings with agritourism, 1 in the districts


# --------------------------------------------------------------------------- built databases

PATHS = get_paths()
AGRI_CENSUS_DB = PATHS.series_dbs / "agri_census_2024.duckdb"
TERR_DB = PATHS.data / "territories.duckdb"
CENSUS_DB = PATHS.series_dbs / "population_census.duckdb"


@pytest.mark.skipif(not AGRI_CENSUS_DB.exists(), reason="data/series/agri_census_2024.duckdb not built")
def test_built_agricultural_census_adds_up():
    con = duckdb.connect(str(AGRI_CENSUS_DB), read_only=True)
    try:
        v = dict(con.execute("""SELECT territory, value FROM v_series
                                WHERE activity = 'agritourism' AND status = 'individual'""").fetchall())
        assert (v["AM"], v["AM-GR.community.martuni"], v["AM-AR.community.vedi"], v["AM-SH.community.ani"]) == (965, 102, 90, 79)
        assert sum(1 for code in v if ".community." in code) == 70 and sum(1 for code in v if ".district." in code) == 12
        for parent in [code for code in v if len(code) == 5]:
            assert sum(x for code, x in v.items() if code.startswith(parent + ".")) == v[parent], parent
        assert sum(x for code, x in v.items() if len(code) == 5) == v["AM"]
    finally:
        con.close()


@pytest.mark.skipif(not CENSUS_DB.exists(), reason="data/series/population_census.duckdb not built")
def test_built_census_adds_up():
    con = duckdb.connect(str(CENSUS_DB), read_only=True)
    try:
        assert con.execute("SELECT count(DISTINCT territory) FROM v_series").fetchone()[0] == 142
        total = con.execute("""SELECT value FROM v_series WHERE indicator_code = 'population_permanent'
                               AND territory = 'AM' AND area = 'total' AND sex = 'total'
                               AND period_end = DATE '2022-10-13'""").fetchone()[0]
        assert total == 2932731
        bad = con.execute("""
            WITH v AS (SELECT * FROM v_series WHERE area = 'total' AND sex = 'total')
            SELECT m.indicator_code, m.territory, m.period_end, m.value, sum(c.value)
            FROM v m JOIN v c ON c.indicator_code = m.indicator_code AND c.period_end = m.period_end
                 AND c.territory LIKE m.territory || '.community.%'
            WHERE m.territory LIKE 'AM-__' AND m.territory <> 'AM-ER'
            GROUP BY ALL HAVING abs(m.value - sum(c.value)) > 0.5""").fetchall()
        assert bad == []  # a marz = the sum of its communities
    finally:
        con.close()


@pytest.mark.skipif(not CENSUS_DB.exists(), reason="data/series/population_census.duckdb not built")
def test_built_census_ethnicity_adds_up():
    con = duckdb.connect(str(CENSUS_DB), read_only=True)
    try:
        if not con.execute("SELECT count(*) FROM indicators WHERE indicator_code = 'population_by_ethnicity'").fetchone()[0]:
            pytest.skip("population_census.duckdb built before population_by_ethnicity")
        cover = dict(con.execute("""
            SELECT year(period_end), count(DISTINCT territory) FROM v_series
            WHERE indicator_code = 'population_by_ethnicity' AND area = 'total' AND sex = 'total' GROUP BY 1""").fetchall())
        assert cover == {2001: 12, 2011: 1, 2022: 12}  # the country, Yerevan, 10 marzes (2011: the country)
        bad = con.execute("""
            WITH e AS (SELECT * FROM v_series WHERE indicator_code = 'population_by_ethnicity')
            SELECT t.territory, t.area, t.sex, t.period_end, t.value, sum(p.value)
            FROM e t JOIN e p USING (territory, area, sex, period_end, pub_id)
            WHERE t.ethnicity = 'total' AND p.ethnicity <> 'total'
            GROUP BY ALL HAVING abs(t.value - sum(p.value)) > 0.5""").fetchall()
        assert bad == []  # the ethnicities add up to the total
        bad = con.execute("""
            SELECT e.territory, e.value, p.value FROM v_series e JOIN v_series p USING (territory, area, sex, period_end)
            WHERE e.indicator_code = 'population_by_ethnicity' AND e.ethnicity = 'total'
              AND p.indicator_code = 'population_permanent' AND year(e.period_end) = 2022 AND e.value <> p.value""").fetchall()
        assert bad == []  # = table 1.1.2 of the census
    finally:
        con.close()


@pytest.mark.skipif(not TERR_DB.exists(), reason="data/territories.duckdb not built")
def test_built_population_by_one_code():
    con = duckdb.connect(str(TERR_DB), read_only=True)
    try:
        sources = {r[0] for r in con.execute("""SELECT DISTINCT source FROM v_population
                                                 WHERE territory_code = 'AM-LO.community.alaverdi'""").fetchall()}
        assert {"population", "population_census"} <= sources
        n = con.execute("""SELECT count(DISTINCT territory_code) FROM v_population
                           WHERE source = 'population' AND territory_type = 'community'""").fetchone()[0]
        assert n == 70
        n = con.execute("""SELECT count(DISTINCT territory_code) FROM v_population
                           WHERE source = 'population' AND territory_type IN ('city', 'capital')""").fetchone()[0]
        assert n == 49  # Martuni and Noyemberyan too
        gyumri = con.execute("""SELECT value, census_base FROM v_population WHERE source = 'population'
                                AND territory_code = 'AM-SH.city.gyumri' AND area = 'total'
                                AND date = DATE '2013-01-01'""").fetchone()
        assert gyumri == (121300.0, 2011)  # not 145.8 thousand on the old base
    finally:
        con.close()
