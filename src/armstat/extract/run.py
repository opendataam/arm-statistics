"""Run content extraction for all content files and write Parquet staging files.

Extraction is keyed by file content (SHA-256): identical files linked from several
publications are processed once. The step is incremental: files whose SHA-256 is already
present in ``staging/documents`` are skipped (use ``--force`` to rebuild everything, or
bump ``EXTRACTOR_VERSION`` to re-process files extracted by an older version).

Staging datasets (``data/staging/<name>/part-*.parquet``):

    documents     one row per content file: status, counts, metadata
    pages         text per PDF page / spreadsheet sheet / Word document
    tables        one row per detected table (sheet, Word table, PDF table)
    cells         non-empty table cells with spans
    observations  numeric cells with row/column labels (heuristic normalisation)

A cell that holds several numbers ("2 45 7", "35\\n33") counts as numeric here, with its digits run
together, since the heuristics tell data from headings by it; the series databases leave it out
(:meth:`armstat.series.build.SeriesBuilder.single_numbers`), and so they do with a piece of a number that
a line of a PDF table cuts: its text has the mark "│" at the end ("101.│") in both datasets.
"""

from __future__ import annotations

import json
import logging
import shutil
import traceback
import uuid
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from tqdm import tqdm

from ..config import Paths
from ..filetypes import SPREADSHEETS
from ..unpack import load_inventory
from .grid import Grid, apply_comma_thousands, cell_record, close_spaced_numbers, normalise

log = logging.getLogger(__name__)

# Extractor version per format family: bump one to re-process only those files.
EXTRACTOR_VERSIONS = {"pdf": "19", "excel": "10", "word": "9"}
EXTRACTOR_VERSION = ",".join(f"{k}={v}" for k, v in sorted(EXTRACTOR_VERSIONS.items()))


def family(fmt: str) -> str:
    if fmt in ("xls", "xlsx"):
        return "excel"
    if fmt == "pdf":
        return "pdf"
    return "word"
DATASETS = ("documents", "pages", "tables", "cells", "observations")
LEGACY_WORD = {"doc", "rtf"}
SUPPORTED = {"pdf", "docx", "xls", "xlsx"} | LEGACY_WORD

