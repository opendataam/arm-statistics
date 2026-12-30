"""Extract page text and ruled tables from PDF files with PyMuPDF.

* Text is assembled span by span so legacy-font fragments (ArmSCII-8, cp1251, Mac-Cyrillic) can
  be repaired individually (see :mod:`armstat.extract.textfix`).
* Tables are detected with ``page.find_tables()`` (ruling-line strategy). On pages where no
  ruled table holds data, tables set as aligned text without ruling lines are read from the
  words of the page (:mod:`armstat.extract.stream`); ruled header strips without data inside
  such a table (a row of column numbers) become part of it.
* Scanned pages (no text layer) are flagged; no OCR is performed.
"""

from __future__ import annotations

import logging
import statistics
from dataclasses import replace
from pathlib import Path

from .glued import PageWords, RuledTable, separate_numbers
from .grid import Grid, make_cell, normalise
from .stream import StreamCell, StreamTable, _is_numbering, find_stream_tables
from .textfix import (
    fix_cell_text,
    fix_mac_cyrillic,
    fix_text,
    is_legacy_armenian_font,
    is_legacy_cyrillic_font,
    is_mac_cyrillic_font,
    mac_cyrillic_evidence,
)

log = logging.getLogger(__name__)

MAX_PAGES_FOR_TABLES = 400
MIN_RULED_OBSERVATIONS = 4  # a ruled table with fewer numbers is a header strip, not data


def _mac_cyrillic_doc(doc) -> bool:
    """Whether the Baltica fonts of Mac origin (BalticaPlain, BalticaBold, BalticaItalic) hold
    Mac-Cyrillic in this document: yes, unless their text reads better as cp1251 (one Windows
    document has a cp1251 "BalticaBold")."""
    evidence = 0
    for page in doc:
        if not any(is_mac_cyrillic_font(f[3]) for f in page.get_fonts()):
            continue
        for block in page.get_text("dict", sort=False).get("blocks", []):
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    if is_mac_cyrillic_font(span.get("font")) and any(ord(c) > 0x7F for c in span.get("text", "")):
                        evidence += mac_cyrillic_evidence(span["text"])
                        if evidence >= 1000:
                            return True
    return evidence >= 0


def _page_text(page, mac_cyrillic: bool = False) -> tuple[str, int, set[str], list[tuple]]:
    """Page text, number of repaired spans, fonts and the spans of legacy Armenian and Cyrillic
    fonts with their decoded text [(bbox, raw, decoded)] - table cells lose the fonts and need them.
    With ``mac_cyrillic`` the Baltica fonts of Mac origin are decoded as Mac-Cyrillic."""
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
                mac = mac_cyrillic and is_mac_cyrillic_font(font)
                t, fx = fix_mac_cyrillic(raw) if mac else fix_text(raw, font)
                fixes += fx is not None
                if fx and raw.strip() and (mac or is_legacy_armenian_font(font) or is_legacy_cyrillic_font(font)):
                    bbox = span.get("bbox", (0, 0, 0, 0))
                    if rotate is not None:
                        import pymupdf

                        bbox = tuple(pymupdf.Rect(bbox) * rotate)
                    if mac:  # table cells expand the ligatures "ﬂ" ("я") and "ﬁ" ("ё")
                        raw = raw.replace("\ufb02", "fl").replace("\ufb01", "fi")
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


def _separate_numbers(tab, grid: Grid, words: PageWords, legacy: list[tuple]) -> None:
    """Give the numbers run together in the cells of a ruled table cells of their own
    (:mod:`armstat.extract.glued`)."""
    boxes = {(i, k): tuple(b) for i, row in enumerate(tab.rows) for k, b in enumerate(row.cells) if b is not None}
    before = [replace(c) for c in grid.cells]
    try:
        separate_numbers(RuledTable(grid, boxes, *_layout(tab), words, lambda raw, bbox: _decode(raw, bbox, legacy)))
    except Exception as exc:
        log.warning("separating numbers failed on p%s: %s", grid.page_no, exc)
        grid.cells = before


def _mend_rows(grid: Grid) -> None:
    """Rows of a ruled grid as they read: see :func:`_drop_covered_rows`, :func:`_fold_split_rows`."""
    _drop_covered_rows(grid)
    _fold_split_rows(grid)


def _drop_covered_rows(grid: Grid) -> None:
    """Remove the rows without text that run through a merged cell above them.

    ``find_tables`` makes a row for every horizontal line, also for a line under one heading
    only: "2022թ. | 2021թ." under a merged "Փաստացի" close one column while their neighbours
    span on, and a row with nothing of its own is left in between. The grid would read it as an
    empty row, which ends the header at the row of column numbers below it.
    """
    starts = {c.row for c in grid.cells}
    for r in range(grid.n_rows - 1, -1, -1):
        if r in starts or not any(c.row < r < c.row + c.row_span for c in grid.cells):
            continue
        _remove_row(grid, r)


