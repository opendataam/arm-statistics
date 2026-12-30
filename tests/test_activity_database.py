"""Consistency checks of the built databases by economic activity (skipped when they have not been built)."""

import duckdb
import pytest

from armstat.config import get_paths

DBS = {code: get_paths().series_dbs / f"{code}.duckdb" for code in ("sbs", "sme", "labour_market")}
pytestmark = pytest.mark.skipif(not all(p.exists() for p in DBS.values()),
                                reason="data/series/{sbs,sme,labour_market}.duckdb not built")
SME_SECTIONS = [*"BCDEFGHIJLMN", "S95"]


@pytest.fixture(scope="module")
def values():
    """values(db, indicator, year, **dims) -> {remaining dims: latest value}"""
    cons = {code: duckdb.connect(str(p), read_only=True) for code, p in DBS.items()}

    def get(code: str, indicator: str, year: int, key: str = "nace", **dims):
        where = "".join(f" AND {k} = '{v}'" for k, v in dims.items())
        return dict(cons[code].execute(f"SELECT {key}, value FROM v_series WHERE indicator_code = ? AND "
                                       f"year(period_end) = ?{where}", [indicator, year]).fetchall())
    yield get
    for c in cons.values():
        c.close()


def test_published_enterprises_of_2024(values):
    v = values("sbs", "enterprises", 2024)
    assert (v["total"], v["C"], v["G"], v["J"]) == (136992, 13337, 55338, 10944)


@pytest.mark.parametrize("year", [2023, 2024, 2025])
def test_small_and_medium_plus_the_other_sections_give_all_enterprises(values, year):
    sbs, sme = values("sbs", "enterprises", year), values("sme", "enterprises", year, size="total")
    assert sme["total"] + sum(sbs[s] for s in ("K", "P", "Q", "R", "S96")) == sbs["total"]
    assert {s: sme[s] for s in SME_SECTIONS} == {s: sbs[s] for s in SME_SECTIONS}


@pytest.mark.parametrize("year", [2023, 2024, 2025])
@pytest.mark.parametrize("indicator", ["turnover", "employees"])
def test_sbs_and_sme_agree(values, year, indicator):
    sbs, sme = values("sbs", indicator, year), values("sme", indicator, year, size="total")
    for s in SME_SECTIONS:
        assert sme[s] == pytest.approx(sbs[s], abs=0.1), s


@pytest.mark.parametrize("year", [2023, 2024, 2025])
@pytest.mark.parametrize("indicator, tolerance", [
    ("enterprises", 0), ("employees", 0), ("persons_employed", 0), ("turnover", 1), ("output", 1), ("value_added", 1),
    ("purchases", 1), ("hours_worked", 1), ("personnel_costs", 1), ("investment_tangible", 1)])
def test_sections_of_sbs_add_up(values, year, indicator, tolerance):
    v = values("sbs", indicator, year)
    assert sum(x for k, x in v.items() if k != "total") == pytest.approx(v["total"], abs=tolerance)


@pytest.mark.parametrize("year", range(2017, 2026))
@pytest.mark.parametrize("indicator, tolerance", [
    ("enterprises", 0), ("turnover", 1), ("employees", 2), ("value_added", 1), ("enterprises_new", 0),
    ("enterprises_closed", 0), ("survived_1y", 0), ("survived_2y", 0), ("survived_3y", 0)])
def test_sme_adds_up_by_section_and_by_size(values, year, indicator, tolerance):
    by_section = values("sme", indicator, year, size="total")
    assert set(by_section) == {*SME_SECTIONS, "total"}
    assert sum(by_section[s] for s in SME_SECTIONS) == pytest.approx(by_section["total"], abs=tolerance)
    by_size = values("sme", indicator, year, key="size", nace="total")
    parts = next(p for p in (("micro", "emp_10_19", "emp_20plus"), ("micro", "small", "medium", "large"),
                             ("micro_small", "medium", "large")) if set(p) <= set(by_size))
    assert sum(by_size[p] for p in parts) == pytest.approx(by_size["total"], abs=tolerance)


def test_survivors_are_fewer_than_the_generation(values):
    """The year of a table is the year of the data: survivors of two years come from those of one year."""
    for year in range(2018, 2026):
        assert (values("sme", "survived_2y", year, size="total")["total"]
                <= values("sme", "survived_1y", year - 1, size="total")["total"])


@pytest.mark.parametrize("year", [2023, 2024, 2025])
def test_working_conditions_are_a_composition(values, year):
    for sector in ("total", "public", "non_public"):
        for conditions in ("all", "harmful", "heavy"):
            v = values("labour_market", "conditions_structure", year, sex="total", sector=sector, conditions=conditions)
            assert sum(x for k, x in v.items() if k != "total") == pytest.approx(100, abs=0.6), (sector, conditions)


def test_published_employed_of_2024(values):
    v = values("labour_market", "employed", 2024, sex="total", area="total")
    assert (v["total"], v["F"], v["J"]) == (1186.7, 115.8, 43.8)


@pytest.mark.parametrize("year", range(2012, 2026))
def test_sections_of_the_employed_add_up(values, year):
    v = values("labour_market", "employed", year, sex="total", area="total")
    assert len(v) == 22
    assert sum(x for k, x in v.items() if k != "total") == pytest.approx(v["total"], abs=0.5)
    if year >= 2014:
        men, women = (values("labour_market", "employed", year, sex=s, area="total") for s in ("male", "female"))
        for s in v:
            assert men[s] + women[s] == pytest.approx(v[s], abs=0.15), (year, s)


def test_hours_are_weekly_hours(values):
    for indicator in ("hours_usual", "hours_actual"):
        for year in (2015, 2020, 2022):
            v = values("labour_market", indicator, year, sex="total", area="total")
            assert len(v) == 22
            assert all(15 <= x <= 70 for x in v.values())
    # the shifted column of the 2017 issue is not used: the mean is 38.3, 26.9 is agriculture
    v = values("labour_market", "hours_actual", 2015, sex="total", area="total")
    assert (v["total"], v["A"]) == (38.3, 26.9)


@pytest.mark.parametrize("year", [2010, 2013, 2016, 2022, 2024, 2025])
def test_labour_cost_is_the_sum_of_its_components(values, year):
    v = values("labour_market", "labour_cost", year, key="component", nace="total")
    parts = sum(v[c] for c in ("wages", "housing", "social", "training", "welfare", "other"))
    assert parts == pytest.approx(v["total"], abs=5)


@pytest.mark.parametrize("year", range(2020, 2026))
def test_employed_in_tourism(values, year):
    country, yerevan, marzes = (values("labour_market", "tourism_employed", year, key="tourism", region=r, sex="total", area="total")
                                for r in ("total", "yerevan", "marzes"))
    if not country:
        pytest.skip("labour_market.duckdb built before tourism_employed")
    assert len(country) == 6
    for activity, x in country.items():
        assert yerevan[activity] + marzes[activity] == pytest.approx(x, abs=0.11), (year, activity)
    assert sum(x for k, x in country.items() if k != "total") == pytest.approx(country["total"], abs=0.25)
    if year == 2025:
        assert (country["total"], yerevan["total"], marzes["total"]) == (109.3, 57.6, 51.7)
