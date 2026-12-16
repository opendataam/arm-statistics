"""Extract page text and ruled tables from PDF files with PyMuPDF.

* Text is assembled span by span so legacy-font fragments (ArmSCII-8, cp1251) can be
  repaired individually (see :mod:`armstat.extract.textfix`).
* Tables are detected with ``page.find_tables()`` (ruling-line strategy). On pages where no
  ruled table holds data, tables set as aligned text without ruling lines are read from the
  words of the page (:mod:`armstat.extract.stream`); ruled header strips without data inside
  such a table (a row of column numbers) become part of it.
* Scanned pages (no text layer) are flagged; no OCR is performed.
"""

from __future__ import annotations

import logging
import statistics
from pathlib import Path

from .grid import Grid, make_cell, normalise
from .stream import StreamTable, find_stream_tables
from .textfix import fix_cell_text, fix_text, is_legacy_armenian_font, is_legacy_cyrillic_font

log = logging.getLogger(__name__)

MAX_PAGES_FOR_TABLES = 400
MIN_RULED_OBSERVATIONS = 4  # a ruled table with fewer numbers is a header strip, not data


def _page_text(page) -> tuple[str, int, set[str], list[tuple]]:
    """Page text, number of repaired spans, fonts and the spans of legacy Armenian and Cyrillic
    fonts with their decoded text [(bbox, raw, decoded)] - table cells lose the fonts and need them."""
    d = page.get_text("dict", sort=False)
    # text comes in the coordinates of the unrotated page, tables in those of the displayed one
    rotate = page.rotation_matrix if page.rotation else None
    fixes = 0
    fonts: set[str] = set()
    legacy: list[tuple] = []
    lines_out = []
    for block in d.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            parts = []
            for span in line.get("spans", []):
                font = span.get("font", "")
                fonts.add(font)
                raw = span.get("text", "")
                t, fx = fix_text(raw, font)
                fixes += fx is not None
                if fx and raw.strip() and (is_legacy_armenian_font(font) or is_legacy_cyrillic_font(font)):
                    bbox = span.get("bbox", (0, 0, 0, 0))
                    if rotate is not None:
                        import pymupdf

                        bbox = tuple(pymupdf.Rect(bbox) * rotate)
                    legacy.append((tuple(bbox), raw.strip(), t.strip()))
                parts.append(t)
            text = "".join(parts)
            if text.strip():
                lines_out.append(text.rstrip())
        lines_out.append("")
    return "\n".join(lines_out).strip(), fixes, fonts, legacy


def _spans_in(legacy: list[tuple], bbox) -> list[tuple[str, str]]:
    """(raw, decoded) of the legacy-font spans that lie in ``bbox``, and of their words.

    A span may run over several cells ("Î³Õ³Ùµ ÊÝÓáñ" = "Կաղամբ Խնձոր" over two columns), so a
    span belongs to every cell it overlaps by a tenth of its area; its words are given too, since
    the decoding keeps the words of the span (one character for one character).
    """
    x0, y0, x1, y1 = bbox
    out = []
    for (sx0, sy0, sx1, sy1), raw, fixed in legacy:
        ix, iy = min(x1, sx1) - max(x0, sx0), min(y1, sy1) - max(y0, sy0)
        if ix <= 0 or iy <= 0:
            continue
        cx, cy = (sx0 + sx1) / 2, (sy0 + sy1) / 2
        inside = x0 - 1 <= cx <= x1 + 1 and y0 - 1 <= cy <= y1 + 1
        if not inside and ix * iy < 0.1 * max((sx1 - sx0) * (sy1 - sy0), 1e-6):
            continue
        out.append((raw, fixed))
        raw_words, fixed_words = raw.split(), fixed.split()
        if len(raw_words) > 1 and len(raw_words) == len(fixed_words):
            out.extend(zip(raw_words, fixed_words, strict=True))
    return out


def _table_to_grid(tab, page_no: int, caption: str | None, legacy: list[tuple] | None = None) -> Grid:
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
            spans = _spans_in(legacy, bbox) if legacy else []
            text = fix_cell_text(text, spans) if spans else fix_text(text)[0]
            x1, y1 = bbox[2], bbox[3]
            cs = 1
            while k + cs < n_cols and col_x[k + cs] is not None and col_x[k + cs] < x1 - 1:
                cs += 1
            rs = 1
            while i + rs < len(rows) and row_y[i + rs] < y1 - 1:
                rs += 1
            grid.cells.append(make_cell(i, k, text, text, row_span=rs, col_span=cs))
    return grid


def _caption(page, bbox, legacy: list[tuple]) -> str | None:
    """Text in the 60pt above a table."""
    try:
        clip = (0, max(0, bbox[1] - 60), page.rect.width, bbox[1])
        above = " ".join(page.get_text("text", clip=clip).split())
        return fix_cell_text(above, _spans_in(legacy, clip)) or None
    except Exception:
        return None


def _decode(raw: str, bbox, legacy: list[tuple]) -> str:
    spans = _spans_in(legacy, bbox) if legacy else []
    return (fix_cell_text(raw, spans) if spans else fix_text(raw)[0]).strip()


def _stream_to_grid(t: StreamTable, page_no: int, legacy: list[tuple]) -> Grid:
    caption = _decode(t.caption, t.caption_bbox, legacy) or None if t.caption else None
    grid = Grid(source="pdf", page_no=page_no, caption=caption)
    for r, row in enumerate(t.rows):
        for c in row:
            text = _decode(c.text, c.bbox, legacy)
            if text:
                grid.cells.append(make_cell(r, c.col, text, text, row_span=c.row_span, col_span=c.col_span))
    return grid


def _has_data(grid: Grid) -> bool:
    try:
        return len(normalise(grid).observations) >= MIN_RULED_OBSERVATIONS
    except Exception:
        return True


def _inside(inner: tuple, outer: tuple) -> bool:
    """``inner`` lies mostly (60% of its area) in ``outer``."""
    w = min(inner[2], outer[2]) - max(inner[0], outer[0])
    h = min(inner[3], outer[3]) - max(inner[1], outer[1])
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    return w > 0 and h > 0 and w * h >= 0.6 * max(area, 1e-6)


def _with_stream_tables(page, page_no: int, ruled: list[tuple[tuple, Grid]], legacy: list[tuple]) -> list[Grid]:
    """The ruled tables of a page, plus the tables without ruling lines when no ruled table holds
    data. A ruled table without data inside a stream table (its header strip) is dropped."""
    if any(_has_data(g) for _, g in ruled):
        return [g for _, g in ruled]
    try:
        stream = find_stream_tables(page)
    except Exception as exc:
        log.debug("stream tables failed on p%d: %s", page_no, exc)
        stream = []
    found = [(t.bbox, _stream_to_grid(t, page_no, legacy)) for t in stream]
    found = [(b, g) for b, g in found if g.cells and _has_data(g)]
    if not found:
        return [g for _, g in ruled]
    kept = [(b, g) for b, g in ruled if not any(_inside(b, sb) for sb, _ in found)]
    out = kept + found
    return [g for _, g in sorted(out, key=lambda bg: (bg[0][1], bg[0][0]))]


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
            text, fixes, fonts, legacy = _page_text(page)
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
                ruled: list[tuple[tuple, Grid]] = []
                for tab in found.tables:
                    grid = _table_to_grid(tab, i + 1, _caption(page, tab.bbox, legacy), legacy)
                    if grid.cells:
                        ruled.append((tuple(tab.bbox), grid))
                grids.extend(_with_stream_tables(page, i + 1, ruled, legacy))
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
