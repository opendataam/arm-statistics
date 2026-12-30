"""Extract sheets from Excel workbooks (.xlsx via openpyxl, legacy .xls via xlrd)."""

from __future__ import annotations

import datetime as dt
import logging
import re
import warnings
import zipfile
from itertools import pairwise
from pathlib import Path

from .grid import Cell, Grid, make_cell
from .numbers import with_superscripts
from .textfix import fix_text

log = logging.getLogger(__name__)

MAX_CELLS_PER_SHEET = 2_000_000


def _cell_text(value: object) -> str | None:
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    return None


_MERGE_RE = re.compile(rb'<(?:\w+:)?mergeCell\s+ref="([A-Z]+)(\d+):([A-Z]+)(\d+)"')


def _col_index(letters: bytes) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ch - 64)
    return n


def _merged_ranges(zf: zipfile.ZipFile, sheet_path: str | None) -> dict[tuple[int, int], tuple[int, int]]:
    """Merged ranges from the sheet XML: {(row, col) 1-based of master: (row_span, col_span)}."""
    if not sheet_path:
        return {}
    try:
        xml = zf.read(sheet_path)
    except KeyError:
        return {}
    out = {}
    for c1, r1, c2, r2 in _MERGE_RE.findall(xml):
        r1i, r2i, c1i, c2i = int(r1), int(r2), _col_index(c1), _col_index(c2)
        out[(r1i, c1i)] = (r2i - r1i + 1, c2i - c1i + 1)
    return out


def read_xlsx(path: Path) -> tuple[list[Grid], dict]:
    """Read .xlsx in read-only (streaming) mode.

    Read-only mode is ~10x faster on Armstat workbooks, which often carry formatting for
    hundreds of thousands of empty cells; merged ranges are taken from the sheet XML.
    """
    import openpyxl
    from openpyxl.cell.rich_text import CellRichText, TextBlock

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # a file object bypasses openpyxl's extension check (.xls files that are really .xlsx)
        fh = open(path, "rb")  # noqa: SIM115 - closed in finally below
        # rich text: the number of a footnote is a digit of the value but for its superscript font
        wb = openpyxl.load_workbook(fh, data_only=True, read_only=True, rich_text=True)
    grids: list[Grid] = []
    fixes = 0
    try:
        with zipfile.ZipFile(path) as zf:
            for ws in wb.worksheets:
                if not hasattr(ws, "iter_rows"):  # chartsheet
                    continue
                merged = _merged_ranges(zf, getattr(ws, "_worksheet_path", None))
                grid = Grid(source="sheet", name=ws.title, hidden=ws.sheet_state != "visible")
                count = 0
                for row in ws.iter_rows():
                    for c in row:
                        v = getattr(c, "value", None)
                        parts = []
                        if isinstance(v, CellRichText):
                            parts = [(p.text, p.font is not None and p.font.vertAlign == "superscript")
                                     if isinstance(p, TextBlock) else (str(p), False) for p in v]
                            v = str(v)
                        if v is None or (isinstance(v, str) and not v.strip()):
                            continue
                        text = _cell_text(v)
                        if isinstance(v, str):
                            text, fx = fix_text(v)
                            fixes += fx is not None
                            text = _with_notes(text, v, parts)
                        rs, cs = merged.get((c.row, c.column), (1, 1))
                        grid.cells.append(make_cell(c.row - 1, c.column - 1,
                                                    v if not isinstance(v, str) else text, text,
                                                    row_span=rs, col_span=cs))
                        count += 1
                    if count > MAX_CELLS_PER_SHEET:
                        break
                grids.append(grid)
    finally:
        wb.close()
        fh.close()
    return grids, {"n_sheets": len(grids), "text_fixes": fixes}


def _with_notes(text: str, raw: str, parts: list[tuple[str, bool]]) -> str:
    """The text of a cell with the numbers of footnotes marked, when it is a figure with such a number.
    The marks are set after the legacy fonts are decoded: "¹ ³" would pass for letters."""
    marked = with_superscripts(parts) if any(sup for _, sup in parts) else raw
    return text if marked == raw else marked


def _xls_runs(book, sheet, row: int, col: int, text: str) -> list[tuple[str, bool]]:
    """The pieces of a text cell of an .xls file by font: (text, whether it is superscript)."""
    runs = [(0, None), *(sheet.rich_text_runlist_map.get((row, col)) or []), (len(text), None)]
    return [(text[a:b], font is not None and book.font_list[font].escapement == 1)
            for (a, font), (b, _) in pairwise(runs)]


