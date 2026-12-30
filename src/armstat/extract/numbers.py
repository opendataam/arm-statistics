"""Parse numbers as they are written in Armstat tables.

Handles thousand separators (spaces, NBSP, thin spaces), decimal commas, minus signs,
footnote markers (``123.4*``, ``56.7¹``), the mark of a revised value (``793 602◊``) and the usual
"no data" symbols.

A single comma is a decimal comma, the Armenian and Russian convention. Some publications use
English thousand separators instead: "3,018,854" can only be that, while "387,501" is decided by
its table (:func:`uses_comma_thousands`).

A cell may hold several numbers: those of several rows or columns that the lines of a PDF table do
not separate ("9960\\n1870\\n1041", "38076 31245 121.9"), a value with the number of a footnote
("101.1 1"), a list of days ("02, 12"). :func:`parse_number` reads their digits as one number, which
the heuristics of the grid need to tell figures from words; it is no value, and
:func:`holds_several_numbers` tells such texts by the way they are written, whatever their size.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

# Symbols that mean "no value": dash variants, "x" (confidential / not applicable), ellipsis.
MISSING_SYMBOLS = {"-", "–", "—", "x", "х", "X", "Х", "...", "…", "..", "-//-", "*", "n/a", "na"}

_SPACES_RE = re.compile(r"[\s   ]+")
_NUMBER_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
# Marks after a revised value: a lozenge, or what is left of the lozenge, the asterisk and the small
# digits of the Symbol font (private use characters U+F0xx, control characters U+0080-U+009F)
REVISION_MARKS = "◊♦∗✴●•\uf02a\uf031-\uf033\uf0b1-\uf0b3\uf0e0\x80-\x9f"
# characters without a shape of their own around a number (text direction)
_INVISIBLE_RE = re.compile("[\u200b-\u200f\u202a-\u202e\ufeff]")
# the marks at the end of a number, apart or together; the number of a footnote may follow a
# revision mark ("99.5◊1", "98.4 ◊**")
_FOOTNOTE_RE = re.compile(rf"(?:\s*(?:[{REVISION_MARKS}]\d{{1,2}}|[*¹²³⁴⁵⁶⁷⁸⁹⁰){REVISION_MARKS}]))+$")
# two numbers in one cell ("2023 2024●", "102 98◊"): spaces stand between groups of three digits only
_MARKED_LIST_RE = re.compile(rf"\d\s+(?!\d{{3}}(?!\d))\d.*[{REVISION_MARKS}]", re.S)
_MARKED_YEAR_RE = re.compile(rf"^(?:19|20)\d\d\s*[*]*[{REVISION_MARKS}]")
# a number written as a figure: with a sign, a thousand separator or decimals ("1 990", "2,005", "2000.0")
_FIGURE_RE = re.compile(r"^(?:[+-]|\d[\s,]+\d{3}(?!\d)|[\d\s]+[.,]\d)")
# comma groups of three digits; a leading zero ("0,255") is never a thousand separator
_GROUPED_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(,\d{3})+$")
_MULTI_GROUPED_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(,\d{3}){2,}$")
_DECIMAL_COMMA_RE = re.compile(r"^[+-]?\d+,\d+$")
_SPACED_DECIMAL_RE = re.compile(r"^[+\-−–]?\d{1,3}([\s   ]\d{3})+,\d+%?$")


# digits apart from each other, by white space alone or beside a decimal mark
_APART_RE = re.compile(r"\d[.,]?\s+[.,]?\d")
_BLANK = r"[^\S\n\r\t\v\f]"  # spaces within a line; a tab or a line break separates numbers
# Digits apart that are one number: thousands (the digits after a space stand in threes; a space may
# be missing: "1574 629", "4 000722.0") and a space beside the decimal mark ("103. 1", "100 .4").
# A comma with a space after it is a list as well ("02, 12"), so it does not count.
_THOUSANDS = rf"[1-9]\d{{0,5}}(?:{_BLANK}+\d{{3}})+|[1-9]\d{{0,2}}(?:{_BLANK}+\d{{3}}(?:\d{{3}})?)+"
_ONE_NUMBER_RE = re.compile(
    rf"^[+\-−–]?{_BLANK}*(?:{_THOUSANDS}|\d+)(?:{_BLANK}*(?:\.{_BLANK}*|,)\d+)?{_BLANK}*%?$")
# after the text of a cell and its observation: a line of the PDF table cuts the number, this is a piece of it
CUT_MARK = "\u2502"
_SUPERSCRIPTS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_NOTE_NUMBERS_RE = re.compile(r"\s*\d{1,2}(?:\s*[,;]\s*\d{1,2})*\s*")  # "1", "1,6"


def _clean(s: str) -> str:
    """Number text without typographic minus, footnote marks, spaces and a percent sign."""
    s = s.replace("−", "-").replace("–", "-") if s[0] in "−–" else s
    s = _FOOTNOTE_RE.sub("", s)
    s = _SPACES_RE.sub("", s)
    return s[:-1] if s.endswith("%") else s


def parse_number(value: object, comma_thousands: bool = False) -> float | None:
    """Read a published number. With ``comma_thousands`` (the table uses English thousand
    separators) "387,501" is 387501, otherwise 387.501; "3,018,854" is 3018854 either way.
    A year with a revision mark ("2024◊") is a heading or a label, not a number. White space is
    dropped wherever it stands: see :func:`holds_several_numbers`."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = _INVISIBLE_RE.sub("", str(value)).strip()
    if not s or s in MISSING_SYMBOLS or _MARKED_YEAR_RE.match(s) or _MARKED_LIST_RE.search(s):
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


