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
