"""Parse numbers as they are written in Armstat tables.

Handles thousand separators (spaces, NBSP, thin spaces), decimal commas, minus signs,
footnote markers (``123.4*``, ``56.7¹``) and the usual "no data" symbols.

A single comma is a decimal comma, the Armenian and Russian convention. Some publications use
English thousand separators instead: "3,018,854" can only be that, while "387,501" is decided by
its table (:func:`uses_comma_thousands`).
"""

from __future__ import annotations

import re

# Symbols that mean "no value": dash variants, "x" (confidential / not applicable), ellipsis.
MISSING_SYMBOLS = {"-", "–", "—", "x", "х", "X", "Х", "...", "…", "..", "-//-", "*", "n/a", "na"}

_SPACES_RE = re.compile(r"[\s   ]+")
_NUMBER_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
_FOOTNOTE_RE = re.compile(r"[*¹²³⁴⁵⁶⁷⁸⁹⁰)]+$")
# comma groups of three digits; a leading zero ("0,255") is never a thousand separator
_GROUPED_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(,\d{3})+$")
_MULTI_GROUPED_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(,\d{3}){2,}$")
_DECIMAL_COMMA_RE = re.compile(r"^[+-]?\d+,\d+$")
_SPACED_DECIMAL_RE = re.compile(r"^[+\-−–]?\d{1,3}([\s   ]\d{3})+,\d+%?$")


def _clean(s: str) -> str:
    """Number text without typographic minus, footnote marks, spaces and a percent sign."""
    s = s.replace("−", "-").replace("–", "-") if s[0] in "−–" else s
    s = _FOOTNOTE_RE.sub("", s)
    s = _SPACES_RE.sub("", s)
    return s[:-1] if s.endswith("%") else s


def parse_number(value: object, comma_thousands: bool = False) -> float | None:
    """Read a published number. With ``comma_thousands`` (the table uses English thousand
    separators) "387,501" is 387501, otherwise 387.501; "3,018,854" is 3018854 either way."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s or s in MISSING_SYMBOLS:
        return None
    kind = comma_kind(s)
    s = _clean(s)
    if kind == "thousands" or (comma_thousands and kind == "grouped"):
        s = s.replace(",", "")
    elif s.count(",") == 1 and "." not in s:
        s = s.replace(",", ".")
    elif "," in s and "." in s:
        s = s.replace(",", "")
    if not _NUMBER_RE.match(s):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def comma_kind(value: object) -> str | None:
    """How a number text uses its comma: 'thousands' ("3,018,854": only thousand separators fit),
    'grouped' ("387,501": thousands or decimals), 'decimal' ("12,5", "0,255", "1,2345",
    "1 203,161": only a decimal comma fits) or None: no comma, a dot as well, not a number, or
    spaces anywhere but between the thousands of a decimal ("6,686\n949", "150,0 17", "102, 104"
    hold two numbers or a misprint)."""
    if not isinstance(value, str) or "," not in value:
        return None
    t = _FOOTNOTE_RE.sub("", value.strip())
    if _SPACES_RE.search(t.strip()):
        return "decimal" if _SPACED_DECIMAL_RE.match(t.strip()) else None
    s = _clean(t)
    if "." in s:
        return None
    if _MULTI_GROUPED_RE.match(s):
        return "thousands"
    if _GROUPED_RE.match(s):
        return "grouped"
    if _DECIMAL_COMMA_RE.match(s):
        return "decimal"
    return None


def uses_comma_thousands(texts) -> bool:
    """Whether the "387,501" numbers among the cell texts of one table have thousand separators.

    Yes when the table has such numbers and no decimal comma, or when one of its numbers has
    several comma groups ("1,504,962" next to percentages "21,6"). One decimal comma per ten
    grouped numbers is taken for a misprint ("5,06" among "17,625", "12,121" ...). Tables where
    three decimals are genuine (indices, exchange rates) have other decimal commas: "0,852",
    "1,48", "1 203,161".
    """
    n = {"thousands": 0, "grouped": 0, "decimal": 0}
    for t in texts:
        kind = comma_kind(t)
        if kind:
            n[kind] += 1
    if not n["grouped"]:
        return False
    return n["thousands"] > 0 or n["decimal"] * 10 <= n["grouped"]


def is_missing_symbol(value: object) -> bool:
    return isinstance(value, str) and value.strip() in MISSING_SYMBOLS


def is_year_like(v: float | None) -> bool:
    return v is not None and float(v).is_integer() and 1900 <= v <= 2100
