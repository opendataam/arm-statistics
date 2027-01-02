"""Framework for per-series time-series databases (data/series/<code>.duckdb).

A series builder (see ``cpi.py``) reads the tables of its report series - located through
the registry (``data/registry.duckdb``) and the raw extraction results in ``data/staging`` -
and yields :class:`Obs` records. The framework assigns time-series ids, marks the latest
release of every value, computes summaries and writes the database with the common schema
``sql/series_schema.sql``. Finally the indicator metadata is copied into the registry.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pyarrow as pa

from ..config import SQL_DIR, Paths
from ..extract.numbers import CUT_MARK, holds_several_numbers, is_piece_of_number
from .registry import load_series

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Indicator:
    code: str
    name_en: str
    name_hy: str | None = None
    name_ru: str | None = None
    unit: str | None = None
    measure: str | None = None
    frequency: str = "monthly"
    dimensions: tuple[str, ...] = ()
    description_en: str | None = None


@dataclass(frozen=True)
class Dimension:
    code: str
    name_en: str
    name_hy: str | None = None
    name_ru: str | None = None


@dataclass
class Obs:
    indicator: str
    dims: dict[str, str]
    period_type: str
    period_start: date
    period_end: date
    value: float
    pub_id: int
    source_sha256: str | None = None
    source_table: str | None = None
    source_row: int | None = None
    source_col: int | None = None
    value_text: str | None = None


@dataclass
class DimValue:
    name_hy: str | None = None
    name_ru: str | None = None
    name_en: str | None = None
    parent_code: str | None = None
    level: int | None = None
    note: str | None = None


@dataclass
class Context:
    """Access to the registry and the staging layer for a series builder."""

    paths: Paths
    series_code: str
    registry: duckdb.DuckDBPyConnection = field(init=False)
    _parts: duckdb.DuckDBPyConnection | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        if not self.paths.registry.exists():
            raise FileNotFoundError(f"{self.paths.registry} not found: run `armstat build` first")
        self.registry = duckdb.connect(str(self.paths.registry), read_only=True)

    def releases(self) -> list[dict]:
        cur = self.registry.execute("""
            SELECT pub_id, published_date, period_label, period_start, period_end, title_hy, title_en, url_en
            FROM publications WHERE series_code = ? ORDER BY published_date, pub_id""", [self.series_code])
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]

    def publications(self, pub_ids: list[int]) -> list[dict]:
        """Publications of other series that a builder read, in the form of :meth:`releases`."""
        if not pub_ids:
            return []
        cur = self.registry.execute("""
            SELECT pub_id, published_date, period_label, period_start, period_end, title_hy, title_en, url_en
            FROM publications WHERE list_contains(?, pub_id) ORDER BY published_date, pub_id""", [pub_ids])
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]

    def tables(self, extra_where: str = "true", series_code: str | None = None) -> list[dict]:
        """Tables of the series (or of ``series_code``) with publication, file and staging run
        information."""
        cur = self.registry.execute(f"""
            SELECT t.table_id, t.sha256, t.table_no, t.sheet_name, t.title, t.caption, t.unit, t.template_id,
                   t.source, t.page_no, t.n_cols, t.pub_id, t.header_text, t.row_labels, t.n_numbers, t.is_primary, p.published_date, p.period_type, p.period_start, p.period_end,
                   p.title_hy AS pub_title_hy, p.title_en AS pub_title_en,
                   d.run_id, d.text_script, d.format,
                   (SELECT arg_min(f.file_name, f.file_id) FROM files f WHERE f.sha256 = t.sha256) AS file_name
            FROM data_tables t
            JOIN publications p USING (pub_id)
            JOIN documents d USING (sha256)
            WHERE t.series_code = ? AND ({extra_where})
            ORDER BY p.published_date, t.sha256, t.table_no""", [series_code or self.series_code])
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]

    def staging_cells(self, tables: list[dict], if_merged: Sequence[dict] = ()) -> list[dict]:
        """Raw cells (text, parsed number, spans) of the given tables, for tables whose headers or
        numbers the normalised observations miss. ``if_merged``: tables read only when one of their
        numbers takes several columns or a row between those with figures has text over the columns, which
        may be the header of another table. ``is_piece``: a piece of a number, its mark removed."""
        keys = pa.Table.from_pylist(
            [{"sha256": t["sha256"], "run_id": t["run_id"], "table_no": t["table_no"], "table_id": t["table_id"], "whole": whole}
             for ts, whole in ((tables, True), (if_merged, False)) for t in ts],
            schema=pa.schema([("sha256", pa.string()), ("run_id", pa.string()), ("table_no", pa.int32()),
                              ("table_id", pa.int64()), ("whole", pa.bool_())]))
        con = duckdb.connect()
        con.register("_keys", keys)
        files = self.staging_files("cells", keys)
        if not files:
            con.close()
            return []
        rows = con.sql(f"""
            WITH cells AS (
                SELECT k.table_id, c."row", c.col, c.row_span, c.col_span, c.number, k.whole,
                       coalesce(c.number IS NOT NULL AND ends_with(c.text, '{CUT_MARK}'), false) AS is_piece,
                       CASE WHEN is_piece THEN rtrim(c.text, '{CUT_MARK}') ELSE c.text END AS text,
                       -- not only years
                       bool_or(c.number NOT BETWEEN 1900 AND 2100 OR c.number <> floor(c.number)) OVER (PARTITION BY k.table_id, c."row") AS figures
                FROM read_parquet(?) c
                JOIN _keys k USING (sha256, run_id, table_no)),
            placed AS (SELECT *, min("row") FILTER (figures) OVER (PARTITION BY table_id) AS first_row,
                              max("row") FILTER (figures) OVER (PARTITION BY table_id) AS last_row FROM cells)
            SELECT table_id, "row", col, row_span, col_span, number, is_piece, text
            FROM placed
            QUALIFY whole OR bool_or(col_span > 1 AND number IS NOT NULL) OVER (PARTITION BY table_id)
                OR bool_or(figures IS NOT TRUE AND "row" BETWEEN first_row AND last_row AND col + col_span > 1 AND trim(text) <> '')
                   OVER (PARTITION BY table_id)
            ORDER BY table_id, "row", col""", params=[files]).to_arrow_table().to_pylist()
        con.close()
        return rows

    def staging_observations(self, tables: list[dict]) -> list[dict]:
        """Heuristically normalised cells (row label x column header -> value) of the given tables."""
        keys = pa.Table.from_pylist(
            [{"sha256": t["sha256"], "run_id": t["run_id"], "table_no": t["table_no"], "table_id": t["table_id"]}
             for t in tables],
            schema=pa.schema([("sha256", pa.string()), ("run_id", pa.string()), ("table_no", pa.int32()),
                              ("table_id", pa.int64())]))
        con = duckdb.connect()
        con.register("_keys", keys)
        files = self.staging_files("observations", keys)
        if not files:
            con.close()
            return []
        rows = con.sql("""
            SELECT k.table_id, o."row", o.col, o.row_label, o.row_label_alt, o.row_group,
                   o.row_label_inherited, o.col_label, o.value, o.value_text
            FROM read_parquet(?) o
            JOIN _keys k USING (sha256, run_id, table_no)
            ORDER BY k.table_id, o."row", o.col""", params=[files]).to_arrow_table().to_pylist()
        con.close()
        return rows

    def staging_pages(self, tables: list[dict]) -> dict[tuple[str, int], str]:
        """Text of all pages of the files of the given tables: {(sha256, page_no): text}."""
        keys = pa.Table.from_pylist([{"sha256": s, "run_id": r} for s, r in {(t["sha256"], t["run_id"]) for t in tables}],
                                    schema=pa.schema([("sha256", pa.string()), ("run_id", pa.string())]))
        con = duckdb.connect()
        con.register("_keys", keys)
        files = self.staging_files("pages", keys)
        if not files:
            con.close()
            return {}
        rows = con.execute("""SELECT p.sha256, p.page_no, p.text FROM read_parquet(?) p
                              JOIN _keys k USING (sha256, run_id)""", [files]).fetchall()
        con.close()
        return {(sha, no): text or "" for sha, no, text in rows}

    def staging_labels(self, tables: list[dict]) -> dict[int, dict]:
        """Row and column labels by position: {table_id: {"rows": {row: label}, "cols": {col: label}}}."""
        keys = pa.Table.from_pylist(
            [{"sha256": t["sha256"], "run_id": t["run_id"], "table_no": t["table_no"], "table_id": t["table_id"]}
             for t in tables],
            schema=pa.schema([("sha256", pa.string()), ("run_id", pa.string()), ("table_no", pa.int32()),
                              ("table_id", pa.int64())]))
        con = duckdb.connect()
        con.register("_keys", keys)
        files = self.staging_files("observations", keys)
        if not files:
            con.close()
            return {}
        out: dict[int, dict] = {}
        for table_id, kind, pos, label in con.execute("""
                WITH o AS (SELECT k.table_id, o."row", o.col, o.row_label, o.col_label, o.row_label_inherited
                           FROM read_parquet(?) o JOIN _keys k USING (sha256, run_id, table_no))
                SELECT DISTINCT table_id, 'row', "row", row_label FROM o WHERE NOT row_label_inherited
                UNION ALL
                SELECT DISTINCT table_id, 'col', col, col_label FROM o""", [files]).fetchall():
            d = out.setdefault(table_id, {"rows": {}, "cols": {}})
            d["rows" if kind == "row" else "cols"][pos] = label
        con.close()
        return out

    def staging_files(self, dataset: str, keys: pa.Table) -> list[str]:
        """Files of a staging dataset that hold the documents of ``keys`` (columns sha256, run_id).

        A dataset has a file per chunk of documents, about 13 thousand in all, and a builder reads the
        staging layer for one batch of issues after another: opening every file each time takes most of
        the reading. ``extract`` gives the files of one chunk the same name in all datasets, so the small
        ``documents`` dataset, read once, tells where a document is."""
        if self._parts is None:
            con = duckdb.connect()
            con.execute("""
                CREATE TABLE parts AS
                SELECT sha256, run_id, parse_filename(filename) AS part FROM read_parquet(?, filename = true)""",
                        [str(self.paths.staging / "documents" / "*.parquet")]).fetchall()
            self._parts = con
        self._parts.register("_keys", keys)
        names = self._parts.execute("""
            SELECT DISTINCT part FROM parts JOIN _keys USING (sha256, run_id) ORDER BY part""").fetchall()
        self._parts.unregister("_keys")
        # no file where no document of the chunk has a row in this dataset
        return [str(p) for (part,) in names if (p := self.paths.staging / dataset / part).exists()]

    def close(self) -> None:
        self.registry.close()
        if self._parts is not None:
            self._parts.close()


class SeriesBuilder:
    """Base class: subclasses define indicators/dimensions and implement collect()."""

    code: str = ""
    indicators: tuple[Indicator, ...] = ()
    dimensions: tuple[Dimension, ...] = ()

    def __init__(self) -> None:
        self.dim_values: dict[str, dict[str, DimValue]] = {d.code: {} for d in self.dimensions}
        self.stats: dict[str, int] = {}

    def add_dim_value(self, dim: str, code: str, **names) -> None:
        cur = self.dim_values.setdefault(dim, {}).setdefault(code, DimValue())
        for k, v in names.items():
            if v and not getattr(cur, k):
                setattr(cur, k, v)

    def count(self, key: str, n: int = 1) -> None:
        self.stats[key] = self.stats.get(key, 0) + n

    def single_numbers(self, obs: Iterable[Obs]) -> list[Obs]:
        """The values without those read from a cell that holds several numbers or a piece of one, which
        has no value of its own; they are counted in ``build_info`` (``stats.cells_with_several_numbers``,
        ``stats.cells_with_a_piece_of_a_number``)."""
        out = []
        for o in obs:
            if holds_several_numbers(o.value_text):
                self.count("cells_with_several_numbers")
            elif is_piece_of_number(o.value_text):
                self.count("cells_with_a_piece_of_a_number")
            else:
                out.append(o)
        return out

    def collect(self, ctx: Context) -> Iterator[Obs]:  # pragma: no cover - abstract
        raise NotImplementedError


# ------------------------------------------------------------------------------- writer

def _builders() -> dict[str, type[SeriesBuilder]]:
    from .activity import ACTIVITY_BUILDERS
    from .bulletin import SIMPLE_BULLETINS, SVBuilder
    from .cpi import CPIBuilder
    from .territorial import TERRITORIAL_BUILDERS

    return {b.code: b for b in (CPIBuilder, SVBuilder, *SIMPLE_BULLETINS, *TERRITORIAL_BUILDERS, *ACTIVITY_BUILDERS)}


def build_series(paths: Paths, codes: list[str] | None = None) -> dict:
    builders = _builders()
    if not codes:
        codes = [s["code"] for s in load_series() if s.get("series_db")]
    out = {}
    for code in codes:
        if code not in builders:
            raise ValueError(f"no builder for series {code!r}; available: {sorted(builders)}")
        out[code] = build_one(paths, builders[code]())
    # copy indicator metadata into the registry
    from ..db.registry import load_indicators

    con = duckdb.connect(str(paths.registry))
    try:
        load_indicators(con, paths)
        # series.toml may have gained series_db flags since the registry was built
        con.executemany("UPDATE series SET series_db = ? WHERE series_code = ?",
                        [(bool(s.get("series_db")), s["code"]) for s in load_series()])
    finally:
        con.close()
    # one territory code for all databases: data/territories.duckdb
    from ..territories import build_territories

    out["territories"] = build_territories(paths, link=False)
    return out


def build_one(paths: Paths, builder: SeriesBuilder) -> dict:
    ctx = Context(paths, builder.code)
    try:
        obs = builder.single_numbers(builder.collect(ctx))
        releases = ctx.releases()
        # tables read from publications of other series (a handbook table in a census database)
        own = {r["pub_id"] for r in releases}
        releases += ctx.publications(sorted({o.pub_id for o in obs} - own))
    finally:
        ctx.close()
    paths.series_dbs.mkdir(parents=True, exist_ok=True)
    target = paths.series_dbs / f"{builder.code}.duckdb"
    tmp = target.with_suffix(".duckdb.tmp")
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    try:
        con.execute((SQL_DIR / "series_schema.sql").read_text(encoding="utf-8"))
        _write(con, builder, releases, obs)
        _create_series_view(con, builder)
        from ..territories import link_series_db

        n_links = link_series_db(con)
        if n_links:
            builder.count("territory_links", n_links)
        from ..db.registry import apply_comments, table_counts

        apply_comments(con, "series")
        counts = table_counts(con, ("releases", "indicators", "dimension_values", "timeseries", "observations"))
        info = {"built_at": datetime.now(UTC).isoformat(timespec="seconds"), "series_code": builder.code,
                **{f"rows.{k}": str(v) for k, v in counts.items()},
                **{f"stats.{k}": str(v) for k, v in sorted(builder.stats.items())}}
        con.executemany("INSERT INTO build_info VALUES (?, ?)", list(info.items()))
        con.execute("CHECKPOINT")
    finally:
        con.close()
    tmp.replace(target)
    log.info("series %s written to %s", builder.code, target)
    return {**counts, **builder.stats}


def _write(con: duckdb.DuckDBPyConnection, b: SeriesBuilder, releases: list[dict], obs: Iterable[Obs]) -> None:
    con.executemany("INSERT INTO releases VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [(r["pub_id"], r["published_date"], r["period_label"], r["period_start"], r["period_end"],
                      r["title_hy"], r["title_en"], r["url_en"]) for r in releases])
    con.executemany("INSERT INTO indicators VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [(i.code, i.name_hy, i.name_ru, i.name_en, i.unit, i.measure, i.frequency, list(i.dimensions),
                      i.description_en) for i in b.indicators])
    con.executemany("INSERT INTO dimensions VALUES (?, ?, ?, ?)",
                    [(d.code, d.name_hy, d.name_ru, d.name_en) for d in b.dimensions])
    con.executemany("INSERT INTO dimension_values VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [(dim, code, v.name_hy, v.name_ru, v.name_en, v.parent_code, v.level, v.note)
                     for dim, vals in b.dim_values.items() for code, v in sorted(vals.items())])
    published = {r["pub_id"]: r["published_date"] for r in releases}
    freq = {i.code: i.frequency for i in b.indicators}
    rows = []
    for o in obs:
        dim_key = ";".join(f"{k}={o.dims[k]}" for k in sorted(o.dims))
        rows.append({
            "indicator_code": o.indicator, "dim_key": dim_key,
            "dim_names": sorted(o.dims), "dim_values": [o.dims[k] for k in sorted(o.dims)],
            "frequency": freq.get(o.indicator), "period_type": o.period_type,
            "period_start": o.period_start, "period_end": o.period_end, "value": o.value,
            "pub_id": o.pub_id, "published_date": published.get(o.pub_id),
            "source_sha256": o.source_sha256, "source_table": o.source_table, "source_row": o.source_row,
            "source_col": o.source_col, "value_text": o.value_text,
        })
    if not rows:
        log.warning("series %s: no observations", b.code)
        return
    con.register("_obs", pa.Table.from_pylist(rows))
    con.execute("""
        CREATE TEMP TABLE _o AS
        SELECT * FROM _obs
        -- one value per (series, period, release): the first one found (Armenian file first)
        QUALIFY row_number() OVER (PARTITION BY indicator_code, dim_key, period_start, period_end, pub_id
                                   ORDER BY source_sha256, source_table, source_row, source_col) = 1
    """)
    con.execute("""
        INSERT INTO timeseries
        SELECT row_number() OVER (ORDER BY indicator_code, dim_key) AS ts_id, indicator_code, dim_key,
               map(any_value(dim_names), any_value(dim_values)), any_value(frequency),
               min(period_start), max(period_end), count(DISTINCT (period_start, period_end)),
               count(DISTINCT pub_id)
        FROM _o GROUP BY indicator_code, dim_key
    """)
    con.execute("""
        INSERT INTO observations
        SELECT t.ts_id, o.period_type, o.period_start, o.period_end, o.value, o.pub_id, o.published_date,
               row_number() OVER (PARTITION BY t.ts_id, o.period_start, o.period_end
                                  ORDER BY o.published_date DESC NULLS LAST, o.pub_id DESC) = 1 AS is_latest,
               o.source_sha256, o.source_table, o.source_row, o.source_col, o.value_text
        FROM _o o JOIN timeseries t USING (indicator_code, dim_key)
        ORDER BY t.ts_id, o.period_start, o.published_date
    """)
    con.execute("""
        INSERT INTO indicator_summary
        SELECT ?, i.indicator_code, i.name_hy, i.name_ru, i.name_en, i.unit, i.frequency, i.dimensions,
               count(DISTINCT t.ts_id), count(o.ts_id) FILTER (WHERE o.is_latest),
               min(o.period_start), max(o.period_end)
        FROM indicators i
        LEFT JOIN timeseries t USING (indicator_code)
        LEFT JOIN observations o USING (ts_id)
        GROUP BY ALL
    """, [b.code])


def _create_series_view(con: duckdb.DuckDBPyConnection, b: SeriesBuilder) -> None:
    """v_series: latest values with one column per dimension (code and names)."""
    dim_cols = []
    joins = []
    for i, d in enumerate(b.dimensions):
        a = f"d{i}"
        dim_cols.append(f"t.dims['{d.code}'] AS {d.code}")
        dim_cols.append(f"{a}.name_en AS {d.code}_name_en")
        dim_cols.append(f"{a}.name_hy AS {d.code}_name_hy")
        dim_cols.append(f"{a}.name_ru AS {d.code}_name_ru")
        joins.append(f"LEFT JOIN dimension_values {a} ON {a}.dimension_code = '{d.code}' "
                     f"AND {a}.value_code = t.dims['{d.code}']")
    cols = ",\n        ".join(dim_cols)
    con.execute(f"""
        CREATE OR REPLACE VIEW v_series AS
        SELECT t.ts_id, t.indicator_code, i.name_en AS indicator_name_en, i.unit AS indicator_unit,
               {cols}{"," if cols else ""}
               o.period_type, o.period_start, o.period_end, o.value, o.pub_id, o.published_date
        FROM observations o
        JOIN timeseries t USING (ts_id)
        JOIN indicators i USING (indicator_code)
        {" ".join(joins)}
        WHERE o.is_latest
    """)
    con.execute("""
        CREATE OR REPLACE VIEW v_revisions AS
        SELECT o.ts_id, t.indicator_code, t.dim_key, o.period_start, o.period_end,
               count(*) AS n_releases, min(o.value) AS min_value, max(o.value) AS max_value,
               max(o.value) - min(o.value) AS spread
        FROM observations o JOIN timeseries t USING (ts_id)
        GROUP BY ALL HAVING count(DISTINCT o.value) > 1
    """)


def series_db_path(paths: Paths, code: str) -> Path:
    return paths.series_dbs / f"{code}.duckdb"
