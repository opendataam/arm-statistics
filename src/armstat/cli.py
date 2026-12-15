"""Command line interface: ``armstat <stage> [options]``.

Stages are independent and idempotent; run them in order (or ``armstat all``):

    catalog   crawl publication metadata and file links from armstat.am
    download  download all referenced files
    unpack    extract archives (7z/zip/rar) and classify every file
    extract   extract text and tables into Parquet staging files
    build     (re)build the registry database data/registry.duckdb
    series    build per-series time-series databases data/series/<code>.duckdb
    territories  link the series databases to series/territories.toml: data/territories.duckdb
    stats     print registry summary
    docs      regenerate generated docs (dictionary, statistics, series) in en/ru/hy
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from .config import get_paths


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


def cmd_catalog(args) -> dict:
    from .catalog import CatalogCrawler
    from .http import Http

    http = Http(interval=args.interval)
    try:
        crawler = CatalogCrawler(get_paths(), http, workers=args.workers, refresh=args.refresh)
        return crawler.crawl(refresh_listings=not args.no_refresh_listings, limit=args.limit)
    finally:
        http.close()


def cmd_download(args) -> dict:
    from .download import download_all
    from .http import Http

    http = Http(interval=args.interval)
    try:
        formats = args.formats.split(",") if getattr(args, "formats", None) else None
        return download_all(get_paths(), http, workers=args.workers, retry_failed=args.retry_failed,
                            limit=args.limit, formats=formats)
    finally:
        http.close()


def cmd_unpack(args) -> dict:
    from .unpack import unpack_all

    return unpack_all(get_paths())


def cmd_extract(args) -> dict:
    from .extract.run import extract_all

    return extract_all(get_paths(), workers=args.workers, force=args.force, only=args.only, limit=args.limit,
                       retry_errors=getattr(args, "retry_errors", False))


def cmd_build(args) -> dict:
    from .db.registry import build_registry

    return build_registry(get_paths())


def cmd_series(args) -> dict:
    from .series.build import build_series

    return build_series(get_paths(), codes=args.codes or None)


def cmd_territories(args) -> dict:
    from .territories import build_territories

    return build_territories(get_paths())


def cmd_stats(args) -> dict:
    from .db.registry import registry_stats

    return registry_stats(get_paths())


def cmd_docs(args) -> dict:
    from .docs import generate_docs

    return generate_docs(get_paths())


def cmd_all(args) -> dict:
    out = {}
    for name, fn in (("catalog", cmd_catalog), ("download", cmd_download), ("unpack", cmd_unpack),
                     ("extract", cmd_extract), ("build", cmd_build), ("series", cmd_series),
                     ("docs", cmd_docs)):
        out[name] = fn(args)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="armstat", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, workers: int):
        sp.add_argument("--workers", type=int, default=workers)
        sp.add_argument("--limit", type=int, default=None, help="process only N items (for testing)")
        sp.add_argument("--interval", type=float, default=0.15, help="min seconds between HTTP requests")

    sp = sub.add_parser("catalog", help="crawl publication catalog")
    common(sp, 4)
    sp.add_argument("--refresh", action="store_true", help="re-fetch cached publication pages")
    sp.add_argument("--no-refresh-listings", action="store_true", help="use cached listing pages")
    sp.set_defaults(fn=cmd_catalog)

    sp = sub.add_parser("download", help="download files")
    common(sp, 6)
    sp.add_argument("--retry-failed", action="store_true")
    sp.add_argument("--formats", default=None,
                    help="comma-separated subset of: excel,word,pdf,archive,other (default: all)")
    sp.set_defaults(fn=cmd_download)

    sp = sub.add_parser("unpack", help="unpack archives and classify files")
    sp.set_defaults(fn=cmd_unpack)

    sp = sub.add_parser("extract", help="extract text and tables to staging Parquet")
    common(sp, 6)
    sp.add_argument("--force", action="store_true", help="re-extract already processed files")
    sp.add_argument("--only", choices=["pdf", "excel", "word"], default=None)
    sp.add_argument("--retry-errors", action="store_true", help="re-process files that failed before")
    sp.set_defaults(fn=cmd_extract)

    sp = sub.add_parser("build", aliases=["registry"], help="build the registry database")
    sp.set_defaults(fn=cmd_build)

    sp = sub.add_parser("series", help="build per-series time-series databases")
    sp.add_argument("codes", nargs="*", help="series codes (default: all with series_db = true)")
    sp.set_defaults(fn=cmd_series)

    sp = sub.add_parser("territories", help="territory codes for all series databases (data/territories.duckdb)")
    sp.set_defaults(fn=cmd_territories)

    sp = sub.add_parser("stats", help="print registry statistics")
    sp.set_defaults(fn=cmd_stats)

    sp = sub.add_parser("docs", help="generate data dictionary and statistics docs (EN/RU/HY)")
    sp.set_defaults(fn=cmd_docs)

    sp = sub.add_parser("all", help="run all stages")
    common(sp, 6)
    sp.add_argument("--refresh", action="store_true")
    sp.add_argument("--no-refresh-listings", action="store_true")
    sp.add_argument("--retry-failed", action="store_true")
    sp.add_argument("--force", action="store_true")
    sp.add_argument("--only", default=None)
    sp.add_argument("--codes", nargs="*", default=None)
    sp.set_defaults(fn=cmd_all)

    args = p.parse_args(argv)
    _setup_logging(args.verbose)
    result = args.fn(args)
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2, default=str)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