def holds_several_numbers(value: object) -> bool:
    """Whether the digits of a text that :func:`parse_number` reads as a number belong to several
    ("38076 31245 121.9", "35\\n33", "101.1 1", "8501 20", "02, 12") or cannot be told to be one
    ("1 1546.0": a space out of place, or the number of a footnote)."""
    if not isinstance(value, str):
        return False
    s = _FOOTNOTE_RE.sub("", _INVISIBLE_RE.sub("", value).strip()).strip()
    return _APART_RE.search(s) is not None and _ONE_NUMBER_RE.match(s) is None


def is_piece_of_number(value: object) -> bool:
    """Whether the text of an observation is marked as a piece of a number ("101.│" of 101.4), see
    :mod:`armstat.extract.glued`."""
    return isinstance(value, str) and value.endswith(CUT_MARK)


def with_superscripts(parts: Iterable[tuple[str, bool]]) -> str:
    """The text of a cell from its pieces, (text, whether it is set as superscript). Superscript
    digits at the end of a number are the number of a footnote: "85368" + "1" is "85368¹", not 853681.
    A year stays as it is: in a heading it is told by its digits ("20171")."""
    parts = [(t, sup) for t, sup in parts if t]
    text = "".join(t for t, _ in parts)
    end = len(parts)
    while end and (parts[end - 1][1] or not parts[end - 1][0].strip()):
        end -= 1
    figure, note = "".join(t for t, _ in parts[:end]), "".join(t for t, _ in parts[end:])
    if not note or not _NOTE_NUMBERS_RE.fullmatch(note):
        return text
    v = parse_number(figure)
    if v is None or holds_several_numbers(figure) or is_year_like(v, figure):
        return text
    marks = " ".join(re.findall(r"\d+", note)).translate(_SUPERSCRIPTS)
    return f"{figure}{' ' if note[0].isspace() and not figure[-1].isspace() else ''}{marks}"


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


def is_year_like(v: float | None, text: str | None = None) -> bool:
    """A number that may be a year, with a footnote or not ("2002***"). ``text``: the cell it was read
    from; a year is never written with a thousand separator or decimals ("1 990", "2000.0")."""
    return (v is not None and float(v).is_integer() and 1900 <= v <= 2100
            and (text is None or _FIGURE_RE.match(text.strip()) is None))
