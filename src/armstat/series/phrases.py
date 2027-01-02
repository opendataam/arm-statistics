"""Period phrases in Armenian, Russian and English table headers.

Recognises phrases such as::

    2026թ. սեպտեմբեր            2026թ. հունվար-սեպտեմբերը       2025թ. սեպտեմբերի նկատմամբ
    I եռամսյակ, 2026թ. III եռամսյակում, I կիսամյակ, 2025թ.
    январь-сентябрь 2026г.      в % к сентябрю 2025г.          I квартал 2026г.
    September 2026              January-September 2025

and returns the periods in the order they appear. Armenian puts the year before the month,
Russian and English after it; a phrase without a year gets ``year=None`` (to be filled from the
context: other headers, the table title or the publication period).
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

from .labels import MONTHS_EN, MONTHS_HY, MONTHS_RU

_YEAR = r"(?:19|20)\d\d"
_HY_YEAR = rf"({_YEAR})\s*(?:թվական\w*|թ\.?)?"
_RU_YEAR = rf"({_YEAR})\s*(?:г\.?|года?)?"
_EN_YEAR = rf"({_YEAR})"
_M_HY = "|".join(MONTHS_HY)
_M_RU = "|".join(MONTHS_RU)
_M_EN = "|".join(MONTHS_EN)
# a month word with its endings, but not a name that starts like a month: Մարտունի (մարտ),
# Նոյեմբերյան (նոյեմբեր), Մայիսյան (մայիս), Мартуни (март)
# "մարտ" is also "battle" and the beginning of many names: Մարտիրոսյան, գ. Մարտիրոս, Սենթ Մարտեն, մարտական,
# մարտկոց (a battery), Եռամարտ (triathlon), "գու-մարտա-կում". It is the month as a word of its own with a case
# ending, maybe printed twice ("մարտըը"). A capital letter glued to it is not its: "մարտՈ", "մարտԱ2" (marks of notes)
_WORD_END_HY = r"(?:(?![Ա-Ֆա-և])|(?-i:(?<=[ա-և])(?=[Ա-Ֆ])))"
_MARCH_HY = (r"(?:(?<![Ա-Ֆա-և]մարտ)|(?<=\dթմարտ))"
             rf"(?=(?:ին|ից|[իընր])?[իը]?{_WORD_END_HY}|ի?(?:նկատմամբ|համեմատ))")
_NOT_MONTH_HY = rf"(?!յան|ուն)(?:(?<!մարտ)|{_MARCH_HY})"
# "46. Մարտին" in a list of names is Martin; "մարտին" without the number of a row is "in March"
_MARTIN_RE = re.compile(r"\s*\d{1,3}\.?\s+Մարտին\s*", re.I)
_NOT_MONTH_RU = r"(?!уни)"
_HY_MONTH = rf"((?:{_M_HY}){_NOT_MONTH_HY}[Ա-և]*)"
_RU_MONTH = rf"((?:{_M_RU}){_NOT_MONTH_RU}[а-я]*)"
_EN_MONTH = rf"({_M_EN})"
_ROMAN = r"(IV|I{1,3}|[1-4])"
_DASH = "[-–−₋]"  # and the signs of minus: "հունվար−հունիս", "հունվար₋մարտ"

_HY = re.compile(
    rf"(?:{_HY_YEAR}[\s,|]*)?{_HY_MONTH}\s*{_DASH}\s*\|?\s*{_HY_MONTH}"     # 1,2,3: year? m1 - m2
    rf"|(?:{_HY_YEAR}[\s,|]*)?{_HY_MONTH}"                                 # 4,5: year? month
    rf"|(?:{_HY_YEAR}[\s,|]*)?{_ROMAN}\s*(?:-?(?:ին|րդ))?\s*ե[ռո]ամսյակ\w*"  # 6,7: year? quarter ("եոամսյակ": a typo)
    rf"|(?:{_HY_YEAR}[\s,|]*)?{_ROMAN}\s*(?:-?(?:ին|րդ))?\s*կիսամյակ\w*"   # 8,9: year? half
    rf"|{_HY_YEAR}",                                                       # 10: year
    re.I,
)
_RU = re.compile(
    rf"{_RU_MONTH}\s*{_DASH}\s*{_RU_MONTH}(?:[\s,|]*{_RU_YEAR})?"
    rf"|{_RU_MONTH}(?:[\s,|]*{_RU_YEAR})?"
    rf"|{_ROMAN}\s*квартал\w*(?:[\s,|]*{_RU_YEAR})?"
    rf"|{_ROMAN}\s*полугоди\w*(?:[\s,|]*{_RU_YEAR})?"
    rf"|{_RU_YEAR}",
    re.I,
)
_EN = re.compile(
    rf"{_EN_MONTH}\s*{_DASH}\s*{_EN_MONTH}(?:[\s,|]*{_EN_YEAR})?"
    rf"|{_EN_MONTH}(?:[\s,|]*{_EN_YEAR})?"
    rf"|{_ROMAN}\s*quarter(?:[\s,|]*(?:of\s*)?{_EN_YEAR})?"
    rf"|{_ROMAN}\s*half(?:[\s,|]*(?:of\s*)?{_EN_YEAR})?"
    rf"|{_EN_YEAR}",
    re.I,
)


@dataclass(frozen=True)
class PeriodRef:
    year: int | None
    m1: int
    m2: int
    span: tuple[int, int]  # position in the text
    form: str = "range"  # how it was written: month | range | quarter | half | year

    @property
    def kind(self) -> str:
        """month | quarter | half | year | ytd (January to month) | months (other range)"""
        if self.form in ("quarter", "half", "year", "month"):
            return self.form
        if self.m1 == 1 and self.m2 == 12:
            return "year"
        if self.m1 == self.m2:
            return "month"
        return "ytd" if self.m1 == 1 else "months"

    def with_year(self, year: int) -> PeriodRef:
        return PeriodRef(year, self.m1, self.m2, self.span, self.form)

    def dates(self) -> tuple[date, date]:
        assert self.year is not None
        return date(self.year, self.m1, 1), date(self.year, self.m2, calendar.monthrange(self.year, self.m2)[1])


def _month_no(word: str, lang: str) -> int:
    w = word.lower()
    stems = {"hy": MONTHS_HY, "ru": MONTHS_RU, "en": MONTHS_EN}[lang]
    for i, s in enumerate(stems):
        if re.match(s, w):
            return i + 1
    raise ValueError(word)


def _roman(s: str) -> int:
    return {"i": 1, "ii": 2, "iii": 3, "iv": 4}.get(s.lower()) or int(s)


def text_lang(text: str) -> str:
    if re.search(r"[Ա-և]", text):
        return "hy"
    if re.search(r"[а-яА-Я]", text):
        return "ru"
    return "en"


def find_periods(text: str | None) -> list[PeriodRef]:
    """All period phrases of a header text, in order of appearance."""
    if not text or _MARTIN_RE.fullmatch(text):
        return []
    lang = text_lang(text)
    t = text.replace(" ", " ")
    out: list[PeriodRef] = []
    if lang == "hy":
        for m in _HY.finditer(t):
            g = m.groups()
            if g[1]:
                y = int(g[0]) if g[0] else None
                out.append(PeriodRef(y, _month_no(g[1], "hy"), _month_no(g[2], "hy"), m.span(), "range"))
            elif g[4]:
                y = int(g[3]) if g[3] else None
                mo = _month_no(g[4], "hy")
                out.append(PeriodRef(y, mo, mo, m.span(), "month"))
            elif g[6]:
                q = _roman(g[6])
                out.append(PeriodRef(int(g[5]) if g[5] else None, 3 * q - 2, 3 * q, m.span(), "quarter"))
            elif g[8]:
                h = _roman(g[8])
                out.append(PeriodRef(int(g[7]) if g[7] else None, 1 if h == 1 else 7, 6 if h == 1 else 12, m.span(),
                                     "half"))
            elif g[9]:
                out.append(PeriodRef(int(g[9]), 1, 12, m.span(), "year"))
        return _merge_bare_month_ranges(_merge_years(out, t), t)
    rx = _RU if lang == "ru" else _EN
    for m in rx.finditer(t):
        g = m.groups()
        if g[0]:
            out.append(PeriodRef(int(g[2]) if g[2] else None, _month_no(g[0], lang), _month_no(g[1], lang), m.span(),
                                 "range"))
        elif g[3]:
            mo = _month_no(g[3], lang)
            out.append(PeriodRef(int(g[4]) if g[4] else None, mo, mo, m.span(), "month"))
        elif g[5]:
            q = _roman(g[5])
            out.append(PeriodRef(int(g[6]) if g[6] else None, 3 * q - 2, 3 * q, m.span(), "quarter"))
        elif g[7]:
            h = _roman(g[7])
            out.append(PeriodRef(int(g[8]) if g[8] else None, 1 if h == 1 else 7, 6 if h == 1 else 12, m.span(),
                                 "half"))
        elif g[9]:
            out.append(PeriodRef(int(g[9]), 1, 12, m.span(), "year"))
    return out


def _merge_years(out: list[PeriodRef], text: str) -> list[PeriodRef]:
    """A bare year directly followed by a month phrase without a year qualifies it:
    "2017թ. | հունվար- | փետրվար" -> one period (when the months were matched separately)."""
    merged: list[PeriodRef] = []
    i = 0
    while i < len(out):
        p = out[i]
        nxt = out[i + 1] if i + 1 < len(out) else None
        if (p.form == "year" and nxt is not None and nxt.year is None
                and re.fullmatch(r"[\s|.,-]*", text[p.span[1]:nxt.span[0]])):
            merged.append(PeriodRef(p.year, nxt.m1, nxt.m2, (p.span[0], nxt.span[1]), nxt.form))
            i += 2
            continue
        merged.append(p)
        i += 1
    return merged


_BARE_MONTH_HY_RE = re.compile(rf"^(?:{_M_HY})$", re.I)


def _merge_bare_month_ranges(out: list[PeriodRef], text: str) -> list[PeriodRef]:
    """Two months without the hyphen of a range, as PDF extraction sometimes leaves them:
    "Փաստացի հունվար սեպտեմբեր" -> January-September. Only when the first month has no case
    ending and comes earlier in the year: "նոյեմբերը հոկտեմբերի նկատմամբ" (November to October)
    and "հունվարը դեկտեմբերի նկատմամբ" (January to December) are two periods."""
    merged: list[PeriodRef] = []
    i = 0
    while i < len(out):
        p = out[i]
        nxt = out[i + 1] if i + 1 < len(out) else None
        if (nxt is not None and p.form == "month" and nxt.form == "month" and nxt.m1 > p.m2
                and (nxt.year is None or nxt.year == p.year)
                and re.fullmatch(r"[\s|]+", text[p.span[1]:nxt.span[0]])):
            words = re.findall(r"[Ա-և]+", text[p.span[0]:p.span[1]])
            if words and _BARE_MONTH_HY_RE.match(words[-1]):
                merged.append(PeriodRef(p.year, p.m1, nxt.m2, (p.span[0], nxt.span[1]), "range"))
                i += 2
                continue
        merged.append(p)
        i += 1
    return merged


def strip_periods(text: str | None) -> str:
    """The text without its period phrases (used to name the measured variable)."""
    if not text:
        return ""
    if _MARTIN_RE.fullmatch(text):
        return text
    lang = text_lang(text)
    rx = {"hy": _HY, "ru": _RU, "en": _EN}[lang]
    return rx.sub(" ", text)