def _remove_row(grid: Grid, r: int) -> None:
    """Take row ``r`` out of the grid: the rows below move up, spans over it shrink."""
    for c in grid.cells:
        if c.row > r:
            c.row -= 1
        elif c.row + c.row_span > r:
            c.row_span -= 1


def _fold_split_rows(grid: Grid) -> None:
    """Join a row of cells that all span down over the next row with the cells of that row,
    which stand in the gaps between them: one line of text whose cells have their upper
    lines at two heights. In the industry bulletins of 2016 the "2" of the row of column
    numbers sits under a heading over two columns that closes lower than its neighbours
    ("Ա 1 3 4" in one row, "2" in the next), and the header ended without it."""
    r = 0
    while r < grid.n_rows - 1:
        upper = [c for c in grid.cells if c.row == r]
        lower = [c for c in grid.cells if c.row == r + 1]
        taken = {k for c in upper for k in range(c.col, c.col + c.col_span)}
        taken |= {k for c in grid.cells if c.row < r < c.row + c.row_span for k in range(c.col, c.col + c.col_span)}
        if (upper and lower and all(c.row_span >= 2 for c in upper)
                and not any(k in taken for c in lower for k in range(c.col, c.col + c.col_span))):
            for c in lower:
                c.row = r
                c.row_span += 1  # moved up a row, it keeps its bottom until row r + 1 goes
            _remove_row(grid, r + 1)
            continue
        r += 1


def _caption(page, bbox, legacy: list[tuple]) -> str | None:
    """Text in the 60pt above a table (``bbox`` and ``legacy`` in the coordinates of the displayed
    page). The text of a turned page is clipped in the coordinates of the unrotated one: the same
    strip there would be a column of the table."""
    import pymupdf

    try:
        clip = (0, max(0, bbox[1] - 60), page.rect.width, bbox[1])
        strip = pymupdf.Rect(clip) * page.derotation_matrix if page.rotation else clip
        above = " ".join(page.get_text("text", clip=strip).split())
        return fix_cell_text(above, _spans_in(legacy, clip)) or None
    except Exception:
        return None


def _decode(raw: str, bbox, legacy: list[tuple]) -> str:
    spans = _spans_in(legacy, bbox) if legacy else []
    if spans:  # page words may keep the ligatures "ﬂ" and "ﬁ" that the legacy spans expand
        raw = raw.replace("\ufb02", "fl").replace("\ufb01", "fi")
    return (fix_cell_text(raw, spans) if spans else fix_text(raw)[0]).strip()


def _stream_to_grid(t: StreamTable, page_no: int, legacy: list[tuple]) -> Grid:
    caption = _decode(t.caption, t.caption_bbox, legacy) or None if t.caption else None
    grid = Grid(source="pdf", page_no=page_no, caption=caption)
    for r, row in enumerate(t.rows):
        for c in row:
            text = c.text.strip() if c.decoded else _decode(c.text, c.bbox, legacy)
            if text:
                grid.cells.append(make_cell(r, c.col, text, text, row_span=c.row_span, col_span=c.col_span))
    return grid


def _has_data(grid: Grid) -> bool:
    """Whether the grid is a table and not a header strip; the numbers of a list tell that too."""
    try:
        n = normalise(grid)
        return len(n.observations) + n.n_row_numbers >= MIN_RULED_OBSERVATIONS
    except Exception:
        return True


def _inside(inner: tuple, outer: tuple) -> bool:
    """``inner`` lies mostly (60% of its area) in ``outer``."""
    w = min(inner[2], outer[2]) - max(inner[0], outer[0])
    h = min(inner[3], outer[3]) - max(inner[1], outer[1])
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    return w > 0 and h > 0 and w * h >= 0.6 * max(area, 1e-6)


def _layout(tab) -> tuple[list, list]:
    """x-range of each column of a ruled table (median edges of its unmerged cells) and the
    bbox of each of its rows."""
    cols: list[tuple[float, float] | None] = []
    for k in range(tab.col_count):
        cells = [r.cells[k] for r in tab.rows if k < len(r.cells) and r.cells[k] is not None]
        cols.append((statistics.median(c[0] for c in cells), statistics.median(c[2] for c in cells)) if cells else None)
    return cols, [tuple(r.bbox) for r in tab.rows]


def _is_header_strip(grid: Grid) -> bool:
    """A ruled table without data that holds column headings (not only column numbers)."""
    return any(sum(ch.isalpha() for ch in c.text) >= 2 for c in grid.cells)


def _mid(row: list[StreamCell]) -> float:
    return (min(c.bbox[1] for c in row) + max(c.bbox[3] for c in row)) / 2


