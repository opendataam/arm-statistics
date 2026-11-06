"""Parse reporting periods from publication titles and table headers.

Armstat titles describe the reporting period in several ways::

    "Consumer price index in the Republic of Armenia in January-September of 2026"
    "Socio-Economic Situation of RA, January 2026"
    "Number of Permanent Population of RA as of 1 October in 2026"
    "Food Security and Poverty, January-March 2026"
    "Environment and Natural Resources in the Republic of Armenia for 2025"
    "National Accounts of Armenia, 1990-1993"

The result is a :class:`Period` with a type, start and end dates.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

MONTHS_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
             "october", "november", "december"]
_M = "|".join(MONTHS_EN)
# Armenian and Russian month stems (genitive / locative forms share the stem)
MONTH_STEMS_HY = ["հունվար", "փետրվար", "մարտ", "ապրիլ", "մայիս", "հունիս", "հուլիս", "օգոստոս",
                  "սեպտեմբեր", "հոկտեմբեր", "նոյեմբեր", "դեկտեմբեր"]
MONTH_STEMS_RU = ["январ", "феврал", "март", "апрел", "ма[йя]", "июн", "июл", "август", "сентябр",
                  "октябр", "ноябр", "декабр"]
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
ORDINAL = {"1st": 1, "first": 1, "2nd": 2, "second": 2, "3rd": 3, "third": 3, "4th": 4, "fourth": 4}


@dataclass(frozen=True)
class Period:
    type: str  # month | months | ytd | quarter | half | year | years | date
    start: date
    end: date

    @property
    def label(self) -> str:
        s, e = self.start, self.end
        if self.type == "date":
            return s.isoformat()
        if self.type == "month":
            return f"{s:%Y-%m}"
        if self.type in ("year",):
            return str(s.year)
        if self.type == "years":
            return f"{s.year}-{e.year}"
        if self.type == "quarter":
            return f"{s.year}-Q{(s.month - 1) // 3 + 1}"
        if self.type == "half":
            return f"{s.year}-H{1 if s.month == 1 else 2}"
        return f"{s:%Y-%m}..{e:%Y-%m}"


def _month_end(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def _months_period(y: int, m1: int, m2: int) -> Period:
    if m1 == 1 and m2 == 12:
        return Period("year", date(y, 1, 1), date(y, 12, 31))
    if m1 == m2:
        return Period("month", date(y, m1, 1), _month_end(y, m1))
    kind = "ytd" if m1 == 1 else "months"
    if m2 - m1 == 2 and m1 in (1, 4, 7, 10) and kind != "ytd":
        kind = "quarter"
    return Period(kind, date(y, m1, 1), _month_end(y, m2))


def parse_title_period(title: str | None) -> Period | None:
    """Parse the reporting period from an English publication title."""
    if not title:
        return None
    t = " ".join(title.lower().replace("–", "-").split())

    # "as of 1 october in 2026", "as of january 1, 2026", "as of 1st january, 2026"
    m = re.search(rf"as of (\d{{1,2}})(?:st|nd|rd|th)? ({_M}),? (?:in |of )?((?:19|20)\d\d)", t) or \
        re.search(rf"as of ({_M}) (\d{{1,2}})(?:st|nd|rd|th)?,? (?:in |of )?((?:19|20)\d\d)", t)
    if m:
        a, b, y = m.groups()
        day, month = (int(a), b) if a.isdigit() else (int(b), a)
        d = date(int(y), MONTHS_EN.index(month) + 1, day)
        return Period("date", d, d)

    # month ranges: "january-september of 2026", "january - december 2025"
    m = re.search(rf"({_M})\s*-\s*({_M}),?\s*(?:of\s+)?((?:19|20)\d\d)", t)
    if m:
        return _months_period(int(m.group(3)), MONTHS_EN.index(m.group(1)) + 1, MONTHS_EN.index(m.group(2)) + 1)

    # quarters / halves: "i quarter 2026", "first half of 2025"
    m = re.search(r"\b(i{1,3}|iv|1st|2nd|3rd|4th|first|second|third|fourth) quarter (?:of )?((?:19|20)\d\d)", t)
    if m:
        q = ROMAN.get(m.group(1)) or ORDINAL[m.group(1)]
        return _months_period(int(m.group(2)), 3 * q - 2, 3 * q)
    m = re.search(r"\b(first|second|1st|2nd|i|ii) (?:half|semester) (?:of )?((?:19|20)\d\d)", t)
    if m:
        h = ROMAN.get(m.group(1)) or ORDINAL[m.group(1)]
        y = int(m.group(2))
        return Period("half", date(y, 1 if h == 1 else 7, 1), _month_end(y, 6 if h == 1 else 12))

    # single month: "january 2026", "in may of 2019"
    m = re.search(rf"\b({_M}),?\s*(?:of\s+)?((?:19|20)\d\d)", t)
    if m:
        mo = MONTHS_EN.index(m.group(1)) + 1
        return _months_period(int(m.group(2)), mo, mo)

    # year ranges "1990-1993", "2013-2017"
    m = re.search(r"\b((?:19|20)\d\d)\s*-\s*((?:19|20)\d\d)\b", t)
    if m and int(m.group(2)) > int(m.group(1)):
        return Period("years", date(int(m.group(1)), 1, 1), date(int(m.group(2)), 12, 31))

    # a single year; when several, take the last (e.g. "... 2025 (2024)" -> 2024 is the data year)
    years = re.findall(r"\b((?:19|20)\d\d)\b", t)
    if years:
        y = int(years[-1])
        return Period("year", date(y, 1, 1), date(y, 12, 31))
    return None


_NORM_DROP = re.compile(
    r"\b(" + "|".join(MONTHS_EN) + r")\b|"
    r"(" + "|".join(MONTH_STEMS_HY) + r")[Ա-և]*|"
    r"(" + "|".join(MONTH_STEMS_RU) + r")[а-я]*|"
    r"\d+|թթ?\.|\bг(г|од[а-я]*)?\.?(?=\s|$)|թվական[Ա-և]*",
    re.I,
)


def normalise_title(title: str | None) -> str:
    """Strip periods, numbers and punctuation from a table title, so that the same table of
    different issues gets the same key ("... 2025թ. հունվար-մարտ" == "... 2026թ. հունվար-հունիս")."""
    if not title:
        return ""
    t = title.lower().replace("ё", "е")
    t = _NORM_DROP.sub(" ", t)
    t = re.sub(r"[^\wԱ-և]+", " ", t)
    t = re.sub(r"\b(table|таблица|աղյուսակ)\b", " ", t)
    return " ".join(t.split())
