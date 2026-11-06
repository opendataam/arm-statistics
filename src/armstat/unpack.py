"""Unpack archives and build the inventory of content files.

Every downloaded file is either a *content file* (PDF, Word, Excel, ...) or an archive
(7z/zip/rar) containing content files, possibly nested. The output inventory
``data/work/files.jsonl`` has one record per content file:

    url            source URL of the downloaded file
    member_path    path inside the archive ('' for directly downloaded files)
    local_path     path relative to the data dir
    format         content-detected format (pdf, doc, docx, xls, xlsx, rtf, ...)
    size, sha256   of the content file itself

Extraction results are keyed by ``sha256`` so identical files are processed once.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import zipfile
from pathlib import Path

from tqdm import tqdm

from .catalog import read_jsonl
from .config import Paths
from .download import load_manifest, sha256_file
from .filetypes import ARCHIVES, sniff_file

log = logging.getLogger(__name__)

SEVEN_ZIP = shutil.which("7zz") or shutil.which("7z") or shutil.which("7za")
MAX_DEPTH = 3


def _extract(archive: Path, fmt: str, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if SEVEN_ZIP:
        res = subprocess.run([SEVEN_ZIP, "x", "-y", "-bd", f"-o{dest}", str(archive)],
                             capture_output=True, text=True)
        if res.returncode not in (0, 1):  # 1 = warnings
            raise RuntimeError(res.stderr.strip()[-500:] or res.stdout.strip()[-500:])
        return
    if fmt == "zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
    elif fmt == "7z":
        import py7zr

        with py7zr.SevenZipFile(archive) as z:
            z.extractall(dest)
    else:
        raise RuntimeError(f"no extractor for {fmt}; install 7-Zip (7zz)")


def _walk_archive(archive: Path, fmt: str, dest: Path, paths: Paths, depth: int = 0) -> list[dict]:
    """Extract an archive (once) and return content-file records for its members."""
    if not dest.exists() or not any(dest.iterdir()):
        _extract(archive, fmt, dest)
    out = []
    for p in sorted(dest.rglob("*")):
        if not p.is_file() or p.name.startswith("~$") or p.name in (".DS_Store", "Thumbs.db"):
            continue
        member = str(p.relative_to(dest))
        member_fmt = sniff_file(p)
        if member_fmt in ARCHIVES and depth < MAX_DEPTH:
            nested = dest.parent / (dest.name + "__" + member.replace("/", "_"))
            for rec in _walk_archive(p, member_fmt, nested, paths, depth + 1):
                rec["member_path"] = member + "!" + rec["member_path"]
                out.append(rec)
            continue
        out.append({
            "member_path": member,
            "local_path": str(p.relative_to(paths.data)),
            "format": member_fmt,
            "size": p.stat().st_size,
            "sha256": sha256_file(p),
        })
    return out


def unpack_all(paths: Paths) -> dict:
    manifest = load_manifest(paths.catalog / "downloads.jsonl")
    inventory: list[dict] = []
    errors: list[dict] = []
    for url, rec in tqdm(sorted(manifest.items()), desc="unpack"):
        if not rec.get("ok"):
            continue
        local = paths.data / rec["local_path"]
        fmt = sniff_file(local)  # re-detect: detection improves between versions
        if fmt in ARCHIVES:
            dest = paths.unpacked / rec["sha256"][:2] / rec["sha256"]
            try:
                for m in _walk_archive(local, fmt, dest, paths):
                    inventory.append({"url": url, **m})
            except Exception as exc:
                log.error("unpack %s: %s", url, exc)
                errors.append({"url": url, "error": str(exc)})
                shutil.rmtree(dest, ignore_errors=True)
        else:
            inventory.append({
                "url": url,
                "member_path": "",
                "local_path": rec["local_path"],
                "format": fmt,
                "size": rec["size"],
                "sha256": rec["sha256"],
            })
    out = paths.data / "work" / "files.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for r in inventory:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with (paths.data / "work" / "unpack_errors.jsonl").open("w", encoding="utf-8") as f:
        for r in errors:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    formats: dict[str, int] = {}
    for r in inventory:
        formats[r["format"]] = formats.get(r["format"], 0) + 1
    return {"content_files": len(inventory), "unique_contents": len({r["sha256"] for r in inventory}),
            "archive_errors": len(errors), "formats": formats}


def load_inventory(paths: Paths) -> list[dict]:
    return read_jsonl(paths.data / "work" / "files.jsonl")
