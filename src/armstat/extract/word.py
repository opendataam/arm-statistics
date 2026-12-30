"""Extract text and tables from Word documents.

Legacy ``.doc`` and ``.rtf`` files are first converted to ``.docx`` with LibreOffice
(headless), then everything is read with python-docx. Tables are read from the XML so
that horizontal (``gridSpan``) and vertical (``vMerge``) merges are preserved.
"""

from __future__ import annotations

import logging
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

from .grid import Grid, make_cell
from .numbers import with_superscripts
from .textfix import fix_text

log = logging.getLogger(__name__)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = f"{{{W_NS}}}"

SOFFICE = shutil.which("soffice") or shutil.which("libreoffice") or (
    "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    if Path("/Applications/LibreOffice.app/Contents/MacOS/soffice").exists() else None)


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill a hung conversion together with its child soffice.bin."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False)
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def convert_to_docx(sources: list[tuple[str, Path]], out_dir: Path, timeout: int = 300) -> dict[str, Path]:
    """Convert legacy documents to .docx in one LibreOffice run.

    `sources` is a list of (key, path); results are written to ``out_dir/<key>.docx``.
    Returns {key: docx_path} for successful conversions.
    """
    if not SOFFICE:
        raise RuntimeError("LibreOffice (soffice) not found: required to read .doc/.rtf files")
    out_dir.mkdir(parents=True, exist_ok=True)
    done: dict[str, Path] = {}
    todo = []
    for key, path in sources:
        target = out_dir / f"{key}.docx"
        if target.exists():
            done[key] = target
        else:
            todo.append((key, path))
    if not todo:
        return done
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        inputs = []
        for key, path in todo:
            link = tmpdir / f"{key}{path.suffix.lower() or '.doc'}"
            shutil.copyfile(path, link)
            inputs.append(str(link))
        profile = tmpdir / "lo-profile"
        # a valid file URL: with "file://C:\..." LibreOffice shows an error and never exits
        cmd = [SOFFICE, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--norestore",
               "--convert-to", "docx:MS Word 2007 XML", "--outdir", str(out_dir), *inputs]
        # own process group, so a hung conversion can be killed together with soffice.bin
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            log.error("LibreOffice timed out converting %d files", len(inputs))
            _kill_tree(proc)
            proc.wait()
    for key, _ in todo:
        target = out_dir / f"{key}.docx"
        if target.exists():
            done[key] = target
    return done


def _run_text(run) -> tuple[str, int]:
    font = run.font.name if run.font is not None else None
    text, fx = fix_text(run.text or "", font)
    return text, int(fx is not None)


def _paragraph_text(p) -> tuple[str, int]:
    fixes = 0
    parts = []
    for run in p.runs:
        t, f = _run_text(run)
        parts.append(t)
        fixes += f
    text = "".join(parts)
    if not p.runs:  # e.g. text only inside hyperlinks / fields
        text, f = fix_text(p.text or "")
        fixes += int(f is not None)
    return text, fixes


def _cell_text(tc_el, doc_part) -> tuple[str, int]:
    from docx.text.paragraph import Paragraph

    fixes = 0
    lines = []
    for p_el in tc_el.iter(f"{_W}p"):
        p = Paragraph(p_el, doc_part)
        t, f = _paragraph_text(p)
        if t.strip() and any(run.font.superscript for run in p.runs):
            t = with_superscripts((_run_text(run)[0], bool(run.font.superscript)) for run in p.runs)
        lines.append(t)
        fixes += f
    return "\n".join(line for line in lines if line.strip()).strip(), fixes


def _table_to_grid(tbl_el, doc_part, caption: str | None) -> tuple[Grid, int]:
    grid = Grid(source="docx", caption=caption)
    open_vmerge: dict[int, object] = {}  # col -> master Cell
    fixes = 0
    rows = [tr for tr in tbl_el.iterchildren(f"{_W}tr")]
    for r, tr in enumerate(rows):
        col = 0
        for tc in tr.iterchildren(f"{_W}tc"):
            tcpr = tc.find(f"{_W}tcPr")
            span = 1
            vmerge = None
            if tcpr is not None:
                gs = tcpr.find(f"{_W}gridSpan")
                if gs is not None:
                    span = int(gs.get(f"{_W}val", "1") or 1)
                vm = tcpr.find(f"{_W}vMerge")
                if vm is not None:
                    vmerge = vm.get(f"{_W}val", "continue")
            if vmerge == "continue" and col in open_vmerge:
                open_vmerge[col].row_span += 1  # type: ignore[attr-defined]
                col += span
                continue
            text, f = _cell_text(tc, doc_part)
            fixes += f
            cell = make_cell(r, col, text, text, col_span=span)
            if vmerge == "restart":
                open_vmerge[col] = cell
            else:
                open_vmerge.pop(col, None)
            if text:
                grid.cells.append(cell)
            elif vmerge == "restart":
                grid.cells.append(cell)
            col += span
    return grid, fixes


def read_docx(path: Path) -> tuple[list[str], list[Grid], dict]:
    """Return (paragraph texts in body order, tables, meta)."""
    import docx
    from docx.text.paragraph import Paragraph

    document = docx.Document(str(path))
    body = document.element.body
    paragraphs: list[str] = []
    grids: list[Grid] = []
    fixes = 0
    recent: list[str] = []
    for el in body.iterchildren():
        if el.tag == f"{_W}p":
            t, f = _paragraph_text(Paragraph(el, document.part))
            fixes += f
            if t.strip():
                paragraphs.append(t)
                recent = (recent + [t.strip()])[-3:]
        elif el.tag == f"{_W}tbl":
            caption = " ".join(recent) if recent else None
            grid, f = _table_to_grid(el, document.part, caption)
            fixes += f
            grids.append(grid)
            recent = []
            # keep table text in the full text too (tab separated rows)
            for row in grid.filled():
                line = "\t".join(x for x in row if x)
                if line.strip():
                    paragraphs.append(line)
    return paragraphs, grids, {"n_tables": len(grids), "text_fixes": fixes}