def _ruled_header(t: StreamTable, strip: tuple, grid: Grid, layout: tuple) -> None:
    """Take the header of a stream table from the ruled header strip over its data (industry
    bulletins 2007-2010: ruled headings, data without lines): the strip's cells with their
    merges (a period over two columns) are set over the stream columns they cover. The rows of
    the strip that hold data lines (the strip may close under the first of them) are left to
    the stream table; its header lines above the strip (a legend of indicator codes) go."""
    ranges, row_boxes = layout
    body = t.rows[t.n_header:]
    data_mids = [_mid(row) for row in body if row and not _is_numbering(row)]
    n_head = 0
    while n_head < len(row_boxes) and not any(row_boxes[n_head][1] < y < row_boxes[n_head][3] for y in data_mids):
        n_head += 1
    if not n_head:
        return
    top, bottom = row_boxes[0][1], row_boxes[n_head - 1][3]
    rows: list[list[StreamCell]] = [[] for _ in range(n_head)]
    for c in grid.cells:
        if c.row >= n_head:
            continue
        r0, r1 = ranges[c.col], ranges[min(c.col + c.col_span, len(ranges)) - 1]
        if r0 is None or r1 is None:
            continue
        x0, x1 = r0[0], r1[1]
        hit = [j for j, (a, b) in enumerate(t.cols) if x0 - 1 <= (a + b) / 2 <= x1 + 1]
        if hit:
            rows[c.row].append(StreamCell(hit[0], c.text, (x0, top, x1, bottom), col_span=hit[-1] - hit[0] + 1,
                                          row_span=min(c.row_span, n_head - c.row), decoded=True))
    for row in rows:
        row.sort(key=lambda c: c.col)
    below = [row for row in t.rows[:t.n_header] if row and min(c.bbox[1] for c in row) >= bottom - 1]
    body = [row for row in body if not row or not top - 1 <= _mid(row) <= bottom + 1]  # column numbers
    t.rows = rows + below + body
    t.n_header = len(rows) + len(below)
    t.bbox = (min(t.bbox[0], strip[0]), top, max(t.bbox[2], strip[2]), t.bbox[3])


def _with_stream_tables(page, page_no: int, ruled: list[tuple[tuple, Grid, list]], legacy: list[tuple],
                        tabs: list) -> list[Grid]:
    """The ruled tables of a page, plus the tables without ruling lines when no ruled table holds
    data. A ruled table without data inside a stream table (its header strip) is dropped.
    While header strips are read, a ruled grid has a row for every row box of its table; the
    grids given out have the numbers of their cells set apart (``tabs`` are their tables) and
    their rows mended (:func:`_mend_rows`)."""
    out = _ruled_or_stream(page, page_no, ruled, legacy)
    kept = [(g, tab) for (_, g, _), tab in zip(ruled, tabs, strict=True) if any(g is o for o in out)]
    words = PageWords.of(page) if kept else PageWords([])
    for g, tab in kept:
        _separate_numbers(tab, g, words, legacy)
        _mend_rows(g)
    return out


def _ruled_or_stream(page, page_no: int, ruled: list[tuple[tuple, Grid, list]], legacy: list[tuple]) -> list[Grid]:
    if any(_has_data(g) for _, g, _ in ruled):
        return [g for _, g, _ in ruled]
    try:
        stream = find_stream_tables(page)
    except Exception as exc:
        log.debug("stream tables failed on p%d: %s", page_no, exc)
        stream = []
    for t in stream:
        if t.n_header >= len(t.rows):
            continue
        body_top = min(c.bbox[1] for c in t.rows[t.n_header])
        strips = [(b, g, rg) for b, g, rg in ruled
                  if _inside(b, t.bbox) and b[1] < body_top and _is_header_strip(g)]
        if strips:
            _ruled_header(t, *max(strips, key=lambda s: s[0][3]))
    found = [(t.bbox, _stream_to_grid(t, page_no, legacy)) for t in stream]
    found = [(b, g) for b, g in found if g.cells and _has_data(g)]
    if not found:
        return [g for _, g, _ in ruled]
    kept = [(b, g) for b, g, _ in ruled if not any(_inside(b, sb) for sb, _ in found)]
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
        mac_cyrillic = _mac_cyrillic_doc(doc)
        for i, page in enumerate(doc):
            text, fixes, fonts, legacy = _page_text(page, mac_cyrillic)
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
                ruled: list[tuple[tuple, Grid, list]] = []
                tabs: list = []
                for tab in found.tables:
                    grid = _table_to_grid(tab, i + 1, _caption(page, tab.bbox, legacy), legacy)
                    if grid.cells:
                        ruled.append((tuple(tab.bbox), grid, _layout(tab)))
                        tabs.append(tab)
                grids.extend(_with_stream_tables(page, i + 1, ruled, legacy, tabs))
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
