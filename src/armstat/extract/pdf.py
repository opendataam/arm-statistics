"""Extract page text and ruled tables from PDF files with PyMuPDF.

* Text is assembled span by span so legacy-font fragments (ArmSCII-8, cp1251, Mac-Cyrillic) can
  be repaired individually (see :mod:`armstat.extract.textfix`).
* Tables are detected with ``page.find_tables()`` (ruling-line strategy). Older PDFs
  without ruling lines yield text only.
* Scanned pages (no text layer) are flagged; no OCR is performed.
"""

from __future__ import annotations

import logging
import statistics
from pathlib import Path

from .grid import Grid, make_cell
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
                for tab in found.tables:
                    caption = None
                    try:
                        clip = (0, max(0, tab.bbox[1] - 60), page.rect.width, tab.bbox[1])
                        above = " ".join(page.get_text("text", clip=clip).split())
                        caption = fix_cell_text(above, _spans_in(legacy, clip)) or None
                    except Exception:
                        pass
                    grid = _table_to_grid(tab, i + 1, caption, legacy)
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
