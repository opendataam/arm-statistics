"""Consistency checks of the built CPI series database (skipped when it has not been built)."""

import duckdb
import pytest

from armstat.config import get_paths

DB = get_paths().series_dbs / "cpi.duckdb"
pytestmark = pytest.mark.skipif(not DB.exists(), reason="data/series/cpi.duckdb not built")


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(DB), read_only=True)
    yield c
    c.close()


def test_total_cpi_is_complete_since_2009(con):
    for ind in ("cpi_mom", "cpi_yoy", "cpi_ytd_yoy"):
        first, n, months = con.execute("""
            SELECT min(period_start), count(*), datediff('month', min(period_start), max(period_start)) + 1
            FROM v_series WHERE indicator_code = ? AND product = '00' AND city IS NULL""", [ind]).fetchone()
        assert str(first) == "2009-01-01"
        assert n == months, f"{ind}: gaps in the monthly series"


def test_december_yoy_equals_december_index(con):
    rows = con.execute("""
        WITH v AS (SELECT indicator_code, period_start, value FROM v_series
                   WHERE product = '00' AND city IS NULL AND month(period_start) = 12)
        SELECT year(y.period_start), y.value, d.value - 100
        FROM v y JOIN v d ON d.indicator_code = 'cpi_dec_index' AND d.period_start = y.period_start
        WHERE y.indicator_code = 'cpi_yoy'""").fetchall()
    assert len(rows) >= 16
    for year, yoy, dec in rows:
        assert abs(yoy - dec) < 0.01, year


def test_index_chain_matches_monthly_changes(con):
    pct_ok = con.execute("""
        WITH s AS (SELECT indicator_code ind, product, city, period_start p, value v FROM v_series WHERE base IS NULL),
        d AS (SELECT * FROM s WHERE ind = 'cpi_dec_index'), m AS (SELECT * FROM s WHERE ind = 'cpi_mom'),
        chk AS (
            SELECT d.v AS dec_now, coalesce(dp.v, 100) * (1 + m.v / 100) AS expected
            FROM d JOIN m ON m.product IS NOT DISTINCT FROM d.product AND m.city IS NOT DISTINCT FROM d.city
                         AND m.p = d.p
            LEFT JOIN d dp ON dp.product IS NOT DISTINCT FROM d.product AND dp.city IS NOT DISTINCT FROM d.city
                          AND dp.p = d.p - INTERVAL 1 MONTH AND month(d.p) > 1
            WHERE month(d.p) = 1 OR dp.v IS NOT NULL)
        SELECT avg((abs(dec_now - expected) <= 0.25)::INT) FROM chk""").fetchone()[0]
    assert pct_ok >= 0.97


def test_known_annual_inflation(con):
    # December-on-December CPI published by Armstat
    known = {2010: 9.4, 2015: -0.1, 2016: -1.1, 2020: 3.7, 2021: 7.7}
    got = dict(con.execute("""
        SELECT year(period_start), round(value, 1) FROM v_series
        WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL AND month(period_start) = 12
    """).fetchall())
    for year, value in known.items():
        assert got[year] == value


def test_monthly_changes_of_aggregates_are_plausible(con):
    # cumulative columns of the 2009-2016 workbooks once landed in January 2009 as "+109.4%"
    worst = con.execute("""
        SELECT max(abs(value)) FROM v_series WHERE indicator_code = 'cpi_mom' AND city IS NULL
          AND product IN ('00', 'goods', 'food', 'food_alc_tob', 'nonfood', 'services')""").fetchone()[0]
    assert worst < 30


def test_food_with_and_without_alcohol_are_separate_series(con):
    rows = dict(con.execute("""
        SELECT product, value FROM v_series WHERE indicator_code = 'cpi_index' AND city = 'talin'
          AND product IN ('food', 'food_alc_tob') AND period_start = '2011-06-01'""").fetchall())
    assert rows == {"food": 115.5, "food_alc_tob": 114.2}  # tables 1-3 and 1-4 of the July 2011 issue


def test_few_values_compete_for_the_same_series_and_period(con):
    info = dict(con.execute("SELECT key, value FROM build_info").fetchall())
    conflicts, total = int(info["stats.conflicting_values"]), int(info["rows.observations"])
    assert conflicts / total < 0.02


def test_december_cumulative_change_is_the_annual_average_inflation(con):
    # average annual inflation published by Armstat; the cumulative "January-December" change
    known = {2009: 3.4, 2010: 8.2, 2011: 7.7, 2012: 2.6, 2013: 5.8, 2014: 3.0, 2015: 3.7, 2016: -1.4, 2017: 1.0,
             2018: 2.5, 2019: 1.4, 2020: 1.2, 2021: 7.2}
    got = dict(con.execute("""
        SELECT year(period_start), round(value, 1) FROM v_series
        WHERE indicator_code = 'cpi_ytd_yoy' AND product = '00' AND city IS NULL AND month(period_start) = 12
    """).fetchall())
    assert {y: got.get(y) for y in known} == known
