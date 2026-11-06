"""Polite HTTP client with retries and a simple global rate limit.

armstat.am does not support HEAD requests (returns HTTP 400), so everything is GET.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path

import httpx

from .config import USER_AGENT

log = logging.getLogger(__name__)


class RateLimiter:
    """Allow at most one request start every `interval` seconds across threads."""

    def __init__(self, interval: float):
        self.interval = interval
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self.interval
        if delay > 0:
            time.sleep(delay)


class Http:
    def __init__(self, interval: float = 0.15, retries: int = 4, timeout: float = 120.0):
        self.client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=httpx.Timeout(timeout, connect=30.0),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=16, max_keepalive_connections=16),
        )
        self.limiter = RateLimiter(interval)
        self.retries = retries

    def get(self, url: str) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(self.retries + 1):
            self.limiter.wait()
            try:
                resp = self.client.get(url)
                if resp.status_code >= 500 or resp.status_code == 429:
                    raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
                return resp
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                wait = 2**attempt
                log.warning("GET %s failed (%s), retry %d in %ds", url, exc, attempt + 1, wait)
                time.sleep(wait)
        assert last_exc is not None
        raise last_exc

    def download(self, url: str, dest: Path) -> dict:
        """Stream a file to `dest` (atomically), verifying Content-Length.

        Partial transfers are kept in ``<dest>.part`` and resumed with an HTTP Range
        request on the next attempt (the server frequently drops long transfers).
        Returns metadata: http_status, size, sha256, content_type, content_length,
        last_modified, etag.
        """
        import hashlib

        tmp = dest.with_name(dest.name + ".part")
        last_exc: Exception | None = None
        meta: dict = {}
        for attempt in range(self.retries + 1):
            self.limiter.wait()
            offset = tmp.stat().st_size if tmp.exists() else 0
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            try:
                with self.client.stream("GET", url, headers=headers) as resp:
                    status = resp.status_code
                    if status in (429,) or status >= 500:
                        raise httpx.HTTPStatusError(f"HTTP {status}", request=resp.request, response=resp)
                    if status == 416:  # range not satisfiable: restart from scratch
                        tmp.unlink(missing_ok=True)
                        raise httpx.RemoteProtocolError("range not satisfiable, restarting")
                    total = None
                    if status == 206:
                        m = re.search(r"/(\d+)$", resp.headers.get("content-range", ""))
                        total = int(m.group(1)) if m else None
                    elif resp.headers.get("content-length"):
                        total = int(resp.headers["content-length"])
                    if status == 200:
                        offset = 0  # server ignored Range
                        meta = {
                            "http_status": 200,
                            "content_type": resp.headers.get("content-type"),
                            "last_modified": resp.headers.get("last-modified"),
                            "etag": resp.headers.get("etag"),
                        }
                    elif status == 206:
                        meta = meta or {
                            "http_status": 200,
                            "content_type": resp.headers.get("content-type"),
                            "last_modified": resp.headers.get("last-modified"),
                            "etag": resp.headers.get("etag"),
                        }
                    else:
                        return {"http_status": status, "content_type": resp.headers.get("content-type")}
                    meta["content_length"] = total
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with tmp.open("ab" if offset else "wb") as f:
                        for chunk in resp.iter_bytes(1 << 16):
                            f.write(chunk)
                size = tmp.stat().st_size
                if total is not None and size != total:
                    raise httpx.RemoteProtocolError(f"truncated: got {size} of {total} bytes")
                h = hashlib.sha256()
                with tmp.open("rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
                tmp.replace(dest)
                meta.update(size=size, sha256=h.hexdigest())
                return meta
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                wait = min(2 ** (attempt + 1), 60)
                log.warning("download %s failed (%s), retry %d in %ds", url, exc, attempt + 1, wait)
                time.sleep(wait)
        assert last_exc is not None
        raise last_exc

    def get_text_cached(self, url: str, cache_file: Path, refresh: bool = False) -> str:
        """Fetch an HTML page, storing the exact bytes on disk; reuse the cache unless `refresh`."""
        if cache_file.exists() and not refresh:
            return cache_file.read_bytes().decode("utf-8", errors="replace")
        resp = self.get(url)
        resp.raise_for_status()
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_file.with_suffix(cache_file.suffix + ".part")
        tmp.write_bytes(resp.content)
        tmp.replace(cache_file)
        return resp.content.decode("utf-8", errors="replace")

    def close(self) -> None:
        self.client.close()
