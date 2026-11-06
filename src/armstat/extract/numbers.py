"""Parse numbers as they are written in Armstat tables.

Handles thousand separators (spaces, NBSP, thin spaces), decimal commas, minus signs,
footnote markers (``123.4*``, ``56.7¹``) and the usual "no data" symbols.
"""

from __future__ import annotations

import re

# Symbols that mean "no value": dash variants, "x" (confidential / not applicable), ellipsis.
MISSING_SYMBOLS = {"-", "–", "—", "x", "х", "X", "Х", "...", "…", "..", "-//-", "*", "n/a", "na"}

_SPACES_RE = re.compile(r"[\s   ]+")
_NUMBER_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
_FOOTNOTE_RE = re.compile(r"[*¹²³⁴⁵⁶⁷⁸⁹⁰)]+$")


def parse_number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s or s in MISSING_SYMBOLS:
        return None
    s = s.replace("−", "-").replace("–", "-") if s[0] in "−–" else s
    s = _FOOTNOTE_RE.sub("", s)
    s = _SPACES_RE.sub("", s)
    if s.endswith("%"):
        s = s[:-1]
    if s.count(",") == 1 and "." not in s:
        s = s.replace(",", ".")
    elif "," in s and "." in s:
        s = s.replace(",", "")
    if not _NUMBER_RE.match(s):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def is_missing_symbol(value: object) -> bool:
    return isinstance(value, str) and value.strip() in MISSING_SYMBOLS


def is_year_like(v: float | None) -> bool:
    return v is not None and float(v).is_integer() and 1900 <= v <= 2100
