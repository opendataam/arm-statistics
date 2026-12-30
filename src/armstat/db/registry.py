"""Build the registry database ``data/registry.duckdb``.

The registry is the single catalog of the collection: report series, publications, files,
extracted documents and tables (metadata only), table templates and the indicators published
by the per-series databases. Table contents are NOT stored here: raw grids stay in
``data/staging`` (Parquet) and normalised time series are built per series
(``armstat series``, ``data/series/<code>.duckdb``).

The database is rebuilt from scratch into a temporary file which then replaces the previous
one atomically, so a failed build never leaves a broken registry.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow as pa

from ..config import CENSUS_RESULTS, SQL_DIR, Paths
from ..extract.numbers import CUT_MARK
from ..extract.run import EXTRACTOR_VERSION
from ..series.registry import publication_series, series_rows, table_template

log = logging.getLogger(__name__)

BUILD_VERSION = "2"
TABLES = ("publication_types", "themes", "series", "publications", "publication_themes", "publication_items",
          "resources", "downloads", "files", "documents", "data_tables", "table_templates", "indicators")


def _exists(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def _has_parquet(d: Path) -> bool:
    return d.exists() and any(d.glob("*.parquet"))


def _sql_str(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def build_registry(paths: Paths) -> dict:
    target = paths.registry
    tmp = target.with_suffix(".duckdb.tmp")
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    try:
        con.execute((SQL_DIR / "registry_schema.sql").read_text(encoding="utf-8"))
        _load_catalog(con, paths.catalog)
        _load_files(con, paths)
        _load_content(con, paths)
        load_indicators(con, paths)
        con.execute((SQL_DIR / "registry_views.sql").read_text(encoding="utf-8"))
        apply_comments(con, "registry")
        stats = table_counts(con)
        info = {
            "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "build_version": BUILD_VERSION,
            "extractor_version": EXTRACTOR_VERSION,
            "source": "https://armstat.am/en/?nid=82, census section "
                      + ", ".join(f"?nid={index}" for index, _ in CENSUS_RESULTS.values()),
            **{f"rows.{k}": str(v) for k, v in stats.items()},
        }
        con.executemany("INSERT INTO build_info VALUES (?, ?)", list(info.items()))
        con.execute("CHECKPOINT")
    finally:
        con.close()
    tmp.replace(target)
    log.info("registry written to %s", target)
    return stats


def _load_series(con: duckdb.DuckDBPyConnection) -> None:
    rows = series_rows()
    con.executemany(
        "INSERT INTO series VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(r["code"], r["name_hy"], r["name_ru"], r["name_en"], r["frequency"], r["kind"], r["title_regex"],
          bool(r.get("series_db")), r.get("note")) for r in rows],
    )
    pubs = con.execute("SELECT pub_id, coalesce(title_en, page_title_en), coalesce(title_hy, page_title_hy) "
                       "FROM _pub").fetchall()
    ps = publication_series([{"pub_id": p, "title_en": en, "title_hy": hy} for p, en, hy in pubs])
    con.register("_pubser_arrow", pa.Table.from_pylist(ps, schema=pa.schema([
        ("pub_id", pa.int32()), ("series_code", pa.string()), ("period_type", pa.string()),
        ("period_start", pa.date32()), ("period_end", pa.date32()), ("period_label", pa.string())])))
    con.execute("CREATE TEMP TABLE _pubser AS SELECT * FROM _pubser_arrow")
    con.unregister("_pubser_arrow")


def _load_catalog(con: duckdb.DuckDBPyConnection, cat: Path) -> None:
    def jl(name: str) -> str:
        return _sql_str(cat / name)

    con.execute(f"""
        INSERT INTO publication_types
        SELECT type_id, name_hy, name_ru, name_en
        FROM read_json({jl('types.jsonl')}, format='newline_delimited',
             columns={{type_id:'INTEGER', name_hy:'VARCHAR', name_ru:'VARCHAR', name_en:'VARCHAR'}})
    """)
    con.execute(f"""
        INSERT INTO themes
        SELECT theme_code, name_hy, name_ru, name_en
        FROM read_json({jl('themes.jsonl')}, format='newline_delimited',
             columns={{theme_code:'VARCHAR', name_hy:'VARCHAR', name_ru:'VARCHAR', name_en:'VARCHAR'}})
    """)
    con.execute(f"""
        CREATE TEMP TABLE _pub AS
        SELECT * FROM read_json({jl('publications.jsonl')}, format='newline_delimited',
             columns={{pub_id:'INTEGER', year:'SMALLINT', published_date:'DATE', type_id:'INTEGER',
                       title_hy:'VARCHAR', title_ru:'VARCHAR', title_en:'VARCHAR',
                       page_title_hy:'VARCHAR', page_title_ru:'VARCHAR', page_title_en:'VARCHAR',
                       url_hy:'VARCHAR', url_ru:'VARCHAR', url_en:'VARCHAR', not_in_year_listing:'BOOLEAN'}})
    """)
    con.execute(f"""
        CREATE TEMP TABLE _items AS
        SELECT * FROM read_json({jl('items.jsonl')}, format='newline_delimited',
             columns={{pub_id:'INTEGER', item_no:'INTEGER', label_hy:'VARCHAR', label_ru:'VARCHAR',
                       label_en:'VARCHAR', section_code:'VARCHAR'}})
    """)
    con.execute(f"""
        CREATE TEMP TABLE _res AS
        SELECT * FROM read_json({jl('resources.jsonl')}, format='newline_delimited',
             columns={{pub_id:'INTEGER', item_no:'INTEGER', link_no:'INTEGER', lang:'VARCHAR', url:'VARCHAR',
                       icon:'VARCHAR', icon_format:'VARCHAR'}})
    """)
    _load_series(con)
    con.execute("""
        INSERT INTO publication_items
        SELECT pub_id, item_no,
               nullif(label_hy, ''),
               -- the site falls back to Armenian (ru version) or Russian (en version) when a
               -- translation is missing: such labels are stored as NULL
               CASE WHEN regexp_matches(label_ru, '[\\x{0531}-\\x{0587}]')
                         AND NOT regexp_matches(label_ru, '[\\x{0400}-\\x{04FF}]') THEN NULL
                    ELSE nullif(label_ru, '') END,
               CASE WHEN regexp_matches(label_en, '[\\x{0400}-\\x{04FF}\\x{0531}-\\x{0587}]') THEN NULL
                    ELSE nullif(label_en, '') END,
               sc AS section_code,
               CASE WHEN sc IS NULL THEN NULL ELSE len(string_split(sc, '.')) END AS depth
        FROM (
            -- census volumes carry the number of the table ("Աղյուսակ 5.2-1 ...") in the catalog
            SELECT * EXCLUDE (section_code),
                   coalesce(nullif(section_code, ''),
                            nullif(regexp_extract(coalesce(nullif(label_ru, ''), label_hy, label_en),
                                                  '^\\s*(\\d+(\\.\\d+)*)\\.?\\s', 1), '')) AS sc
            FROM _items)
        ORDER BY pub_id, item_no
    """)
    con.execute("""
        INSERT INTO resources
        SELECT row_number() OVER (ORDER BY pub_id, item_no, link_no) AS resource_id,
               pub_id, item_no, link_no, lang, url,
               regexp_extract(url, '[^/]+$') AS file_name,
               lower(nullif(regexp_extract(regexp_extract(url, '[^/]+$'), '\\.([A-Za-z0-9]+)$', 1), ''))
                   AS extension,
               icon_format
        FROM _res
    """)
    con.execute("""
        INSERT INTO publications
        SELECT p.pub_id, coalesce(ps.series_code, 'other'), p.year, p.published_date,
               ps.period_type, ps.period_start, ps.period_end, ps.period_label, p.type_id,
               coalesce(p.title_hy, p.page_title_hy), coalesce(p.title_ru, p.page_title_ru),
               coalesce(p.title_en, p.page_title_en),
               coalesce(p.url_hy, 'https://armstat.am/am/?nid=82&id=' || p.pub_id),
               coalesce(p.url_ru, 'https://armstat.am/ru/?nid=82&id=' || p.pub_id),
               coalesce(p.url_en, 'https://armstat.am/en/?nid=82&id=' || p.pub_id),
               NOT coalesce(p.not_in_year_listing, false),
               (SELECT count(*) FROM _items i WHERE i.pub_id = p.pub_id),
               (SELECT count(*) FROM _res r WHERE r.pub_id = p.pub_id),
               (SELECT list(DISTINCT r.lang ORDER BY r.lang) FROM _res r WHERE r.pub_id = p.pub_id),
               (SELECT list(DISTINCT r.icon_format ORDER BY r.icon_format) FROM _res r
                 WHERE r.pub_id = p.pub_id AND r.icon_format IS NOT NULL)
        FROM _pub p
        LEFT JOIN _pubser ps USING (pub_id)
        ORDER BY p.pub_id
    """)
    con.execute(f"""
        INSERT INTO publication_themes
        SELECT DISTINCT pub_id, theme_code
        FROM read_json({jl('publication_themes.jsonl')}, format='newline_delimited',
             columns={{pub_id:'INTEGER', theme_code:'VARCHAR'}})
    """)


def _load_files(con: duckdb.DuckDBPyConnection, paths: Paths) -> None:
    downloads = paths.catalog / "downloads.jsonl"
    if _exists(downloads):
        con.execute(f"""
            INSERT INTO downloads
            SELECT url, ok, http_status, size, sha256, detected_type, content_type, content_length,
                   last_modified, etag, fetched_at, local_path, error
            FROM read_json({_sql_str(downloads)}, format='newline_delimited',
                 columns={{url:'VARCHAR', ok:'BOOLEAN', http_status:'INTEGER', size:'BIGINT', sha256:'VARCHAR',
                           detected_type:'VARCHAR', content_type:'VARCHAR', content_length:'BIGINT',
                           last_modified:'VARCHAR', etag:'VARCHAR', fetched_at:'TIMESTAMP',
                           local_path:'VARCHAR', error:'VARCHAR'}})
        """)
    inventory = paths.data / "work" / "files.jsonl"
    if _exists(inventory):
        con.execute(f"""
            INSERT INTO files
            SELECT row_number() OVER (ORDER BY url, member_path) AS file_id,
                   url, member_path,
                   CASE WHEN member_path = '' THEN regexp_extract(url, '[^/]+$')
                        ELSE regexp_extract(member_path, '[^/!]+$') END AS file_name,
                   format, size, sha256, local_path
            FROM read_json({_sql_str(inventory)}, format='newline_delimited',
                 columns={{url:'VARCHAR', member_path:'VARCHAR', local_path:'VARCHAR', format:'VARCHAR',
                           size:'BIGINT', sha256:'VARCHAR'}})
        """)


def _load_content(con: duckdb.DuckDBPyConnection, paths: Paths) -> None:
    st = paths.staging

    def pq(name: str) -> str:
        return _sql_str(st / name / "*.parquet")

    if not _has_parquet(st / "documents"):
        log.warning("no staging data: document and table metadata stay empty (run `armstat extract`)")
        return
    # Several parts may contain the same sha256 (re-runs, new extractor versions): keep the
    # latest extraction run per file; all other datasets are joined on (sha256, run_id).
    con.execute(f"""
        CREATE TEMP TABLE _docs AS
        SELECT * FROM read_parquet({pq('documents')})
        QUALIFY row_number() OVER (PARTITION BY sha256 ORDER BY extracted_at DESC,
                                   status = 'ok' DESC) = 1
    """)
    has = {name: _has_parquet(st / name) for name in ("pages", "tables", "cells")}
    script_sql = "SELECT NULL::VARCHAR AS sha256, 0 AS hy, 0 AS ru, 0 AS en, 0 AS total WHERE false"
    if has["pages"]:
        script_sql = f"""
            SELECT p.sha256,
                   sum(length(regexp_replace(p.text, '[^\\x{{0531}}-\\x{{0587}}]', '', 'g'))) AS hy,
                   sum(length(regexp_replace(p.text, '[^\\x{{0400}}-\\x{{04FF}}]', '', 'g'))) AS ru,
                   sum(length(regexp_replace(p.text, '[^A-Za-z]', '', 'g'))) AS en,
                   sum(length(regexp_replace(p.text,
                       '[^A-Za-z\\x{{0400}}-\\x{{04FF}}\\x{{0531}}-\\x{{0587}}]', '', 'g'))) AS total
            FROM read_parquet({pq('pages')}) p JOIN _docs d USING (sha256, run_id)
            GROUP BY p.sha256"""
    con.execute(f"""
        INSERT INTO documents
        SELECT d.sha256, d.run_id, d.format, d.extractor, d.extractor_version, d.status, d.error, d.n_pages,
               d.n_sheets, d.n_tables, d.n_chars, d.text_fixes, d.scanned_pages,
               CASE
                   WHEN s.total IS NULL OR s.total = 0 THEN 'none'
                   WHEN s.hy >= 0.6 * s.total THEN 'hy'
                   WHEN s.ru >= 0.6 * s.total THEN 'ru'
                   WHEN s.en >= 0.6 * s.total THEN 'en'
                   ELSE 'mixed'
               END AS text_script,
               d.meta_json::JSON, d.extracted_at::TIMESTAMP
        FROM _docs d
        LEFT JOIN ({script_sql}) s USING (sha256)
    """)
    if not has["tables"]:
        return
    # the publication a file belongs to: the earliest one that links to it. A link given by several
    # publications counts for the one whose last month is in its file name, if any: the page of
    # January-May 2014 links to the archive of June, "sv_06_2014a.7z"
    con.execute("""
        CREATE TEMP TABLE _file_pub AS
        WITH links AS (
            SELECT r.url,
                   coalesce(min(r.pub_id) FILTER (WHERE regexp_matches(r.file_name,
                                '(^|[^0-9])0?' || month(p.period_end) || '_(20)?' || strftime(p.period_end, '%y')
                                || '([^0-9]|$)')),
                            min(r.pub_id)) AS pub_id
            FROM resources r LEFT JOIN publications p USING (pub_id)
            GROUP BY r.url
        )
        SELECT f.sha256, min(l.pub_id) AS pub_id, arg_min(f.file_name, f.file_id) AS file_name
        FROM files f JOIN links l USING (url)
        GROUP BY f.sha256
    """)
    con.execute(f"""
        CREATE TEMP TABLE _tables AS
        SELECT row_number() OVER (ORDER BY t.sha256, t.table_no) AS table_id, t.*,
               fp.pub_id, fp.file_name, p.series_code, doc.text_script,
               CASE WHEN doc.format IN ('xls', 'xlsx') THEN 1 WHEN doc.format IN ('doc', 'docx', 'rtf') THEN 2
                    ELSE 3 END AS format_rank
        FROM (SELECT t.* FROM read_parquet({pq('tables')}) t JOIN _docs d USING (sha256, run_id)) t
        LEFT JOIN _file_pub fp USING (sha256)
        LEFT JOIN publications p ON p.pub_id = fp.pub_id
        LEFT JOIN documents doc ON doc.sha256 = t.sha256
    """)
    # header text, row labels and numeric cell counts from the raw grids
    if has["cells"]:
        con.execute(f"""
            CREATE TEMP TABLE _grid AS
            WITH c AS (
                SELECT t.table_id, c."row", c.col, c.number,
                       regexp_replace(trim(CASE WHEN c.number IS NULL THEN c.text ELSE rtrim(c.text, '{CUT_MARK}') END),
                                      '\\s+', ' ', 'g') AS txt,
                       list_contains(t.header_rows, c."row") AS is_header,
                       list_contains(t.stub_cols, c.col) AND c."row" >= t.first_data_row
                           AND c.number IS NULL AS is_stub
                FROM read_parquet({pq('cells')}) c
                JOIN _tables t ON t.sha256 = c.sha256 AND t.run_id = c.run_id AND t.table_no = c.table_no
            ),
            hdr AS (  -- distinct header texts in reading order
                SELECT table_id, txt, min("row" * 100000 + col) AS pos FROM c WHERE is_header
                GROUP BY table_id, txt
            )
            SELECT n.table_id, h.header_text, n.row_labels, n.n_numbers
            FROM (SELECT table_id,
                         left(string_agg(txt, ' | ' ORDER BY "row", col) FILTER (WHERE is_stub), 2000) AS row_labels,
                         count(*) FILTER (WHERE number IS NOT NULL) AS n_numbers
                  FROM c GROUP BY table_id) n
            LEFT JOIN (SELECT table_id, left(string_agg(txt, ' | ' ORDER BY pos), 2000) AS header_text
                       FROM hdr GROUP BY table_id) h USING (table_id)
        """)
    else:
        con.execute("CREATE TEMP TABLE _grid (table_id BIGINT, header_text VARCHAR, row_labels VARCHAR, "
                    "n_numbers BIGINT)")
    # table templates (Python: title normalisation + hashing)
    rows = con.execute("""
        SELECT table_id, coalesce(series_code, 'other'), text_script, file_name, sheet_name,
               coalesce(nullif(trim(title), ''), caption)
        FROM _tables""").fetchall()
    tmpl = []
    for table_id, series_code, script, file_name, sheet_name, title in rows:
        t = table_template(series_code, script, file_name, sheet_name, title)
        tmpl.append({"table_id": table_id, **t})
    con.register("_tmpl_arrow", pa.Table.from_pylist(tmpl, schema=pa.schema([
        ("table_id", pa.int64()), ("section_key", pa.string()), ("sheet_key", pa.string()),
        ("title_norm", pa.string()), ("template_id", pa.string())])))
    con.execute("CREATE TEMP TABLE _tmpl AS SELECT * FROM _tmpl_arrow")
    con.unregister("_tmpl_arrow")
    # primary format of a publication and script: the best one (Excel > Word > PDF) among those that
    # hold at least a third of the numbers of the richest one. Some issues come as a PDF with all
    # tables and a set of Word files with only the cover and contacts (the tables are embedded
    # objects), or with an Excel file for one section only: those formats do not count.
    con.execute("""
        CREATE TEMP TABLE _primary_rank AS
        WITH f AS (
            SELECT t.pub_id, t.text_script, t.format_rank, sum(coalesce(g.n_numbers, 0)) AS nums
            FROM _tables t LEFT JOIN _grid g USING (table_id)
            GROUP BY ALL
        )
        SELECT pub_id, text_script,
               coalesce(min(format_rank) FILTER (WHERE nums > 0 AND 3 * nums >= max_nums),
                        min(format_rank)) AS best_rank
        FROM (SELECT *, max(nums) OVER (PARTITION BY pub_id, text_script) AS max_nums FROM f)
        GROUP BY ALL
    """)
    con.execute("""
        INSERT INTO data_tables
        SELECT t.table_id, t.sha256, t.table_no, t.pub_id, coalesce(t.series_code, 'other'), m.template_id,
               t.format_rank = (SELECT r.best_rank FROM _primary_rank r
                                WHERE r.pub_id IS NOT DISTINCT FROM t.pub_id
                                  AND r.text_script IS NOT DISTINCT FROM t.text_script),
               t.source, t.sheet_name, t.page_no, t.hidden, t.n_rows, t.n_cols, t.n_cells,
               regexp_replace(trim(t.title), '\\s+', ' ', 'g'),
               regexp_replace(trim(t.caption), '\\s+', ' ', 'g'),
               regexp_replace(trim(t.unit), '\\s+', ' ', 'g'),
               g.header_text, g.row_labels, coalesce(g.n_numbers, 0), t.quality
        FROM _tables t
        LEFT JOIN _tmpl m USING (table_id)
        LEFT JOIN _grid g USING (table_id)
        ORDER BY t.table_id
    """)
    con.execute("""
        INSERT INTO table_templates
        SELECT m.template_id,
               any_value(coalesce(t.series_code, 'other')),
               any_value(t.text_script),
               any_value(m.section_key),
               any_value(m.sheet_key),
               any_value(m.title_norm),
               arg_max(regexp_replace(trim(coalesce(nullif(trim(t.title), ''), t.caption)), '\\s+', ' ', 'g'),
                       p.period_end),
               mode(regexp_replace(trim(t.unit), '\\s+', ' ', 'g')),
               count(*),
               count(*) FILTER (WHERE d.is_primary),
               count(DISTINCT t.pub_id),
               min(p.period_end),
               max(p.period_end)
        FROM _tables t
        JOIN _tmpl m USING (table_id)
        JOIN data_tables d USING (table_id)
        LEFT JOIN publications p ON p.pub_id = t.pub_id
        GROUP BY m.template_id
    """)


def load_indicators(con: duckdb.DuckDBPyConnection, paths: Paths) -> None:
    """Collect indicator metadata from the per-series databases (data/series/*.duckdb)."""
    con.execute("DELETE FROM indicators")
    for db in sorted(paths.series_dbs.glob("*.duckdb")):
        alias = "s_" + db.stem.replace("-", "_")
        try:
            con.execute(f"ATTACH {_sql_str(db)} AS {alias} (READ_ONLY)")
        except duckdb.Error as exc:
            log.warning("cannot attach %s: %s", db, exc)
            continue
        try:
            con.execute(f"""
                INSERT INTO indicators
                SELECT * FROM {alias}.indicator_summary
            """)
        except duckdb.Error as exc:
            log.warning("no indicator summary in %s: %s", db, exc)
        finally:
            con.execute(f"DETACH {alias}")


def apply_comments(con: duckdb.DuckDBPyConnection, database: str, lang: str = "en") -> None:
    """Store English descriptions as DuckDB comments (visible in duckdb_tables/duckdb_columns)."""
    d = json.loads((SQL_DIR / "dictionary.json").read_text(encoding="utf-8"))[database]

    def q(s: str) -> str:
        return "'" + s.replace("'", "''") + "'"

    for table, meta in d["tables"].items():
        con.execute(f"COMMENT ON TABLE {table} IS {q(meta[lang])}")
        for col, cmeta in meta["columns"].items():
            con.execute(f'COMMENT ON COLUMN {table}."{col}" IS {q(cmeta[lang])}')
    for view, meta in d.get("views", {}).items():
        con.execute(f"COMMENT ON VIEW {view} IS {q(meta[lang])}")


def table_counts(con: duckdb.DuckDBPyConnection, tables: tuple[str, ...] = TABLES) -> dict[str, int]:
    return {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}


def registry_stats(paths: Paths) -> dict:
    con = duckdb.connect(str(paths.registry), read_only=True)
    try:
        out: dict = {"tables": table_counts(con)}
        out["publications_by_series"] = dict(con.execute(
            "SELECT series_code, count(*) FROM publications GROUP BY 1 ORDER BY 2 DESC").fetchall())
        out["files_by_format"] = dict(con.execute(
            "SELECT format, count(*) FROM files GROUP BY 1 ORDER BY 2 DESC").fetchall())
        out["documents_by_status"] = dict(con.execute(
            "SELECT status, count(*) FROM documents GROUP BY 1 ORDER BY 2 DESC").fetchall())
        out["build_info"] = dict(con.execute("SELECT key, value FROM build_info WHERE key NOT LIKE 'rows.%'")
                                 .fetchall())
        return out
    finally:
        con.close()
