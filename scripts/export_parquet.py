"""Export the registry, every series database and the territory layer to Parquet
(data/export/<db>/<table>.parquet).

Tables and views are exported. The views are the flat entry points for tools that do not
understand DuckDB types such as MAP: ``v_series`` of a series database has one column per
dimension with its names in Armenian, Russian and English.
"""

from __future__ import annotations

import sys

import duckdb

sys.path.insert(0, "src")
from armstat.config import get_paths  # noqa: E402


def export(db_path, out_dir) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path), read_only=True)
    names = [r[0] for r in con.execute("""
        SELECT table_name FROM duckdb_tables() WHERE NOT internal AND database_name = current_database()
        UNION ALL
        SELECT view_name FROM duckdb_views() WHERE NOT internal AND database_name = current_database()
        ORDER BY 1""").fetchall()]
    for name in names:
        target = out_dir / f"{name}.parquet"
        con.execute(f"COPY (SELECT * FROM {name}) TO '{target}' (FORMAT parquet, COMPRESSION zstd)")
        print(target)
    con.close()


def main() -> None:
    paths = get_paths()
    export(paths.registry, paths.data / "export" / "registry")
    for db in sorted(paths.series_dbs.glob("*.duckdb")):
        export(db, paths.data / "export" / "series" / db.stem)
    territories = paths.data / "territories.duckdb"
    if territories.exists():
        export(territories, paths.data / "export" / "territories")


if __name__ == "__main__":
    main()
