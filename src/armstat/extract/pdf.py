"""Extract page text and ruled tables from PDF files with PyMuPDF.

* Text is assembled span by span so legacy-font fragments (ArmSCII-8, cp1251) can be
  repaired individually (see :mod:`armstat.extract.textfix`).
* Tables are detected with ``page.find_tables()`` (ruling-line strategy). Older PDFs
  without ruling lines yield text only.
* Scanned pages (no text layer) are flagged; no OCR is performed.
"""

from __future__ import annotations

import logging
import statistics
from pathlib import Path

from .grid import Grid, make_cell
from .textfix import fix_text

log = logging.getLogger(__name__)

MAX_PAGES_FOR_TABLES = 400


def _page_text(page) -> tuple[str, int, set[str]]:
    d = page.get_text("dict", sort=False)
    fixes = 0
    fonts: set[str] = set()
    lines_out = []
    for block in d.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            parts = []
            for span in line.get("spans", []):
                font = span.get("font", "")
                fonts.add(font)
                t, fx = fix_text(span.get("text", ""), font)
                fixes += fx is not None
                parts.append(t)
            text = "".join(parts)
            if text.strip():
                lines_out.append(text.rstrip())
        lines_out.append("")
    return "\n".join(lines_out).strip(), fixes, fonts


def _table_to_grid(tab, page_no: int, caption: str | None) -> Grid:
    grid = Grid(source="pdf", page_no=page_no, caption=caption)
    rows = tab.rows
    data = tab.extract()
    n_cols = tab.col_count
    # left edges of columns / top edges of rows, used to compute merged spans
    col_x = []
    for k in range(n_cols):
        xs = [r.cells[k][0] for r in rows if k < len(r.cells) and r.cells[k] is not None]
        col_x.append(statistics.median(xs) if xs else None)
    row_y = [r.bbox[1] for r in rows]
    for i, row in enumerate(rows):
        for k in range(min(n_cols, len(row.cells))):
            bbox = row.cells[k]
            if bbox is None:
                continue
            raw = data[i][k] if i < len(data) and k < len(data[i]) else None
            text = (raw or "").strip()
            if not text:
                continue
            text, _ = fix_text(text)
            x1, y1 = bbox[2], bbox[3]
            cs = 1
            while k + cs < n_cols and col_x[k + cs] is not None and col_x[k + cs] < x1 - 1:
                cs += 1
            rs = 1
            while i + rs < len(rows) and row_y[i + rs] < y1 - 1:
                rs += 1
            grid.cells.append(make_cell(i, k, text, text, row_span=rs, col_span=cs))
    return grid


def read_pdf(path: Path, find_tables: bool = True) -> tuple[list[dict], list[Grid], dict]:
    """Return (pages, tables, meta). pages: [{page_no, text, n_chars, text_fixes}]."""
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    if hasattr(pymupdf, "no_recommend_layout"):
        pymupdf.no_recommend_layout()  # silence the stdout notice printed by find_tables()
    doc = pymupdf.open(str(path))
    pages: list[dict] = []
    grids: list[Grid] = []
    total_fixes = 0
    all_fonts: set[str] = set()
    scanned = 0
    try:
        for i, page in enumerate(doc):
            text, fixes, fonts = _page_text(page)
            total_fixes += fixes
            all_fonts |= fonts
            if not text.strip() and page.get_images():
                scanned += 1
            pages.append({"page_no": i + 1, "text": text, "n_chars": len(text), "text_fixes": fixes})
            if find_tables and i < MAX_PAGES_FOR_TABLES:
                try:
                    found = page.find_tables()
                except Exception as exc:  # broken drawings
                    log.debug("find_tables failed on %s p%d: %s", path, i + 1, exc)
                    continue
                for tab in found.tables:
                    caption = None
                    try:
                        above = page.get_text("text", clip=(0, max(0, tab.bbox[1] - 60), page.rect.width,
                                                            tab.bbox[1])).strip()
                        caption = fix_text(" ".join(above.split()))[0] or None
                    except Exception:
                        pass
                    grid = _table_to_grid(tab, i + 1, caption)
                    if grid.cells:
                        grids.append(grid)
        meta = {
            "n_pages": doc.page_count,
            "text_fixes": total_fixes,
            "scanned_pages": scanned,
            "fonts": sorted(all_fonts)[:50],
            "producer": (doc.metadata or {}).get("producer"),
            "creator": (doc.metadata or {}).get("creator"),
            "pdf_title": (doc.metadata or {}).get("title"),
        }
    finally:
        doc.close()
    return pages, grids, meta
