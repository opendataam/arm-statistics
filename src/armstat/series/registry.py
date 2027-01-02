"""Assign publications to report series and tables to table templates.

* Series are defined in ``series/series.toml`` (regex rules on English titles).
* A table template is the "same table" across issues of a series. Its key combines the
  series, the script of the document (hy/ru/en), the section code taken from the file name
  (``sv_09_26a_121.xlsx`` -> ``121``), the sheet name when it is meaningful (``TABLE 3``) and
  the table title normalised without periods and numbers.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from functools import lru_cache
from pathlib import Path

from ..config import REPO_ROOT
from .periods import normalise_title, parse_title_period

SERIES_DIR = REPO_ROOT / "series"
SERIES_CONFIG = SERIES_DIR / "series.toml"
CORRECTIONS = SERIES_DIR / "corrections.toml"
OTHER = "other"


@lru_cache(maxsize=1)
def load_series(path: Path = SERIES_CONFIG) -> tuple[dict, ...]:
    with path.open("rb") as f:
        data = tomllib.load(f)
    out = []
    for s in data["series"]:
        s = dict(s)
        s["_re"] = re.compile(s["title_regex"])
        s["_re_hy"] = re.compile(s["title_hy_regex"]) if s.get("title_hy_regex") else None
        s.setdefault("series_db", False)
        s.setdefault("note", None)
        out.append(s)
    return tuple(out)


@lru_cache(maxsize=1)
def _corrections() -> dict[str, list[dict]]:
    with CORRECTIONS.open("rb") as f:
        return tomllib.load(f)


def table_corrections(series_code: str) -> list[dict]:
    """Tables published by mistake and the right ones of the same issue (series/corrections.toml)."""
    return [c for c in _corrections().get("table", ()) if c["series"] == series_code]


def text_corrections(series_code: str) -> dict[tuple[str, int], list[list[str]]]:
    """Periods left from an old issue in a table: {(sha256, table_no): [[printed, right], …]}
    (series/corrections.toml)."""
    return {(c["file"], c["table"]): c["texts"] for c in _corrections().get("text", ()) if c["series"] == series_code}


def column_corrections(series_code: str) -> dict[tuple[str, int], dict]:
    """Tables whose figures do not stand under their headers: {(sha256, table_no): {under, repeated, …}}
    (series/corrections.toml)."""
    return {(c["file"], c["table"]): c for c in _corrections().get("columns", ()) if c["series"] == series_code}


def issue_periods() -> dict[int, dict]:
    """Issues whose English title names a wrong period: {pub_id: {title_en, period, ...}}
    (series/corrections.toml)."""
    return {c["pub_id"]: c for c in _corrections().get("issue", ())}


def classify(title_en: str | None, title_hy: str | None = None) -> str:
    """The first series whose ``title_regex`` matches the English title or whose
    ``title_hy_regex`` (if any) matches the Armenian one."""
    t = " ".join((title_en or "").lower().split())
    hy = " ".join((title_hy or "").split())
    for s in load_series():
        if s["_re"].search(t) or (s["_re_hy"] and s["_re_hy"].search(hy)):
            return s["code"]
    return OTHER


def publication_series(pubs: list[dict]) -> list[dict]:
    """[{pub_id, title_en, title_hy}] -> [{pub_id, series_code, period_type, period_start, period_end,
    period_label}]"""
    out = []
    wrong = issue_periods()
    for p in pubs:
        title = p.get("title_en")
        # the entry holds for the title it was written for: Armstat may correct the title itself
        if p["pub_id"] in wrong and title == wrong[p["pub_id"]]["title_en"]:
            title = wrong[p["pub_id"]]["period"]
        period = parse_title_period(title)
        out.append({
            "pub_id": p["pub_id"],
            "series_code": classify(p.get("title_en"), p.get("title_hy")),
            "period_type": period.type if period else None,
            "period_start": period.start if period else None,
            "period_end": period.end if period else None,
            "period_label": period.label if period else None,
        })
    return out


def series_rows() -> list[dict]:
    rows = [{k: v for k, v in s.items() if not k.startswith("_") and k != "title_regex"}
            | {"title_regex": s["title_regex"]} for s in load_series()]
    rows.append({"code": OTHER, "name_hy": "Այլ հրապարակումներ", "name_ru": "Прочие публикации",
                 "name_en": "Other publications", "frequency": "irregular", "kind": "other",
                 "title_regex": None, "series_db": False, "note": "One-off and rare publications."})
    return rows


# ------------------------------------------------------------------------------- templates

_GENERIC_SHEET = re.compile(r"^(sheet|лист|թերթ|диаграмма|chart)\s*\d*$", re.I)
_SECTION_RE = re.compile(r"[_\-\s](\d{2,4})$")


def file_section(file_name: str | None) -> str:
    """Section code from a file name: 'sv_09_26a_121.xlsx' -> '121'; years are ignored."""
    if not file_name:
        return ""
    stem = re.sub(r"\.[A-Za-z0-9]+$", "", file_name.strip()).strip().lower()
    m = _SECTION_RE.search(stem)
    if not m:
        return ""
    code = m.group(1)
    if len(code) == 4 and code[:2] in ("19", "20"):
        return ""
    return code


def sheet_key(sheet_name: str | None) -> str:
    if not sheet_name:
        return ""
    s = " ".join(sheet_name.lower().split())
    if _GENERIC_SHEET.match(s):
        return ""
    s = re.sub(r"\s*\(\d+\)$", "", s)  # "1-kazm (10)" -> "1-kazm"
    return s


def template_key(series_code: str, script: str | None, section: str, sheet: str, title_norm: str) -> str:
    raw = "|".join([series_code or OTHER, script or "", section, sheet, title_norm])
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]


def table_template(series_code: str, script: str | None, file_name: str | None, sheet_name: str | None,
                   title: str | None) -> dict:
    section = file_section(file_name)
    sheet = sheet_key(sheet_name)
    tnorm = normalise_title(title)[:300]
    return {
        "section_key": section or None,
        "sheet_key": sheet or None,
        "title_norm": tnorm or None,
        "template_id": template_key(series_code, script, section, sheet, tnorm),
    }
