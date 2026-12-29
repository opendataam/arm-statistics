"""Download every file referenced in the catalog (``resources.jsonl``).

Files are stored byte-exact under ``data/raw/files/<url path>``; a manifest
``data/catalog/downloads.jsonl`` records HTTP status, size, SHA-256 and the detected
file type. The step is resumable: already downloaded files are skipped.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

from tqdm import tqdm

from .catalog import read_jsonl
from .config import Paths
from .filetypes import sniff_file
from .http import Http

log = logging.getLogger(__name__)


def local_path_for(url: str, root: Path) -> Path:
    path = unquote(urlparse(url).path).lstrip("/")
    safe = "/".join(part.replace("..", "_") or "_" for part in path.split("/"))
    return root / safe


def load_manifest(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue  # a line being written by a concurrent download run
            out[rec["url"]] = rec  # later lines win
    return out


# Download order: structured data first (bandwidth from armstat.am is often very low).
PRIORITY = {"excel": 0, "word": 1, "archive": 1, "pdf": 2}


def download_all(paths: Paths, http: Http, workers: int = 6, retry_failed: bool = False,
                 limit: int | None = None, formats: list[str] | None = None) -> dict:
    resources = read_jsonl(paths.catalog / "resources.jsonl")
    url_format: dict[str, str] = {}
    for r in resources:
        fmt = r.get("icon_format") or "other"
        prev = url_format.get(r["url"])
        if prev is None or PRIORITY.get(fmt, 3) < PRIORITY.get(prev, 3):
            url_format[r["url"]] = fmt
    if formats:
        url_format = {u: f for u, f in url_format.items() if f in formats}
    # newest publications first within each format group (higher ids are newer)
    pub_of = {}
    for r in resources:
        pub_of[r["url"]] = max(pub_of.get(r["url"], 0), r["pub_id"])
    urls = sorted(url_format, key=lambda u: (PRIORITY.get(url_format[u], 3), -pub_of[u], u))
    manifest_path = paths.catalog / "downloads.jsonl"
    manifest = load_manifest(manifest_path)

    todo = []
    for url in urls:
        rec = manifest.get(url)
        if rec and rec.get("ok") and (paths.data / rec["local_path"]).exists():
            continue
        if rec and not rec.get("ok") and not retry_failed and rec.get("http_status") in (403, 404, 410):
            continue
        todo.append(url)
    if limit:
        todo = todo[:limit]
    log.info("urls: %d total, %d to download", len(urls), len(todo))

    lock = threading.Lock()
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    out = manifest_path.open("a", encoding="utf-8")

    def fetch(url: str) -> dict:
        dest = local_path_for(url, paths.raw_files)
        rec = {"url": url, "fetched_at": datetime.now(UTC).isoformat(timespec="seconds")}
        try:
            meta = http.download(url, dest)
            rec.update(meta)
            if meta["http_status"] != 200:
                rec["ok"] = False
                return rec
            rec.update(ok=True, local_path=dest.relative_to(paths.data).as_posix(), detected_type=sniff_file(dest))
            # The server answers some missing files with an HTML page and status 200.
            if rec["detected_type"] == "html":
                rec["ok"] = False
                rec["error"] = "html page instead of file"
        except Exception as exc:
            rec["ok"] = False
            rec["error"] = f"{type(exc).__name__}: {exc}"
        return rec

    ok = failed = 0
    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(fetch, u) for u in todo]
        for fut in tqdm(as_completed(futs), total=len(futs), desc="download"):
            rec = fut.result()
            ok += bool(rec.get("ok"))
            failed += not rec.get("ok")
            with lock:
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out.flush()
    out.close()
    compact_manifest(manifest_path)
    return {"urls": len(urls), "attempted": len(todo), "ok": ok, "failed": failed}


def compact_manifest(path: Path) -> None:
    """Keep only the latest record per URL, sorted by URL (stable diffs)."""
    manifest = load_manifest(path)
    tmp = path.with_suffix(".jsonl.part")
    with tmp.open("w", encoding="utf-8") as f:
        for url in sorted(manifest):
            f.write(json.dumps(manifest[url], ensure_ascii=False, sort_keys=True) + "\n")
    tmp.replace(path)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
