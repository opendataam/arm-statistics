"""The built ``fsp`` and ``crop_harvest``: a series of the crop tables has one crop."""

import re
from itertools import pairwise

import duckdb
import pytest

from armstat.config import get_paths

DBS = {code: get_paths().series_dbs / f"{code}.duckdb" for code in ("fsp", "crop_harvest")}
pytestmark = pytest.mark.skipif(not all(p.exists() for p in DBS.values()),
                                reason="data/series/{fsp,crop_harvest}.duckdb not built")
MARZES = ("Երևան", "Արագածոտն", "Արարատ", "Արմավիր", "Գեղարքունիք", "Լոռի", "Կոտայք", "Շիրակ", "Սյունիք", "Վայոց", "Տավուշ")
TITLES = {
    "grain": (r"Հացահատիկային և .*տարածություն.*բերքատվ", r"^3\. Հացահատիկային"),
    "potatoes": (r"Կարտոֆիլի .*տարածություն.*բերքատվ", r"^5\. Կարտոֆիլի"),
    "vegetables": (r"Բանջարանոցային .*տարածություն.*բերքատվ", r"^6\. Բանջարանոցային"),
    "melons": (r"Բոստանային .*տարածություն.*բերքատվ", r"^7\. Բոստանային"),
}


def _areas(code, title):
    """{(marz or "total", year): sown area, ha} from the tables with such a title."""
    with duckdb.connect(str(DBS[code]), read_only=True) as con:
        rows = con.execute("""
            SELECT item_name_hy, extract(year FROM period_end)::INT, value FROM v_series
            WHERE regexp_matches(table_name_hy, ?) AND indicator_code = 'value' AND period_type = 'year'
              AND regexp_matches(lower(variable_name_hy), '^(ցանքա?տարած|ցանքային տարած)')""", [title]).fetchall()
    out: dict = {}
    for item, year, value in rows:
        place = next((m for m in MARZES if m in item), "total" if re.match("ՀՀ|Հայաստանի", item) else None)
        if place:
            assert out.setdefault((place, year), value) == value, (code, title, place, year)
    return out


def test_areas_do_not_jump_and_agree_between_the_databases():
    compared = 0
    for crop, (fsp_title, harvest_title) in TITLES.items():
        fsp, harvest = _areas("fsp", fsp_title), _areas("crop_harvest", harvest_title)
        for areas, first in ((fsp, 2001), (harvest, 2005)):
            assert {y for p, y in areas if p == "total"} >= set(range(first, 2026)), crop
            for place in ("total", "Գեղարքունիք"):
                values = [areas[k] for k in sorted(areas) if k[0] == place]
                assert all(max(a, b) < max(500, 1.7 * min(a, b)) for a, b in pairwise(values)), (crop, place)
        for key in fsp.keys() & harvest.keys():
            assert fsp[key] == pytest.approx(harvest[key], abs=2), (crop, key)
            compared += 1
    assert compared > 800


def test_wheat_is_a_part_of_grain():
    grain, wheat = _areas("fsp", TITLES["grain"][0]), _areas("fsp", r"Ցորենի .*տարածություն.*բերքատվ")
    shares = [wheat["total", y] / grain["total", y] for y in range(2005, 2026)]
    assert 0.4 < min(shares) and max(shares) < 0.75


def test_the_blocks_of_the_workbooks_are_tables():
    with duckdb.connect(str(DBS["crop_harvest"]), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM v_series WHERE item_name_hy LIKE '%#%'").fetchone()[0] == 0
        years = dict(con.execute("""SELECT table_name_hy, count(DISTINCT year(period_end)) FROM v_series
                                    WHERE regexp_matches(table_name_hy, '^(3\\.2\\.1|6\\.[1237]) ') GROUP BY 1""").fetchall())
    assert set(years.values()) == {21} and len(years) == 5  # winter wheat, cabbage, cucumbers, tomatoes, carrots
