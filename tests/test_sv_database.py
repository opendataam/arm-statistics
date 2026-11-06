"""Consistency checks of the built sv series database (skipped when it has not been built)."""

import duckdb
import pytest

from armstat.config import get_paths

DB = get_paths().series_dbs / "sv.duckdb"
pytestmark = pytest.mark.skipif(not DB.exists(), reason="data/series/sv.duckdb not built")


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(DB), read_only=True)
    yield c
    c.close()


def test_periods_are_plausible(con):
    first, last = con.execute("SELECT min(period_start), max(period_end) FROM observations").fetchone()
    assert first.year >= 1985  # issues of the early 2000s compare with the late 1980s
    assert last.year <= 2100


def test_long_series_exist(con):
    n = con.execute("SELECT count(*) FROM timeseries WHERE n_periods >= 60").fetchone()[0]
    assert n >= 1000


def test_month_sums_match_year_to_date(con):
    pct_ok = con.execute("""
        WITH v AS (SELECT ts_id, period_type, period_start, period_end, value FROM observations WHERE is_latest),
        m AS (SELECT * FROM v WHERE period_type = 'month'), y AS (SELECT * FROM v WHERE period_type = 'ytd'),
        chk AS (
            SELECT y.ts_id, y.value AS ytd, sum(m.value) AS msum
            FROM y JOIN m ON m.ts_id = y.ts_id AND year(m.period_start) = year(y.period_start)
                         AND m.period_end <= y.period_end
            JOIN timeseries t ON t.ts_id = y.ts_id AND t.indicator_code = 'value'
                             AND t.dims['unit'] NOT IN ('-', 'pct')
            GROUP BY y.ts_id, y.period_end, y.value
            HAVING count(m.value) = month(y.period_end) AND month(y.period_end) >= 2)
        SELECT avg((abs(msum - ytd) <= greatest(0.005 * abs(ytd), 1.0))::INT) FROM chk""").fetchone()[0]
    assert pct_ok >= 0.8