def read_xls(path: Path) -> tuple[list[Grid], dict]:
    import xlrd

    try:
        book = xlrd.open_workbook(path, formatting_info=True, on_demand=True)
        has_fmt = True
    except NotImplementedError:
        book = xlrd.open_workbook(path, on_demand=True)
        has_fmt = False
    grids: list[Grid] = []
    fixes = 0
    for idx in range(book.nsheets):
        sh = book.sheet_by_index(idx)
        merged = {(r1, c1): (r2 - r1, c2 - c1) for r1, r2, c1, c2 in (sh.merged_cells if has_fmt else [])}
        grid = Grid(source="sheet", name=sh.name, hidden=bool(getattr(sh, "visibility", 0)))
        for r in range(sh.nrows):
            for k in range(sh.ncols):
                cell = sh.cell(r, k)
                if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    continue
                v = cell.value
                text = None
                if cell.ctype == xlrd.XL_CELL_TEXT:
                    if not v.strip():
                        continue
                    font = None
                    if has_fmt:
                        try:
                            font = book.font_list[book.xf_list[cell.xf_index].font_index].name
                        except (IndexError, AttributeError):
                            font = None
                    text, fx = fix_text(v, font)
                    fixes += fx is not None
                    if has_fmt:
                        text = _with_notes(text, v, _xls_runs(book, sh, r, k, v))
                    v = text
                elif cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        text = xlrd.xldate.xldate_as_datetime(v, book.datemode).isoformat()
                    except Exception:
                        text = str(v)
                    v = text
                elif cell.ctype == xlrd.XL_CELL_ERROR:
                    v = text = xlrd.error_text_from_code.get(v, "#ERR")
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    v = text = str(bool(v))
                rs, cs = merged.get((r, k), (1, 1))
                grid.cells.append(make_cell(r, k, v, text, row_span=rs, col_span=cs))
        grids.append(grid)
        book.unload_sheet(idx)
    return grids, {"n_sheets": book.nsheets, "text_fixes": fixes}


_BLOCK_TITLE_RE = re.compile(r"^\s*(աղյուսակ|table|таблица)\s*\d", re.I)


def split_stacked(grid: Grid) -> list[Grid]:
    """Split a sheet holding several tables one under another ("ԱՂՅՈՒՍԱԿ 1-1" ... "ԱՂՅՈՒՍԱԿ 1-2").

    A new block starts at a row whose first non-empty cell is a table title ("ԱՂՅՈՒՍԱԿ N",
    "TABLE N", "ТАБЛИЦА N") when numeric data rows have already been seen in the current block.
    """
    rows: dict[int, list] = {}
    for c in grid.cells:
        rows.setdefault(c.row, []).append(c)
    starts = [0]
    seen_data = False
    for r in sorted(rows):
        cells = sorted(rows[r], key=lambda c: c.col)
        nums = sum(1 for c in cells if c.number is not None)
        first_text = next((c.text for c in cells if c.text and c.number is None), "")
        if seen_data and nums == 0 and _BLOCK_TITLE_RE.match(first_text):
            starts.append(r)
            seen_data = False
        elif nums >= 2:
            seen_data = True
    if len(starts) == 1:
        return [grid]
    out = []
    bounds = starts + [max(rows) + 1]
    for a, b in zip(bounds, bounds[1:], strict=False):
        g = Grid(source=grid.source, name=grid.name, hidden=grid.hidden)
        for c in grid.cells:
            if a <= c.row < b:
                g.cells.append(Cell(row=c.row - a, col=c.col, text=c.text, number=c.number,
                                    row_span=min(c.row_span, b - c.row), col_span=c.col_span))
        if g.cells:
            out.append(g)
    return out


def read_excel(path: Path, fmt: str) -> tuple[list[Grid], dict]:
    grids, meta = read_xlsx(path) if fmt == "xlsx" else read_xls(path)
    split: list[Grid] = []
    for g in grids:
        split.extend(split_stacked(g))
    meta["n_tables_split"] = len(split) - len(grids)
    return split, meta


def sheet_as_text(grid: Grid) -> str:
    """Plain-text rendering of a sheet (tab separated) used for full-text search."""
    rows: dict[int, list[Cell]] = {}
    for c in grid.cells:
        rows.setdefault(c.row, []).append(c)
    lines = []
    for r in sorted(rows):
        lines.append("\t".join(c.text for c in sorted(rows[r], key=lambda x: x.col)))
    return "\n".join(lines)
