"""Quality metrics of a series database built by the bulletin builder.

    uv run python scripts/series_metrics.py sv

* tables / series      number of table clusters and of time series
* long24, long60       series with at least 24 / 60 periods, points in long24 series
* month_sum_ok         share of year-to-date values equal (±0.5%) to the sum of monthly values
* revision_conflicts   share of (series, period) published by several releases whose values differ
                       by more than 5% - wrong table merges show up here
"""

from __future__ import annotations

import json
import sys

import duckdb

sys.path.insert(0, "src")
from armstat.config import get_paths  # noqa: E402

SQL = {
    "tables": "SELECT count(DISTINCT dims['table']) FROM timeseries",
    "series": "SELECT count(*) FROM timeseries",
    "long24": "SELECT count(*) FROM timeseries WHERE n_periods >= 24",
    "long60": "SELECT count(*) FROM timeseries WHERE n_periods >= 60",
    "points_in_long24": "SELECT sum(n_periods) FROM timeseries WHERE n_periods >= 24",
    "month_sum_ok": """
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
        SELECT round(avg((abs(msum - ytd) <= greatest(0.005 * abs(ytd), 1.0))::INT), 4) FROM chk""",
    "month_sum_checks": """
        WITH v AS (SELECT ts_id, period_type, period_start, period_end, value FROM observations WHERE is_latest),
        m AS (SELECT * FROM v WHERE period_type = 'month'), y AS (SELECT * FROM v WHERE period_type = 'ytd')
        SELECT count(*) FROM (
            SELECT y.ts_id FROM y JOIN m ON m.ts_id = y.ts_id AND year(m.period_start) = year(y.period_start)
                                         AND m.period_end <= y.period_end
            JOIN timeseries t ON t.ts_id = y.ts_id AND t.indicator_code = 'value'
                             AND t.dims['unit'] NOT IN ('-', 'pct')
            GROUP BY y.ts_id, y.period_end, y.value
            HAVING count(m.value) = month(y.period_end) AND month(y.period_end) >= 2)""",
    "revision_conflicts": """
        WITH g AS (SELECT ts_id, period_start, period_end, count(*) AS n, min(value) AS lo, max(value) AS hi
                   FROM observations GROUP BY ALL HAVING count(*) > 1)
        SELECT round(avg((hi - lo > 0.05 * greatest(abs(hi), abs(lo), 1e-9))::INT), 4) FROM g""",
}


def metrics(code: str) -> dict:
    con = duckdb.connect(str(get_paths().series_dbs / f"{code}.duckdb"), read_only=True)
    try:
        return {k: con.execute(q).fetchone()[0] for k, q in SQL.items()}
    finally:
        con.close()


if __name__ == "__main__":
    print(json.dumps(metrics(sys.argv[1] if len(sys.argv) > 1 else "sv"), indent=2, default=str))
