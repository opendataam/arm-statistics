"""Central configuration: site constants and on-disk layout.

All paths are relative to the repository root unless ARMSTAT_DATA_DIR is set.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

BASE_URL = "https://armstat.am"
# Site language codes (as used in URLs) mapped to ISO 639-1 codes used in the database.
SITE_LANGS = {"am": "hy", "ru": "ru", "en": "en"}
# Order of language columns in the publication content table on the site.
TABLE_LANG_ORDER = ("hy", "en", "ru")

PUBLICATIONS_BY_YEAR_NID = 82
PUBLICATIONS_BY_TYPE_NID = 80
PUBLICATIONS_BY_THEME_NID = 81

# Population census results published in the census section of the site, outside the publications
# catalog: census year -> (page listing the volumes, page whose last breadcrumb names the results).
# Every page linked from a listing (one volume per marz, Yerevan or the whole country) becomes a
# publication with pub_id = CENSUS_PUB_ID_BASE + its nid, far above the ids of the catalog.
CENSUS_RESULTS = {2001: (22, 748), 2011: (187, 187), 2022: (944, 944)}
CENSUS_PUB_ID_BASE = 1_000_000
# Census pages that hold a volume already in the publications catalog: nid -> catalog pub_id.
CENSUS_IN_CATALOG = {532: 1512}

USER_AGENT = "Mozilla/5.0 (compatible; armstat-opendata-collector/0.1)"


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def data(self) -> Path:
        return self.root

    # --- raw layer: byte-exact copies of what the site served ---
    @property
    def raw_html(self) -> Path:
        return self.root / "raw" / "html"

    @property
    def raw_files(self) -> Path:
        return self.root / "raw" / "files"

    # --- catalog layer: parsed metadata (JSON Lines, small, versionable) ---
    @property
    def catalog(self) -> Path:
        return self.root / "catalog"

    # --- work layer: unpacked archives, converted legacy formats ---
    @property
    def unpacked(self) -> Path:
        return self.root / "work" / "unpacked"

    @property
    def converted(self) -> Path:
        return self.root / "work" / "converted"

    # --- staging layer: extracted content as Parquet, one file per source file ---
    @property
    def staging(self) -> Path:
        return self.root / "staging"

    # --- databases ---
    @property
    def registry(self) -> Path:
        """Single registry of series, publications, files, tables and indicator metadata."""
        return self.root / "registry.duckdb"

    @property
    def series_dbs(self) -> Path:
        """Directory with one time-series database per report series: <code>.duckdb."""
        return self.root / "series"

    @property
    def logs(self) -> Path:
        return self.root / "logs"


def get_paths() -> Paths:
    root = Path(os.environ.get("ARMSTAT_DATA_DIR", REPO_ROOT / "data"))
    return Paths(root)


SQL_DIR = REPO_ROOT / "sql"
