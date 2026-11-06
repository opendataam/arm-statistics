"""Export the registry and every series database to Parquet (data/export/<db>/<table>.parquet)."""

from __future__ import annotations

import sys

import duckdb

sys.path.insert(0, "src")
from armstat.config import get_paths  # noqa: E402


def export(db_path, out_dir) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path), read_only=True)
    tables = [r[0] for r in con.execute(
        "SELECT table_name FROM duckdb_tables() WHERE NOT internal AND database_name = current_database()").fetchall()]
    for table in tables:
        target = out_dir / f"{table}.parquet"
        con.execute(f"COPY {table} TO '{target}' (FORMAT parquet, COMPRESSION zstd)")
        print(target)
    con.close()


def main() -> None:
    paths = get_paths()
    export(paths.registry, paths.data / "export" / "registry")
    for db in sorted(paths.series_dbs.glob("*.duckdb")):
        export(db, paths.data / "export" / "series" / db.stem)


if __name__ == "__main__":
    main()