SCHEMAS = {
    "documents": pa.schema([
        ("sha256", pa.string()), ("run_id", pa.string()), ("format", pa.string()), ("extractor", pa.string()),
        ("extractor_version", pa.string()), ("status", pa.string()), ("error", pa.string()),
        ("n_pages", pa.int32()), ("n_sheets", pa.int32()), ("n_tables", pa.int32()),
        ("n_chars", pa.int64()), ("text_fixes", pa.int32()), ("scanned_pages", pa.int32()),
        ("meta_json", pa.string()), ("extracted_at", pa.string()),
    ]),
    "pages": pa.schema([
        ("sha256", pa.string()), ("run_id", pa.string()), ("page_no", pa.int32()), ("kind", pa.string()), ("name", pa.string()),
        ("text", pa.string()), ("n_chars", pa.int32()), ("text_fixes", pa.int32()),
    ]),
    "tables": pa.schema([
        ("sha256", pa.string()), ("run_id", pa.string()), ("table_no", pa.int32()), ("source", pa.string()),
        ("sheet_name", pa.string()), ("page_no", pa.int32()), ("hidden", pa.bool_()),
        ("n_rows", pa.int32()), ("n_cols", pa.int32()), ("n_cells", pa.int32()), ("caption", pa.string()),
        ("title", pa.string()), ("unit", pa.string()), ("header_rows", pa.list_(pa.int32())),
        ("stub_cols", pa.list_(pa.int32())), ("first_data_row", pa.int32()),
        ("n_observations", pa.int32()), ("quality", pa.string()),
    ]),
    "cells": pa.schema([
        ("sha256", pa.string()), ("run_id", pa.string()), ("table_no", pa.int32()), ("row", pa.int32()), ("col", pa.int32()),
        ("text", pa.string()), ("number", pa.float64()), ("row_span", pa.int32()), ("col_span", pa.int32()),
    ]),
    "observations": pa.schema([
        ("sha256", pa.string()), ("run_id", pa.string()), ("table_no", pa.int32()), ("row", pa.int32()), ("col", pa.int32()),
        ("row_label", pa.string()), ("row_label_alt", pa.string()), ("row_group", pa.string()),
        ("row_label_inherited", pa.bool_()), ("col_label", pa.string()), ("value", pa.float64()),
        ("value_text", pa.string()),
    ]),
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _tables_rows(sha: str, run_id: str, grids: list[Grid], out: dict[str, list[dict]]) -> None:
    for no, g in enumerate(grids, start=1):
        if g.source == "pdf":
            close_spaced_numbers(g)
        apply_comma_thousands(g)  # before both the cells and the observations are taken
        try:
            n = normalise(g)
        except Exception as exc:  # never lose the raw table because of the heuristics
            log.debug("normalise failed %s/%d: %s", sha, no, exc)
            n = None
        out["tables"].append({
            "sha256": sha, "run_id": run_id, "table_no": no, "source": g.source, "sheet_name": g.name, "page_no": g.page_no,
            "hidden": g.hidden, "n_rows": g.n_rows, "n_cols": g.n_cols, "n_cells": len(g.cells),
            "caption": g.caption, "title": n.title if n else None, "unit": n.unit if n else None,
            "header_rows": n.header_rows if n else None, "stub_cols": n.stub_cols if n else None,
            "first_data_row": n.first_data_row if n else None,
            "n_observations": len(n.observations) if n else 0, "quality": n.quality if n else "error",
        })
        for c in g.cells:
            out["cells"].append({"sha256": sha, "run_id": run_id, "table_no": no, **cell_record(c)})
        if n:
            for o in n.observations:
                out["observations"].append({"sha256": sha, "run_id": run_id, "table_no": no, **o})


def extract_one(sha: str, fmt: str, path: Path) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {k: [] for k in DATASETS}
    run_id = uuid.uuid4().hex  # links all rows of this extraction run
    doc = {"sha256": sha, "run_id": run_id, "format": fmt, "extractor_version": EXTRACTOR_VERSIONS[family(fmt)],
           "status": "ok",
           "error": None, "n_pages": None, "n_sheets": None, "n_tables": 0, "n_chars": 0,
           "text_fixes": 0, "scanned_pages": None, "meta_json": None, "extracted_at": _now()}
    try:
        if fmt == "pdf":
            from .pdf import read_pdf

            doc["extractor"] = "pymupdf"
            pages, grids, meta = read_pdf(path)
            for p in pages:
                out["pages"].append({"sha256": sha, "run_id": run_id, "page_no": p["page_no"], "kind": "pdf_page", "name": None,
                                     "text": p["text"], "n_chars": p["n_chars"], "text_fixes": p["text_fixes"]})
            doc.update(n_pages=meta["n_pages"], text_fixes=meta["text_fixes"],
                       scanned_pages=meta["scanned_pages"])
            doc["meta_json"] = json.dumps({k: meta[k] for k in ("producer", "creator", "pdf_title", "fonts")},
                                          ensure_ascii=False)
        elif fmt in SPREADSHEETS:
            from .excel import read_excel, sheet_as_text

            doc["extractor"] = "openpyxl" if fmt == "xlsx" else "xlrd"
            grids, meta = read_excel(path, fmt)
            for no, g in enumerate(grids, start=1):
                text = sheet_as_text(g)
                out["pages"].append({"sha256": sha, "run_id": run_id, "page_no": no, "kind": "sheet", "name": g.name,
                                     "text": text, "n_chars": len(text), "text_fixes": None})
            doc.update(n_sheets=meta["n_sheets"], text_fixes=meta["text_fixes"])
        elif fmt == "docx":
            from .word import read_docx

            doc["extractor"] = "python-docx"
            paragraphs, grids, meta = read_docx(path)
            text = "\n".join(paragraphs)
            out["pages"].append({"sha256": sha, "run_id": run_id, "page_no": 1, "kind": "document", "name": None,
                                 "text": text, "n_chars": len(text), "text_fixes": meta["text_fixes"]})
            doc.update(text_fixes=meta["text_fixes"])
        else:
            raise ValueError(f"unsupported format {fmt}")
        _tables_rows(sha, run_id, grids, out)
        doc["n_tables"] = len(grids)
        doc["n_chars"] = sum(p["n_chars"] or 0 for p in out["pages"])
    except Exception as exc:
        doc["status"] = "error"
        doc["error"] = f"{type(exc).__name__}: {exc}"[:2000]
        log.debug(traceback.format_exc())
        for k in ("pages", "tables", "cells", "observations"):
            out[k] = []
    out["documents"].append(doc)
    return out


def _write_parts(staging: Path, rows: dict[str, list[dict]]) -> None:
    """A chunk has the same file name in all datasets: by it ``series.build.Context.staging_files`` finds
    the files of a document."""
    part = uuid.uuid4().hex[:12]
    for name in DATASETS:
        if not rows[name]:
            continue
        d = staging / name
        d.mkdir(parents=True, exist_ok=True)
        table = pa.Table.from_pylist(rows[name], schema=SCHEMAS[name])
        pq.write_table(table, d / f"part-{part}.parquet", compression="zstd")


def _process_chunk(staging: str, items: list[tuple[str, str, str]]) -> int:
    logging.getLogger("pymupdf").setLevel(logging.ERROR)
    rows: dict[str, list[dict]] = {k: [] for k in DATASETS}
    for sha, fmt, path in items:
        res = extract_one(sha, fmt, Path(path))
        for k in DATASETS:
            rows[k].extend(res[k])
    _write_parts(Path(staging), rows)
    return len(items)


def done_hashes(staging: Path, retry_errors: bool = False) -> set[str]:
    d = staging / "documents"
    if not d.exists() or not any(d.glob("*.parquet")):
        return set()
    import duckdb

    con = duckdb.connect()
    rows = con.execute(
        "SELECT DISTINCT sha256, format, extractor_version FROM read_parquet(?) "
        "WHERE (status = 'ok' OR NOT ?)",
        [str(d / "*.parquet"), retry_errors],
    ).fetchall()
    # a file is done when it was extracted by the current version of its format family
    # (legacy .doc files are stored with format 'doc' or 'docx' after conversion)
    return {sha for sha, fmt, ver in rows if ver == EXTRACTOR_VERSIONS[family(fmt or "")]}


def extract_all(paths: Paths, workers: int = 6, force: bool = False, only: str | None = None,
                limit: int | None = None, chunk_size: int = 25, retry_errors: bool = False) -> dict:
    staging = paths.staging
    if force and staging.exists():
        shutil.rmtree(staging)
    inventory = load_inventory(paths)
    by_sha: dict[str, tuple[str, Path]] = {}
    for rec in inventory:
        by_sha.setdefault(rec["sha256"], (rec["format"], paths.data / rec["local_path"]))
    done = done_hashes(staging, retry_errors)
    groups = {"pdf": {"pdf"}, "excel": SPREADSHEETS, "word": {"docx"} | LEGACY_WORD}
    allowed = groups[only] if only else SUPPORTED
    todo = [(sha, fmt, p) for sha, (fmt, p) in sorted(by_sha.items())
            if sha not in done and fmt in allowed]
    unsupported = sorted({fmt for fmt, _ in by_sha.values() if fmt not in SUPPORTED})
    # a file missing on disk keeps its earlier extraction: an error record would replace it
    missing = [sha for sha, _fmt, p in todo if not Path(p).exists()]
    if missing:
        log.warning("%d files missing on disk are skipped (earlier extractions stay)", len(missing))
        todo = [x for x in todo if x[0] not in set(missing)]
    if limit:
        todo = todo[:limit]
    log.info("content files: %d unique, %d done, %d to extract; unsupported formats: %s",
             len(by_sha), len(done), len(todo), unsupported)

    # Legacy Word files: convert to .docx first (LibreOffice, sequential batches).
    legacy = [(sha, p) for sha, fmt, p in todo if fmt in LEGACY_WORD]
    converted: dict[str, Path] = {}
    if legacy:
        from concurrent.futures import ThreadPoolExecutor

        from .word import convert_to_docx

        # several LibreOffice instances in parallel (each uses its own profile directory)
        batches = [legacy[i:i + 10] for i in range(0, len(legacy), 10)]
        with ThreadPoolExecutor(max(1, min(workers, 6))) as tex:
            futs = [tex.submit(convert_to_docx, b, paths.converted) for b in batches]
            for fut in tqdm(as_completed(futs), total=len(futs), desc="convert doc->docx"):
                converted.update(fut.result())
    items: list[tuple[str, str, str]] = []
    failed_conv: list[str] = []
    for sha, fmt, p in todo:
        if fmt in LEGACY_WORD:
            if sha in converted:
                items.append((sha, "docx", str(converted[sha])))
            else:
                failed_conv.append(sha)
        else:
            items.append((sha, fmt, str(p)))
    if failed_conv:
        _write_parts(staging, {**{k: [] for k in DATASETS}, "documents": [
            {"sha256": sha, "run_id": uuid.uuid4().hex, "format": "doc", "extractor": "libreoffice",
             "extractor_version": EXTRACTOR_VERSIONS["word"],
             "status": "error", "error": "conversion to docx failed", "n_pages": None, "n_sheets": None,
             "n_tables": 0, "n_chars": 0, "text_fixes": 0, "scanned_pages": None, "meta_json": None,
             "extracted_at": _now()} for sha in failed_conv]})

    # Interleave formats so chunks have similar cost.
    chunks = [items[i:i + chunk_size] for i in range(0, len(items), chunk_size)]
    processed = 0
    if workers <= 1:
        for ch in tqdm(chunks, desc="extract"):
            processed += _process_chunk(str(staging), ch)
    else:
        with ProcessPoolExecutor(workers) as ex:
            futs = [ex.submit(_process_chunk, str(staging), ch) for ch in chunks]
            for fut in tqdm(as_completed(futs), total=len(futs), desc="extract"):
                try:
                    processed += fut.result()
                except Exception as exc:
                    log.error("chunk failed: %s", exc)
    return {"unique_contents": len(by_sha), "already_done": len(done), "processed": processed,
            "missing_files": len(missing), "conversion_failed": len(failed_conv),
            "unsupported_formats": unsupported}
