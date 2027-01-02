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


@pytest.mark.parametrize("sha, sheet, row, col, value, indicator, first, last", [
    # issue 1711, section 412: the share beside the turnover of 2014, and that beside the turnover of 2015
    ("722c8630", "Sheet1", 40, 4, 1.8, "share", "2014-01-01", "2014-09-30"),
    ("722c8630", "Sheet1", 40, 6, 0.6, "share", "2015-01-01", "2015-09-30"),
    # issue 1939, section 127: the header of September over the shares at the end of 2016
    ("53e6a0e6", "Sheet1", 89, 3, 51.8, "share", "2016-01-01", "2016-12-31"),
    ("53e6a0e6", "Sheet1", 89, 4, 61.4, "share", "2016-01-01", "2016-12-31"),
    # "of them in Yerevan | 2014": the year beside the name of the row; issues 1742, 2007, 2464, 2552
    ("e3707da1", "Sheet5", 18, 2, 4116, "value", "2014-01-01", "2014-12-31"),
    ("e3707da1", "Sheet5", 19, 2, 4105, "value", "2015-01-01", "2015-12-31"),
    ("694a46ca", "Sheet6", 18, 2, 4299, "value", "2016-01-01", "2016-12-31"),
    ("694a46ca", "Sheet6", 19, 2, 4903, "value", "2017-01-01", "2017-12-31"),
    ("24b4e1d4", "5.6.1.", 250, 2, 6808, "value", "2021-01-01", "2021-12-31"),
    ("c5ed524a", "Sheet1", 247, 2, 5560, "value", "2022-01-01", "2022-12-31"),
    # issue 2558, section 141: the title and the header have the years of the issue before
    ("d3371ba4", "Sheet21", 5, 4, 87.2, "pct_yoy", "2023-01-01", "2023-01-31"),
    ("d3371ba4", "Sheet21", 6, 6, 84.8, "pct_yoy", "2023-02-01", "2023-02-28"),
    # issue 1131, section 142: the line "2009" over the wages of January and February 2010
    ("6c99ca8e", "5", 2, 1, 185, "value", "2010-01-01", "2010-01-31"),
    ("6c99ca8e", "5", 3, 4, 8157, "value", "2010-02-01", "2010-02-28"),
    # issue 2485, section 141: the figures stand one column to the left of their headers
    ("fcf726dd", "Sheet13", 6, 5, 590, "value", "2021-01-01", "2021-01-31"),
    ("fcf726dd", "Sheet13", 6, 6, 606, "value", "2022-01-01", "2022-01-31"),
    ("fcf726dd", "Sheet13", 6, 7, 100, "share", "2022-01-01", "2022-01-31"),
    ("fcf726dd", "Sheet13", 9, 8, 74.2, "share", "2022-04-01", "2022-04-30"),
])
def test_figures_have_the_year_that_stands_beside_them(con, sha, sheet, row, col, value, indicator, first, last):
    found = con.execute("""SELECT o.value, t.indicator_code, o.period_start::VARCHAR, o.period_end::VARCHAR
                           FROM observations o JOIN timeseries t USING (ts_id)
                           WHERE o.source_sha256 LIKE ? || '%' AND o.source_table = ? AND o.source_row = ? AND o.source_col = ?""",
                        [sha, sheet, row, col]).fetchall()
    assert found == [(value, indicator, first, last)]


def test_vacancies_by_month_are_numbers_of_vacancies(con):
    """Section 141: the latest vacancies that do not recur are numbers of their year, not the 100 % beside them."""
    latest = dict(con.execute("""
        SELECT o.period_start::VARCHAR, o.value FROM observations o
        WHERE o.is_latest AND o.period_start IN ('2021-01-01', '2021-04-01', '2022-01-01', '2022-02-01', '2022-04-01') AND o.ts_id IN (
            SELECT ts_id FROM observations WHERE source_sha256 LIKE 'fcf726dd%' AND source_table = 'Sheet13' AND source_row = 6 AND source_col = 6)
        """).fetchall())
    assert latest == {"2021-01-01": 590, "2021-04-01": 295, "2022-01-01": 606, "2022-02-01": 787, "2022-04-01": 784}
