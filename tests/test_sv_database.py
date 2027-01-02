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


def test_russian_names_of_regions_match_the_armenian_ones(con):
    # Russian labels are matched by the values of the rows, not by their position
    ok, n = con.execute("""
        WITH m(hy, ru) AS (VALUES ('Երևան', 'ереван'), ('Շիրակ', 'ширак'), ('Սյունիք', 'сюник'), ('Լոռի', 'лори'),
                                  ('Տավուշ', 'тавуш'), ('Կոտայք', 'котайк'), ('Արարատ', 'арарат'),
                                  ('Արմավիր', 'армавир'), ('Արագածոտն', 'арагацотн'), ('Գեղարքունիք', 'гегаркуник'),
                                  ('Վայոց ձոր', 'вайоц'))
        SELECT count(*) FILTER (WHERE lower(d.name_ru) LIKE '%' || m.ru || '%'), count(*)
        FROM dimension_values d JOIN m ON trim(d.name_hy) IN (m.hy, 'ք. ' || m.hy, m.hy || 'ի մարզ')
        WHERE d.dimension_code = 'item' AND d.name_ru IS NOT NULL""").fetchone()
    assert n >= 100 and ok / n >= 0.95


def test_most_levels_have_a_unit(con):
    no_unit = con.execute("""
        SELECT avg((t.dims['unit'] = '-')::INT) FROM observations o JOIN timeseries t USING (ts_id)
        WHERE t.indicator_code = 'value' AND o.is_latest""").fetchone()[0]
    assert no_unit <= 0.45


def test_structure_tables_are_shares(con):
    """Their columns "in % to GDP" are no shares of the total: the unit of these is per cent."""
    share = con.execute("""
        SELECT avg((t.indicator_code = 'share')::INT) FROM observations o JOIN timeseries t USING (ts_id)
        JOIN dimension_values d ON d.dimension_code = 'table' AND d.value_code = t.dims['table']
        WHERE o.is_latest AND t.indicator_code IN ('share', 'value') AND d.name_hy ILIKE '%կառուցվածք%'
              AND t.dims['unit'] <> 'pct'""").fetchone()[0]
    assert share >= 0.5


@pytest.mark.parametrize("value, first, last", [
    (793602, "2024-01-01", "2024-12-31"),  # hotel guests, "793 602◊": 710 436 in the first publication
    (1414577, "2024-01-01", "2024-12-31"),  # guests of other lodging, revised
    (1990, "2025-01-01", "2025-12-31"),  # tourists from Ireland, "1 990" is not a year
    (2032, "2025-01-01", "2025-12-31"),  # tourists from Portugal
    (2100, "2026-01-01", "2026-03-31"),  # visitors of the Yerevan tour: the only number of its row
    (25004, "2023-01-01", "2023-12-31"),  # Khor Virap: the right table of issue 2655
])
def test_tourism_values_are_the_latest_published(con, value, first, last):
    n = con.execute("""SELECT count(*) FROM observations
                       WHERE value = ? AND period_start = ?::DATE AND period_end = ?::DATE AND is_latest""",
                    [value, first, last]).fetchone()[0]
    assert n >= 1
