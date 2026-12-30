"""Reading the staging layer: only the files that hold the documents asked for are opened."""
import duckdb
import pytest

from armstat.config import Paths
from armstat.extract.run import DATASETS, _write_parts
from armstat.series.build import Context


def _doc(sha: str, run: str, text: str, tables: bool = True) -> dict[str, list[dict]]:
    key = {"sha256": sha, "run_id": run}
    at = {**key, "table_no": 1, "row": 2, "col": 1}
    return {**{name: [] for name in DATASETS},
            "documents": [{**key, "status": "ok"}],
            "pages": [{**key, "page_no": 1, "text": text}],
            "cells": [{**at, "row_span": 1, "col_span": 1, "text": text, "number": 7.0}] if tables else [],
            "observations": [{**at, "row_label": text, "col_label": "2025", "row_label_inherited": False,
                              "value": 7.0, "value_text": "7"}] if tables else []}


def _table(sha: str, run: str, table_id: int) -> dict:
    return {"sha256": sha, "run_id": run, "table_no": 1, "table_id": table_id}


@pytest.fixture
def ctx(tmp_path):
    paths = Paths(tmp_path)
    duckdb.connect(str(paths.registry)).close()
    # one chunk of two documents, one of a document extracted again, one of a document without tables
    a, b = _doc("a", "1", "milk"), _doc("b", "1", "eggs")
    _write_parts(paths.staging, {name: a[name] + b[name] for name in DATASETS})
    _write_parts(paths.staging, _doc("a", "2", "milk, corrected"))
    _write_parts(paths.staging, _doc("c", "1", "a text", tables=False))
    context = Context(paths, "x")
    yield context
    context.close()


def _damage_all_but(ctx: Context, dataset: str, sha: str, run: str) -> None:
    """Make every file without the document unreadable."""
    for p in (ctx.paths.staging / dataset).glob("*.parquet"):
        held = duckdb.sql("SELECT sha256, run_id FROM read_parquet(?)", params=[[str(p)]]).fetchall()
        if (sha, run) not in held:
            p.write_bytes(b"not a parquet file")


def test_only_the_files_of_the_documents_are_opened(ctx):
    for dataset in ("cells", "observations", "pages"):
        _damage_all_but(ctx, dataset, "b", "1")
    t = _table("b", "1", 5)
    assert [(c["table_id"], c["row"], c["col"], c["text"], c["number"]) for c in ctx.staging_cells([t])] == [
        (5, 2, 1, "eggs", 7.0)]
    assert [(o["table_id"], o["row_label"], o["value"]) for o in ctx.staging_observations([t])] == [(5, "eggs", 7.0)]
    assert ctx.staging_pages([t]) == {("b", 1): "eggs"}
    assert ctx.staging_labels([t]) == {5: {"rows": {2: "eggs"}, "cols": {1: "2025"}}}


def test_documents_of_several_files_and_runs(ctx):
    tables = [_table("a", "2", 1), _table("b", "1", 2)]
    assert [(c["table_id"], c["text"]) for c in ctx.staging_cells(tables)] == [(1, "milk, corrected"), (2, "eggs")]
    assert [c["text"] for c in ctx.staging_cells([_table("a", "1", 1)])] == ["milk"]


def test_a_document_without_tables(ctx):
    t = _table("c", "1", 3)
    assert ctx.staging_cells([t]) == [] == ctx.staging_observations([t])
    assert ctx.staging_labels([t]) == {}
    assert ctx.staging_pages([t]) == {("c", 1): "a text"}
    # and a document that was never extracted
    assert ctx.staging_pages([_table("d", "1", 4)]) == {}
