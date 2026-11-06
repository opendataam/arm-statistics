"""Detect file formats by content (magic bytes), not by extension.

File extensions on armstat.am are unreliable (e.g. ``.pdf.pdf``, Excel files inside
``*_word.7z``), so every file is classified by its first bytes.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

# Canonical format codes used throughout the database.
ARCHIVES = {"7z", "zip", "rar"}
SPREADSHEETS = {"xls", "xlsx"}
WORD = {"doc", "docx", "rtf"}


def sniff_bytes(head: bytes, path: Path | None = None) -> str:
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"
    if head.startswith(b"Rar!"):
        return "rar"
    if head.startswith(b"{\\rtf"):
        return "rtf"
    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        return _sniff_zip(path) if path else "zip"
    if head.startswith(OLE_MAGIC):
        return _sniff_ole(path) if path else "ole"
    lower = head[:512].lower()
    if b"<html" in lower or b"<!doctype html" in lower:
        return "html"
    if head[:4] in (b"\x89PNG",) or head[:3] == b"GIF" or head[:2] == b"\xff\xd8":
        return "image"
    return "unknown"


def sniff_file(path: Path) -> str:
    with path.open("rb") as f:
        head = f.read(4096)
    return sniff_bytes(head, path)


def _sniff_zip(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
    except zipfile.BadZipFile:
        return "zip"
    if any(n.startswith("word/") for n in names):
        return "docx"
    if any(n.startswith("xl/") for n in names):
        return "xlsx"
    if any(n.startswith("ppt/") for n in names):
        return "pptx"
    return "zip"


def _sniff_ole(path: Path) -> str:
    """Distinguish legacy Word / Excel / PowerPoint compound documents."""
    # The directory sectors may be anywhere in the file, so the whole file is scanned.
    data = path.read_bytes()
    # Directory entry names are stored as UTF-16LE.
    if "WordDocument".encode("utf-16le") in data:
        return "doc"
    if "Workbook".encode("utf-16le") in data or "Book".encode("utf-16le") in data:
        return "xls"
    if "PowerPoint Document".encode("utf-16le") in data:
        return "ppt"
    ext = path.suffix.lower()
    if ext in (".doc", ".xls", ".ppt"):
        return ext[1:]
    return "ole"
