"""Generic builder for periodic statistical bulletins (first used for ``sv``).

A bulletin issue contains many tables that come back in every issue. The builder turns every
numeric cell into an observation of a time series identified by

* **section** - the section code from the file name (``sv_09_26a_121.xlsx`` -> ``121``);
* **table** - the "same table" across issues: tables of a section are clustered by the similarity
  of their titles and row labels (titles differ slightly between issues and between the Word
  and Excel versions of the bulletin);
* **item** - the row label (e.g. an economic activity, a region);
* **variable** - what the column measures once periods and "in % to" phrases are removed
  (e.g. "total, mln drams (current prices)", "export");
* **unit**;
* the **indicator** = kind of value: level, % of the same period of the previous year, % of the
  previous period, % of December of the previous year, % of another reference period, share in
  total, absolute change from the same period of the previous year or from another reference
  period.

The period of a value comes from the row label (tables with months in rows), the column header,
the table title or - as a last resort - the reporting period of the issue. Values are stored as
published (``pct_*`` indicators are "percent of the reference period", i.e. 105.8 = +5.8%;
``abs_*`` indicators are differences in the unit of the level, i.e. -17.6 thousand).

A PDF table continued over several pages repeats only its row of column numbers; the following
pages take the column headers of the first page by number, and the numbers leave the headers.
"""

from __future__ import annotations

import calendar
import hashlib
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from difflib import SequenceMatcher
from functools import lru_cache
from statistics import median

from ..extract.grid import names_points, normalise
from ..extract.numbers import is_year_like
from ..extract.textfix import decode_armscii
from .align import Candidates, TableCells, align_table
from .build import Context, Dimension, Indicator, Obs, SeriesBuilder
from .crops import (
    MARZ_RE,
    CropHarvestHeadings,
    FspHeadings,
    Subject,
    block,
    by_marz,
    complete_measures,
    find_section,
    heading_rows,
    letters,
    numbers_of,
    page_sections,
    under_two_headings,
)
from .headers import labels_in_order, labels_under, noted_years, quarters_in_full, to_grid, with_years
from .labels import MONTHS_HY, normalise_label
from .matching import Group, make_signature
from .matching import cluster as match_tables
from .phrases import PeriodRef, find_periods, strip_periods
from .registry import (
    column_corrections,
    file_section,
    load_series,
    sheet_key,
    table_corrections,
    text_corrections,
)
from .stacked import NEXT, LowerTable, relabel
from .subjects import SUBJECTS, cut_beginnings, is_cut, subject_of

log = logging.getLogger(__name__)

# --------------------------------------------------------------------------- measures

_SHARE_RE = re.compile(r"(?:ընդամենի|ընդհանուրի)\s*նկատմամբ|ընդամենը\s+[\w\u0531-\u0587]+\s+[\w\u0531-\u0587]*\s*նկատմամբ|"
                       r"տեսակարար\s*կշի|կառուցվածք|в\s*%\s*к\s*итогу|удельн\w*\s*вес|структур|share|"
                       r"% of total", re.I)
_DEC_RE = re.compile(r"նախորդ\s*տարվա\s*դեկտեմբեր|декабр\w*\s*предыдущ|december of the previous year", re.I)
_REF_RE = re.compile(r"նկատմամբ|համեմատ|\bв\s*%\s*к\b|\bк\s|по сравнению|compared|\bto\b|\bover\b", re.I)
_YOY_RE = re.compile(r"նախորդ\s*տարվա\s*(?:համապատասխան|նույն|նկատմամբ|համեմատ)|"
                     r"соответствующ\w*\s*период\w*\s*предыдущ|предыдущ\w*\s*год|"
                     r"same period of the previous year|previous year", re.I)
_REF_AFTER_RE = re.compile(r"^[\s|.,-]*(?:-?ի\s*)?(?:նկատ[-\s\u00ad]*մամբ|համեմատ)", re.I)
# "նկատմամբ" after a word that is no period: a ratio to GDP, to the average of the republic, or no ratio
# at all, "HIV positive" ("ՄԻԱՎ-ի նկատմամբ դրական"), "persons in respect of whom", "crimes against minors"
_TO_RE = re.compile(r"([\u0531-\u0587]+)\s+նկատմամբ", re.I)
_PERIOD_WORD_RE = re.compile(rf"տար|ամս|ժամանակ|եռ|կիս|օր|շրջան|բազ|թվական|ով$|{'|'.join(MONTHS_HY)}", re.I)
_TO_GDP_RE = re.compile(r"ՀՆԱ\s*-?\s*ի[\s|]+նկատ")
# a row of shares in a table in drams: "%-ով ՀՆԱ-ի նկատմամբ", "%-ով հարկային եկամուտների նկատմամբ"
_ROW_PER_CENT_RE = re.compile(r"\W*%.*նկատ[-\s\u00ad]*մամբ", re.S)
# "31.03.2021" is read as the year; the day and the month before it
_DAY_RE = re.compile(r"(?<![\d.])(\d\d)\.(0[1-9]|1[0-2])\.\s*$")
_BASE_RE = re.compile(r"\s*(?:թ\.?|թվական\w*)?\s*=\s*100")
_DAY_OF_YEAR_RE = re.compile(r"(?<![\d.])\d\d\.(?:0[1-9]|1[0-2])\.\s*(?=(?:19|20)\d\d)")
# "%, 2017թ. նույն ամսվա նկատմամբ"
_SAME_MONTH_RE = re.compile(r"նույն\s+\w+(?=\s+նկատմամբ)")
# "in 2015-2016, as of 1 January" over columns of years
_NEW_YEARS_RE = re.compile(r"թթ\.?\s*հունվարի\s*1\s*(?:-\s*ի\s*)?դրությամբ", re.I)
_YEAR_PAIR_RE = re.compile(r"(?:19|20)\d\d[^\d/|]{0,8}/\s*(?:19|20)\d\d")  # "2019թ. / 2018թ."
_CHANGE_SIGN_RE = re.compile(r"%|\+\s*/?\s*[-–−]")
_DIFFERENCE_RE = re.compile(r"(?:^|\|)\s*\+\s*/?\s*[-–−]\s*(?:$|\|)|\(\s*\+\s*/?\s*[-–−]\s*\)|կետ,\s*\+\s*/?\s*[-–−]")
_CUT_TO_RE = re.compile(r"[\s|.,]*նկատ[-\s\u00ad]+մամբ")
_SAME_PERIOD_RE = re.compile(r"[\s.|թ]*(?:նույն|համա-?\s*պա-?\s*տաս-?\s*խան)")  # after a year
_AS_OF_RE = re.compile(r"(?:\b1\s*-?\s*)?(?:\bի\s+|\bվերջի\s+)?դրությամբ")
_AS_OF_FIRST_RE = re.compile(r"\s*1\s*-?\s*ի\s+դրությամբ")
_BEFORE_RE = re.compile(r"մինչև[\s|]*$", re.I)
_QUARTER_FIRST_RE = re.compile(r"\b((?:IV|I{1,3})\s+(?:եռամսյակ|կիսամյակ))\s+((?:19|20)\d\d\s*թ\.?)")  # "IV եռամսյակ 2022թ."
_ROMAN_PART_RE = re.compile(r"^\s*(XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)\s*[◊*\uf000-\uf0ff]*\s*$")
_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11,
          "XII": 12}
_PREV_RE = re.compile(r"նախորդ\s*(?:ամս|ժամանակաշրջան|եռամսյակ|կիսամյակ)|предыдущ\w*\s*(?:месяц|период|квартал)|"
                      r"previous (?:month|period|quarter)", re.I)
_MEASURE_WORDS_RE = re.compile(r"%-?ով|(?<!որոնց )(?<!ՄԻԱՎ-ի )(?<!անչափահասների )նկատմամբ|համեմատ(?:ությամբ)?|\bв\s*%\s*к\b|\bк\b|%|"
                               r"նախորդ\s*տարվա\s*համապատասխան\s*\w*|նախորդ\s*\w+|ընդամենի|"
                               r"соответствующ\w*\s*\w*|предыдущ\w*\s*\w*", re.I)

_EN_MEASURE_WORDS_RE = re.compile(r"\bin\s*%(?:\s*(?:to|of|over))?|\bas\s*%\s*of\b|%|"
                                  r"\b(?:the\s+)?(?:same|corresponding)\s+period\s+of\s+(?:the\s+)?previous\s+year\b|"
                                  r"\b(?:the\s+)?previous\s+(?:year|month|period|quarter)\b", re.I)

_HEADER_HYPHEN_RE = re.compile(r"(?<=[\u0531-\u0587а-яё])[-\u00ad]\s*\|\s*(?=[\u0531-\u0587а-яё])")

_HY_END = r"(?![Ա-և])"  # end of an Armenian word: "դրամ" but not "դրամական" (monetary)

UNITS = [  # (regex, code, hy, ru, en); compound units before the simple ones they contain
    (r"(?:մլրդ|միլիարդ)\.?\s*(?:ՀՀ\s*)?դրամ|(?:млрд|миллиард\w*)\.?\s*драм", "bln_amd", "մլրդ դրամ", "млрд драмов", "billion drams"),
    (r"(?:մլն|միլիոն)\.?\s*(?:ՀՀ\s*)?դրամ|(?:млн|миллион\w*)\.?\s*драм", "mln_amd", "մլն դրամ", "млн драмов", "million drams"),
    (r"(?:հազ(?:ար)?\.?|(?<!\d)1\s?000)\s*(?:ՀՀ\s*)?դրամ|тыс(?:яч\w*)?\.?\s*драм", "th_amd", "հազ. դրամ", "тыс. драмов", "thousand drams"),
    (rf"(?<![\w.])դրամ(?:ով|ի|ը|ից)?{_HY_END}|(?<![\w.])драм", "amd", "դրամ", "драмов", "drams"),
    (r"(?:մլրդ|միլիարդ)\.?\s*(?:ԱՄՆ\s*)?դոլար|(?:млрд|миллиард\w*)\.?\s*(?:долл|\$)", "bln_usd", "մլրդ ԱՄՆ դոլար", "млрд долл. США",
     "billion US dollars"),
    (r"(?:մլն|միլիոն)\.?\s*(?:ԱՄՆ\s*)?դոլար|(?:млн|миллион\w*)\.?\s*(?:долл|\$)", "mln_usd", "մլն ԱՄՆ դոլար", "млн долл. США",
     "million US dollars"),
    (r"հազ(?:ար)?\.?\s*(?:ԱՄՆ\s*)?դոլար|тыс(?:яч\w*)?\.?\s*долл", "th_usd", "հազ. ԱՄՆ դոլար", "тыс. долл. США",
     "thousand US dollars"),
    (r"(?:մլն|միլիոն)\.?\s*(?:տոննա|տ)\.?\s*[-.]?\s*կմ|(?:млн|миллион\w*)\.?\s*т(?:онно)?\.?\s*[-.]?\s*км", "mln_tkm", "մլն տոննա-կմ",
     "млн тонно-км", "million tonne-km"),
    (r"(?:մլն|միլիոն)\.?\s*ուղևոր\w*\.?\s*[-.]?\s*կմ|(?:млн|миллион\w*)\.?\s*пасс\w*\.?\s*[-.]?\s*км", "mln_pkm", "մլն ուղևոր-կմ",
     "млн пассажиро-км", "million passenger-km"),
    (r"հազ(?:ար)?\.?\s*ուղևոր|тыс(?:яч\w*)?\.?\s*пассаж", "th_passengers", "հազ. ուղևոր", "тыс. пассажиров",
     "thousand passengers"),
    (r"(?:հազ(?:ար)?\.?|(?<!\d)1\s?000)\s*տոննա|тыс(?:яч\w*)?\.?\s*тонн", "th_t", "հազ. տոննա", "тыс. тонн", "thousand tonnes"),
    (rf"(?<![\w.])տոննա(?:ով|յի|ն)?{_HY_END}(?!\s*-)|(?<![\w.])тонн(?![\w-])", "t", "տոննա", "тонн", "tonnes"),
    (r"(?:հազ(?:ար)?\.?|(?<!\d)1\s?000)\s*մարդ|тыс(?:яч\w*)?\.?\s*человек", "th_persons", "հազ. մարդ", "тыс. человек", "thousand persons"),
    (rf"(?<![\w.])մարդ(?:ու|իկ|կանց|ը)?{_HY_END}|(?<![\w.])человек", "persons", "մարդ", "человек", "persons"),
    (r"(?:մլն|միլիոն)\.?\s*կվտ|(?:млн|миллион\w*)\.?\s*квт", "mln_kwh", "մլն կՎտ·ժ", "млн кВт·ч", "million kWh"),
    (r"հազ(?:ար)?\.?\s*քառ\.?\s*մ|тыс(?:яч\w*)?\.?\s*кв\.?\s*м", "th_m2", "հազ. քառ. մ", "тыс. кв. м", "thousand square metres"),
    (r"(?:մլն|միլիոն)\.?\s*(?:խոր\.?\s*մ|մ3|մ³)|(?:млн|миллион\w*)\.?\s*(?:куб\.?\s*м|м3|м³)", "mln_m3", "մլն խոր. մ", "млн куб. м",
     "million cubic metres"),
    (r"հազ(?:ար)?\.?\s*(?:խոր\.?\s*մ|մ3|մ³)|тыс(?:яч\w*)?\.?\s*(?:куб\.?\s*м|м3|м³)", "th_m3", "հազ. խոր. մ", "тыс. куб. м",
     "thousand cubic metres"),
    (rf"հազ(?:ար)?\.?\s*հա{_HY_END}|тыс(?:яч\w*)?\.?\s*га(?![а-я])", "th_ha", "հազ. հա", "тыс. га", "thousand hectares"),
    (rf"(?<![\w.])հա{_HY_END}(?!\.)|(?<![\w.])га(?![а-я.])", "ha", "հա", "га", "hectares"),
    (r"հազ(?:ար)?\.?\s*գլուխ|тыс(?:яч\w*)?\.?\s*голов", "th_heads", "հազ. գլուխ", "тыс. голов", "thousand heads"),
    (rf"(?:մլն|միլիոն)\.?\s*հատ{_HY_END}|(?:млн|миллион\w*)\.?\s*шт", "mln_pcs", "մլն հատ", "млн штук",
     "million pieces"),
    (rf"հազ(?:ար)?\.?\s*հատ{_HY_END}|тыс(?:яч\w*)?\.?\s*шт", "th_pcs", "հազ. հատ", "тыс. штук", "thousand pieces"),
    (rf"(?<![\w.])հատ{_HY_END}|(?<![\w.])шт(?:ук)?(?![а-я])", "pcs", "հատ", "штук", "pieces"),
    (r"100\s*000\s*բնակչ|на\s*100\s*000\s*(?:человек|населения|жителей)", "per_100k", "100 000 բնակչի հաշվով",
     "на 100 000 человек населения", "per 100,000 population"),
    (r"(?<!\d)1\s?000\s*բնակչ|на\s*1\s?000\s*(?:человек|населения|жителей)", "per_1000",
     "1000 բնակչի հաշվով", "на 1000 человек населения", "per 1,000 population"),
    # "միավոր" = number of units, but not "վարչատարածքային միավոր" (administrative unit) or
    # "չափման միավոր" (unit of measure)
    (rf"(?<![\w.])(?<!ային )(?<!ման )միավոր(?:ներ)?(?:ի|ով|ը)?{_HY_END}|(?<![\w.])единиц", "units", "միավոր",
     "единиц", "units (number)"),
]
_UNIT_RES = [(re.compile(rx, re.I), code, hy, ru, en) for rx, code, hy, ru, en in UNITS]
# "% of total" / "structure": a level column of such a table without a unit of its own is a share
_STRUCT_RE = re.compile(r"կառուցվածք|բաշխվածություն|структур|распределени", re.I)
_TOTAL_RE = re.compile(r"^\s*(?:ը\s*ն\s*դ\s*ա\s*մ\s*ե\s*ն\s*ը|ընդամենը|всего|итого|total)\b", re.I)
# "growth rate, %" columns of a structure table are not shares
_GROWTH_RE = re.compile(r"աճի\s*տեմպ|темп\w*\s*(?:рост|прирост)|growth\s*rate", re.I)
_PCT_UNIT_RE = re.compile(r"%|տոկոս|процент", re.I)
# an absolute change ("բացարձակ փոփոխությունը", "բացարձակ ցուցանիշի աճը / նվազումը", "абсолютное
# изменение"): a difference in the unit of the level, not a ratio. "Բացարձակ թվաքանակ" (absolute
# number) is a level; "բացարձակ ցուցանիշի փոփոխությունը, %" is the change of the absolute number
# in percent (of demographic rates beside it), a ratio.
_ABS_CHANGE_RE = re.compile(
    r"բացարձակ\S*(?:\s+\S+){0,3}?\s+(?:փոփոխ|փոխու|փոխութ|աճ(?![\u0531-\u0587])|աճը|նվազ)|"
    r"абсолютн\w*\s+(?:\S+\s+)?(?:изменени|прирост|увеличени|уменьшени|снижени)|"
    r"(?:изменени|прирост|увеличени|уменьшени|снижени)\w*\s+(?:\S+\s+){0,2}?абсолютн|"
    r"absolute\s+(?:change|increase|decrease|growth)", re.I)
_DIFFERENCES = {"prev": "abs_prev", "yoy": "abs_yoy", "dec": "abs_dec", "ref_explicit": "abs_ref"}
_PLUS_MINUS_RE = re.compile(r"(?:^|\|)\s*\(?\+\s*/?\s*[-–−]\)?\s*(?:$|\|)")  # "2019թ. / 2018թ. | + / -"
# "ապրիլի 1-ի դրությամբ": the first day of the month just named; the lines of a heading printed several
# times over itself repeat "ապրիլի 1" and leave "-ի դրությամբ" to the end
_FIRST_DAY_RE = re.compile(r"[ի\s]*0?1(?!\d|\s*\d{3}|[.,]\d)")
# "հունվարի 1-ի դրությամբ" of the years over the columns, not of a year of its own
_NEW_YEAR_RE = re.compile(r"(?<!\d)(?<!\d\s)(?<!թ)(?<!թ[.\s])(?<!թ\.\s)հունվարի\s*1\s*(?:-\s*ի\s*)?դրությամբ", re.I)
_RATIO_RE = re.compile(r"%|տոկոսներով|в\s*процентах|\bper\s*cent\b|\bpercent\b", re.I)
# the period compared with: followed by "նկատմամբ" / "համեմատ", maybe after one word ("2003թ. տարեվերջի
# նկատմամբ", "2007թ. I կիսամ- յակի նկատմամբ")
_COMPARED_WITH_RE = re.compile(r"^[\s|.,-]*(?:-?ի\s*)?(?:[\u0531-\u0587]+\s+)?(?:նկատ[-\s\u00ad]*մամբ|համե[-\s\u00ad]*մատ)")
# a year with its abbreviation ("2003թ.", or "2003Ã." of a misread font); two or more in a row
_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_YEAR_LIST_RE = re.compile(r"(?<!\d)(?:(?:19|20)\d\d[^\d\s|]{0,2}\.?\s+)+(?:19|20)\d\d(?!\d)")
_PCT_TITLE_RE = re.compile(r"(?:^|[\s,(])(?:%|տոկոսներով|в\s*процентах)\)?\s*$", re.I)
# "absolute and relative indicators": columns of different units, the title unit is not theirs
_MIXED_TITLE_RE = re.compile(r"հարաբերական|относительн", re.I)


@lru_cache(maxsize=500_000)
def find_unit(text: str | None) -> tuple[str | None, str]:
    """(unit code, text without the unit)."""
    if not text:
        return None, ""
    for rx, code, *_ in _UNIT_RES:
        if rx.search(text):
            return code, rx.sub(" ", text)
    return None, text


def find_units(text: str | None) -> list[str]:
    """All distinct unit codes mentioned in ``text`` (a compound unit hides the simple one inside it)."""
    found: list[str] = []
    rest = text or ""
    for rx, code, *_ in _UNIT_RES:
        if rx.search(rest):
            found.append(code)
            rest = rx.sub(" ", rest)
    return found


def title_unit(title: str | None) -> str | None:
    """The unit of a whole table when its title names exactly one ("…, 2025-2026թթ., մլն դրամ").

    Titles with percentages ("…, մլն դրամ … տոկոսադրույքները %": two tables under one title) and
    titles of "absolute and relative indicators" do not give a unit.
    """
    if not title or _MIXED_TITLE_RE.search(title) or "%" in title:
        return None
    units = find_units(title)
    return units[0] if len(units) == 1 else None


def _clean(text: str | None) -> str:
    t = normalise_label(text or "")
    t = re.sub(r"(?<=[Ա-ևa-zа-я\)])\d{1,2}\b", "", t)  # footnote numbers glued to words
    t = re.sub(r"\[\d+\]|\*+\)?", "", t)
    t = re.sub(r"[\s|`՝,:;]+", " ", t)
    t = t.strip(" .-–")
    if t.count("(") > t.count(")"):
        t = t.lstrip("(") if t.startswith("(") and ")" not in t else t + ")"
    elif t.count(")") > t.count("("):
        t = t.rstrip(")")
    return t.strip()


_LEADING_CODE_RE = re.compile(r"^\s*[A-Z0-9][A-Z0-9+.,\-]*\s+(?=[\u0531-\u0587а-яА-Яa-z])")
_STOPWORDS = {"ընդամենը", "ընդամենի", "այդ", "թվում", "որից", "всего", "итого", "том", "числе", "из", "них"}


def loose_key(text: str | None, drop_code: bool = False, stopwords: bool = False) -> str:
    """Matching key that ignores spacing, hyphenation, punctuation, footnote marks, the Armenian
    definite article (-ը) and, optionally, a leading classification code ("B+C+D+E ...")."""
    t = _LEADING_CODE_RE.sub("", (text or "").strip()) if drop_code else (text or "")
    t = _clean(t)
    t = re.sub(r"-\s+", "", t)  # line-break hyphenation: "նկատ- մամբ"
    words = re.findall(r"[\w\u0531-\u0587]+", t.lower())
    out = []
    for w in words:
        if stopwords and w in _STOPWORDS:
            continue
        if len(w) > 3 and w.endswith("ը"):
            w = w[:-1]
        out.append(w)
    return "".join(out)


# a number that says how much, not a code: "31 և ավելի մարդ", "6-15 մարդ", "9 տարեկան", "0.75 դրույքով", "2 սենյակ",
# "25-100 մ"; and the year of a day, "2008 թ. հունվարի 1-ի դրությամբ". A code has a point after it or several in it.
# Not mm and kW: "63-355 մմ" is the only size of that product, its name is right without the number in the key
_QUANTITY_RE = re.compile(
    r"(?P<number>\d+(?:[.,]\d+)?(?:\s*[-–—]\s*\d+(?:[.,]\d+)?)?\+?(?=\s*(?:(?:և|եւ|եվ)[\s-]*(?:ավել|բարձր|ցածր|պակաս)|մարդ\b|"
    r"տարեկան|տարի\b|տարին\b|տարուց|տարիքը|ամիս|ամսից|ամսական|օրական|դրույքով|երեխա|սենյակ|հազ\b|հեկտար|մ\b))|"
    r"(?:19|20)\d\d(?=\s*թ.*դրությամբ))", re.I)
_IN_WORD_HYPHEN_RE = re.compile(r"(?<=[ա-և])[-\xad]\s*(?=[ա-և])")  # "տարե-կան", "ավե- լի"


def row_key(label: str | None, points: bool = False) -> str:
    """Matching key of a row: without the code before its name, but with a number that tells the rows apart, the
    size in "31 and more persons" or the number of an observation point (``points``)."""
    name = _IN_WORD_HYPHEN_RE.sub("", (label or "").strip())
    if not (m := _QUANTITY_RE.match(name)):
        return loose_key(label, drop_code=not points)
    # "1-6" is not "16", "0.5" is not "05", but "10 – 49" is "10-49" and "0,5" is "0.5"
    number = re.sub(r"[–—]", "-", re.sub(r"\s", "", m["number"])).replace(",", ".")
    return number + loose_key(name[m.end():])


_HY_LETTER_RE = re.compile(r"[Ա-Ֆա-և]")
_LATIN_LETTER_RE = re.compile(r"[A-Za-z]")
_CYRILLIC_LETTER_RE = re.compile(r"[А-Яа-яЁё]")
_ROMAN_TOKEN_RE = re.compile(r"^[(\[]?(?:XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)[.)\],;:]*$")
# a token with letters of both scripts ("եռ./qrtr", "կկալ/օրkcal/day") is cut into runs
_SCRIPT_RUN_RE = re.compile(r"[Ա-և՚-՟]+[^\sA-Za-zԱ-և]*|"
                            r"[A-Za-z]+[^\sA-Za-zԱ-և]*|[^\sA-Za-zԱ-և]+")


def _token_lang(token: str) -> str | None:
    if _HY_LETTER_RE.search(token):
        return "hy"
    if _CYRILLIC_LETTER_RE.search(token):
        return "ru"
    if _LATIN_LETTER_RE.search(token) and not _ROMAN_TOKEN_RE.match(token):
        return "en"
    return None  # numbers, punctuation, Roman numerals


def _split_level(text: str) -> tuple[str, str]:
    tokens: list[str] = []
    for tok in text.split():
        if _HY_LETTER_RE.search(tok) and _LATIN_LETTER_RE.search(tok):
            # "կկալ/օրkcal/day" -> "կկալ/օր", "kcal/day": runs of one script stay together
            runs: list[list] = []
            for run in _SCRIPT_RUN_RE.findall(tok):
                lang = _token_lang(run)
                if runs and (lang is None or lang == runs[-1][0]):
                    runs[-1][1] += run
                else:
                    runs.append([lang, run])
            tokens += [run.rstrip("/") or run for _lang, run in runs]
        else:
            tokens.append(tok)
    langs = [_token_lang(tok) for tok in tokens]
    if not any(langs):
        return text, text  # "2021", "I", "100.0": both languages
    # numbers and punctuation go with the preceding word ("Export 1", "մակարդակը, %"); leading ones
    # with the first word
    current = next(lang for lang in langs if lang)
    out: dict[str, list[str]] = {"hy": [], "en": [], "ru": []}
    for tok, lang in zip(tokens, langs, strict=True):
        current = lang or current
        if tok != "/":
            out[current].append(tok)
    return " ".join(out["hy"]), " ".join(out["en"])


@lru_cache(maxsize=500_000)
def split_bilingual(text: str | None) -> tuple[str | None, str | None]:
    """Armenian and English parts of a label of a bilingual (Armenian-English) table.

    ``"Աղքատության մակարդակը, % Poverty incidence, %"`` -> ``("Աղքատության մակարդակը, %",
    "Poverty incidence, %")``. Levels of a heading (``"a | b"``) are split one by one: a level
    without Armenian words is left out of the Armenian part, a level of numbers belongs to both.
    A label without Armenian words keeps its text as the Armenian part, so that it still has a key.
    """
    if not text or not _LATIN_LETTER_RE.search(text):
        return text, None
    hy_parts, en_parts = [], []
    for level in text.split("|"):
        level = level.strip()
        if not level:
            continue
        hy, en = _split_level(level)
        if hy:
            hy_parts.append(hy)
        if en:
            en_parts.append(en)
    hy_text = " | ".join(hy_parts)
    en_text = " | ".join(en_parts)
    n_hy, n_en = len(_HY_LETTER_RE.findall(hy_text)), len(_LATIN_LETTER_RE.findall(en_text))
    if n_hy == 0 or (n_hy < 3 and n_en > 3 * n_hy):  # an English label ("Structure ... %-ով in %")
        hy_text = text
    return hy_text, (en_text if _LATIN_LETTER_RE.search(en_text) else None)


_LATIN1_HIGH_RE = re.compile(r"[\u00b2-\u00fd]")


@lru_cache(maxsize=500_000)
def repair_armscii(text: str | None) -> str | None:
    """Decode words of old PDF and Word files in legacy Armenian fonts that extraction left as
    Latin-1 ("10. ÎáõÉïÇí³ïáñÝ»ñ" -> "10. Կուլտիվատորներ", also spaced letters "ñ Ï ñ ÛÇ").

    A level of a heading is repaired when it has no Armenian or Cyrillic letters and at least two
    characters of the ArmSCII range; within it, a word is decoded when at least half of its letters
    are in that range ("m²" alone is left alone).
    """
    if not text or not _LATIN1_HIGH_RE.search(text):
        return text
    levels = []
    for level in text.split(" | "):
        if (len(_LATIN1_HIGH_RE.findall(level)) >= 2 and not _HY_LETTER_RE.search(level)
                and not _CYRILLIC_LETTER_RE.search(level)):
            words = []
            for w in level.split(" "):
                high = len(_LATIN1_HIGH_RE.findall(w))
                letters = sum(1 for c in w if c.isalpha() and not _LATIN1_HIGH_RE.match(c))
                words.append(decode_armscii(w) if high and high >= letters else w)
            level = " ".join(words)
        levels.append(level)
    return " | ".join(levels)


_SPLIT_WORD_RE = re.compile(r"([Ա-և]+)-\s+(?=[ա-և])")
# not before a day or "the end of": "2012թ. դեկտեմ-բերի վերջը" would be read as the month compared with
_SPLIT_MONTH_RE = re.compile(r"([Ա-և]+)-(?=([ա-և]+)(?![ա-և]|\s+(?:վերջ|\d)))")
_MONTH_WORD_RE = re.compile(rf"^(?:{'|'.join(MONTHS_HY)})(?!յան|ուն)[Ա-և]*$", re.I)  # "օգոստոսը"


def join_split_months(label: str) -> str:
    """Join a month cut by a hyphen only: "2013թ. սեպ-տեմբեր", "հունվար-սեպտեմ-բերը"."""
    return _SPLIT_MONTH_RE.sub(lambda m: m[1] if _MONTH_WORD_RE.match(m[1] + m[2]) and not _MONTH_WORD_RE.match(m[1]) else m[0],
                               label)


def join_split_words(label: str) -> str:
    """Join a word hyphenated at a line end of the header ("փետր- վար", "II եռամս- յակ"), which
    the periods would miss. A month before the hyphen begins a range and stays
    ("հունվար- դեկտեմ- բեր" is "հունվար- դեկտեմբեր")."""
    return _SPLIT_WORD_RE.sub(lambda m: m.group(0) if _MONTH_WORD_RE.match(m.group(1)) else m.group(1), label)


def _roman_of(label: str) -> int | None:
    """A header level that is only a Roman numeral ("2024 | IV")."""
    for part in (label or "").split("|"):
        m = _ROMAN_PART_RE.match(part)
        if m:
            return _ROMAN[m.group(1)]
    return None


def _code(*parts: str, n: int = 8) -> str:
    return hashlib.md5("|".join(parts).encode("utf-8")).hexdigest()[:n]


_COL_NO_RE = re.compile(r"^\s*(\d{1,2})\s*$")
# a cell without a value: "-", "X" (also with a footnote mark "X****)"), "...", an error such as "#Type!"
_PLACEHOLDER_RE = re.compile(r"^\s*(?:[-–—xX×]+[*)]*|\.{2,}|…|#\w+!?)?\s*$")
_TIMES_RE = re.compile(r"^\s*\d+(?:[.,]\d+)?\s*(?:անգամ|раза?)\s*$")  # a growth rate in words: "4.7 անգամ"
_STUB_LETTER_RE = re.compile(r"^\s*[Ա-ՖA-Z]\s*$")  # the number of a stub column ("Ա | 1 | 2 | 3")


def _levels(label: str | None) -> list[str]:
    """The header levels of a column label, without placeholders: a data row of "-" and "X"
    taken into the header ("3 | -") adds nothing."""
    return [part.strip() for part in (label or "").split("|") if not _PLACEHOLDER_RE.match(part)]


def _has_text(label: str | None) -> bool:
    return any(ch.isalpha() for level in _levels(label) for ch in level)


def _numbered(label: str | None) -> tuple[int, str] | None:
    """(column number, the label without it) of a label from a header with a row of column
    numbers: the number is its last level ("Փաստացի | 2022թ. | 2"), or its first one followed by
    figures of a data row taken into the header ("3 | 2050 | 2000", "5 | - | 4.7 անգամ"), which
    are no label."""
    levels = _levels(label)
    if levels and _COL_NO_RE.match(levels[-1]):
        return int(levels[-1]), " | ".join(levels[:-1])
    if levels and _COL_NO_RE.match(levels[0]) and not any(_has_text(v) and not _TIMES_RE.match(v)
                                                          for v in levels[1:]):
        return int(levels[0]), ""
    return None


def _follows(header: dict[int, str], numbers: list[int]) -> bool:
    """A page of column numbers continues the table of ``header``: all its numbers are in the
    header but one, or those that are not stand left of all the others (the code and count
    columns, numbered on the following pages only)."""
    known = [n for n in numbers if n in header]
    unknown = [n for n in numbers if n not in header]
    return bool(known) and (len(unknown) <= 1 or (len(known) >= 2 and max(unknown) < min(known)))


def column_numbers(labels: dict[int, str]) -> dict[int, tuple[int, str]] | None:
    """{col: (number, label without it)} when every labelled column carries its number from
    the row of column numbers (see :func:`_numbered`), the numbers rising by one from left to
    right; "2" alone on the following pages of a table. Columns without a label or with the
    letter of a stub column ("Ա") are left out."""
    nums = {}
    for col, label in labels.items():
        if not _levels(label) or _STUB_LETTER_RE.match(label):
            continue
        n = _numbered(label)
        if n is None:
            return None
        nums[col] = n
    vals = [nums[c][0] for c in sorted(nums)]
    if not vals or any(b != a + 1 for a, b in zip(vals, vals[1:], strict=False)):
        return None
    return nums


def _without_gaps(years: list[float]) -> bool:
    return len(years) > 1 and 1 <= max(years) - min(years) == len(set(years)) - 1


def _in_order(years: list[float]) -> bool:
    """Years as headings list them: up or down, once or over several groups of columns
    ("1999 | 2001 | 1999 | 2001")."""
    steps = [b - a for a, b in zip(years, years[1:], strict=False)]
    turn = next((i + 1 for i, d in enumerate(steps) if d * steps[0] <= 0), len(years))
    return turn > 1 and all(y == years[i % turn] for i, y in enumerate(years))


# a year with the number of a footnote ("20052") or run together with the next cell ("1999 2000", "6 2007")
_BROKEN_YEAR_RE = re.compile(r"((?:19|20)\d\d)(?:[1-9]|\s+\S.*)|\d\s+((?:19|20)\d\d)", re.S)
ROWS_APART = 10_000_000  # the rows of the second of two tables side by side are counted from here


def side_by_side(rows: list[dict]) -> int:
    """Give each of the tables that stand side by side in one grid rows of its own.

    The figures of a row have one label, unless row numbers right of the first figures begin the labels
    of another table ("1. | Mane | 914 | 1. | Narek | 1200", :mod:`armstat.extract.grid`). Columns that have
    different labels in one row belong to different tables. The rows of the second table and those after it
    move to ``ROWS_APART`` and further; ``source_row`` keeps the place of the cell. Returns the number of
    grids with such tables."""
    by_row: dict[int, dict[int, dict[int, str]]] = defaultdict(lambda: defaultdict(dict))  # {table: {row: {col: label}}}
    for o in rows:
        by_row[o["table_id"]][o["row"]][o["col"]] = o["row_label"] or ""
    place: dict[int, dict[int, int]] = {}  # {table: {col: which of the tables side by side}}
    for tid, labels in by_row.items():
        apart = [row for row in labels.values() if len(set(row.values())) > 1]
        if not apart:
            continue
        n, begin = 0, 0
        cols = sorted({c for row in labels.values() for c in row})
        place[tid] = {}
        for i, c in enumerate(cols):
            if any(c in row and any(row.get(b, row[c]) != row[c] for b in cols[begin:i]) for row in apart):
                n, begin = n + 1, i
            place[tid][c] = n
    for o in rows:
        if n := place.get(o["table_id"], {}).get(o["col"], 0):
            o["source_row"] = o["row"]
            o["row"] += n * ROWS_APART
    return len(place)


_UNIT_LABEL_RE = re.compile(r"չափի\s*միավոր|единицаизмер|measurementunit", re.I)


def year_cells(obs: list[dict]) -> set[tuple[int, int]]:
    """(row, col) of the values of a table that are years, not figures: a column of years ("Built in |
    2004"), the heading repeated between the rows ("| 2024 | 2025") or the names of the lines of a
    chart after the figures of a row. Other figures that look like a year are values: 2 027
    unemployed, 2005 injured."""
    def is_year(o: dict) -> bool:
        return 1990 <= (o["value"] or 0) <= 2035 and is_year_like(o["value"], o["value_text"])

    def year_of(o: dict) -> float | None:
        if is_year(o):
            return o["value"]
        m = _BROKEN_YEAR_RE.fullmatch((o["value_text"] or "").strip())
        y = float(m[1] or m[2]) if m else 0
        return y if 1990 <= y <= 2035 else None

    by_col: dict[int, list[dict]] = defaultdict(list)
    by_row: dict[int, list[dict]] = defaultdict(list)
    for o in obs:
        if o["value"] is not None:
            by_col[o["col"]].append(o)
            by_row[o["row"]].append(o)
    out: set[tuple[int, int]] = set()
    for cells in by_col.values():
        cells.sort(key=lambda o: o["row"])
        found = [o for o in cells if is_year(o)]
        years = [o["value"] for o in found]
        named = any(_has_text(o["col_label"]) for o in cells)
        # prices or people: other figures of the column are of the same size ("2023 | 2084 | 2000 | 1800")
        if sum(1500 <= o["value"] < 1900 or 2035 < o["value"] <= 2700 for o in cells) >= 2:
            continue
        # a short column is one of years when all its cells are, a long one may hold other blocks
        most = len(years) == len(cells) if len(cells) < 10 else 2 * len(years) >= len(cells)
        if (most and (len(cells) >= 3 or not named and (len(cells) == 1 or len(set(years)) > 1))
                or len(years) >= 4 and 2 * len(years) >= len(cells) and _without_gaps(years)
                or not named and len(years) >= 3 and 3 * len(years) >= len(cells)
                and (_without_gaps(years) or _in_order(years))):
            out.update((o["row"], o["col"]) for o in found)
    second: dict[int, list[tuple[int, int]]] = defaultdict(list)  # "begun in | finished in"
    for cells in by_row.values():
        cells.sort(key=lambda o: o["col"])
        for a, b in zip(cells, cells[1:], strict=False):
            if (a["row"], a["col"]) in out and b["col"] == a["col"] + 1 and is_year(b) and 0 <= b["value"] - a["value"] <= 10:
                second[b["col"]].append((b["row"], b["col"]))
    out.update(c for group in second.values() if len(group) >= 3 for c in group)
    for cells in by_row.values():
        found = [o for o in cells if year_of(o) is not None]
        years = [o["value"] for o in found if is_year(o)]
        if not years:
            continue
        listed = [year_of(o) for o in found]  # with the broken ones
        label = re.sub(r"[-\s]+", "", cells[0]["row_label"] or "")
        in_line = any(_without_gaps(y) or _in_order(y) for y in (years, listed))
        if cells[0]["row_label_inherited"] or not label or _UNIT_LABEL_RE.search(label):  # no label of its own
            heading = 2 * len(years) > len(cells) or 2 * len(found) > len(cells) and in_line
            if not heading and cells[0]["col"] == 0 and is_year(cells[0]) and len(cells) > 3:
                out.add((cells[0]["row"], 0))  # the year is the label
        else:  # all cells are years, or most of them
            whole, most = len(found) == len(cells) >= 2, 2 * len(found) >= len(cells)
            heading = (whole and (len(set(listed)) == 1 or _without_gaps(listed))
                       or most and len(found) >= 4 and in_line
                       or most and len(set(years)) == 3 and _without_gaps(years))
        if heading:
            out.update((o["row"], o["col"]) for o in found)
        # "0.3 | 0.4 | 0.5 | | 2024 | 2025": the lines of a chart are named apart from the figures
        *rest, a, b = cells if len(cells) >= 4 else (None, None)
        if rest and is_year(a) and is_year(b) and b["value"] - a["value"] == 1 and a["col"] - rest[-1]["col"] > 1:
            out.update({(a["row"], a["col"]), (b["row"], b["col"])})
    return out


# --------------------------------------------------------------------------- builder

@dataclass(frozen=True)
class Heading:
    """What the title of a table and the line of its unit say of all its columns."""

    title: str = field(compare=False)
    periods: tuple[PeriodRef, ...] = field(compare=False)
    dates: tuple[tuple, ...]  # the same periods, wherever they stand in the title
    unit_line: str
    unit: str | None  # of the line
    title_unit: str | None
    struct: bool
    share: bool
    percent: bool


class BulletinBuilder(SeriesBuilder):
    """Generic builder; subclasses set ``code`` (and may override the class settings below)."""

    skip_sections = {"00", "01", "02"}  # cover page, contents, foreword
    # scripts of the documents whose tables give the values, by preference: every issue uses the
    # first of them it has ("mixed" = bilingual Armenian-English tables, split by split_bilingual)
    scripts: tuple[str, ...] = ("hy",)
    # section code from the file name ("sv_09_26a_121.xlsx" -> "121"); otherwise one section "-"
    sections_from_files = True
    min_similarity = 0.40  # sequential matching of consecutive issues
    stitch_similarity = 0.35  # linking groups across format changes
    batch_size = 12  # issues loaded from staging at once
    max_lookback_years = 15  # periods older than this relative to the issue are parsing errors
    # tables of a PDF or Word issue fall under territory headings ("Կոտայք") named once per block
    territory_headings = False
    # read years with the number of a footnote and abbreviated quarters (see :mod:`armstat.series.headers`)
    repairs_headers = False

    dimensions = (
        Dimension("section", "Section of the bulletin", "Տեղեկագրի բաժին", "Раздел бюллетеня"),
        Dimension("table", "Table (the same table across issues)", "Աղյուսակ", "Таблица"),
        Dimension("item", "Row of the table", "Աղյուսակի տող", "Строка таблицы"),
        Dimension("variable", "Column variable (without periods)", "Սյունակի փոփոխական", "Показатель столбца"),
        Dimension("unit", "Unit of measure", "Չափման միավոր", "Единица измерения"),
        Dimension("reference", "Reference period of pct_ref and abs_ref values", "Համեմատության ժամանակաշրջան",
                  "Период сравнения"),
    )
    DIMS = ("section", "table", "item", "variable", "unit")
    indicators = (
        Indicator("value", "Value (level) as published", "Արժեք (մակարդակ)", "Значение (уровень)",
                  unit="see dimension unit", measure="level", dimensions=DIMS),
        Indicator("pct_yoy", "In % of the same period of the previous year", "Նախորդ տարվա համապատասխան "
                  "ժամանակաշրջանի նկատմամբ, %", "В % к соответствующему периоду предыдущего года",
                  unit="percent of reference period", measure="pct_of_same_period_previous_year", dimensions=DIMS),
        Indicator("pct_prev", "In % of the previous period", "Նախորդ ժամանակաշրջանի նկատմամբ, %",
                  "В % к предыдущему периоду", unit="percent of reference period",
                  measure="pct_of_previous_period", dimensions=DIMS),
        Indicator("pct_dec", "In % of December of the previous year", "Նախորդ տարվա դեկտեմբերի նկատմամբ, %",
                  "В % к декабрю предыдущего года", unit="percent of reference period",
                  measure="pct_of_december_previous_year", dimensions=DIMS),
        Indicator("pct_ref", "In % of another reference period (dimension 'reference')",
                  "Այլ ժամանակաշրջանի նկատմամբ, %", "В % к другому периоду",
                  unit="percent of reference period", measure="pct_of_reference_period",
                  dimensions=DIMS + ("reference",)),
        Indicator("share", "Share in total, %", "Տեսակարար կշիռը ընդամենի մեջ, %", "Удельный вес в итоге, %",
                  unit="percent", measure="share_of_total", dimensions=DIMS),
        Indicator("abs_yoy", "Absolute change from the same period of the previous year, in the unit of the level",
                  "Բացարձակ փոփոխությունը նախորդ տարվա համապատասխան ժամանակաշրջանի նկատմամբ",
                  "Абсолютное изменение к соответствующему периоду предыдущего года", unit="see dimension unit",
                  measure="absolute_change_from_same_period_previous_year", dimensions=DIMS),
        Indicator("abs_ref", "Absolute change from another reference period (dimension 'reference'), in the unit "
                  "of the level", "Բացարձակ փոփոխությունը այլ ժամանակաշրջանի նկատմամբ",
                  "Абсолютное изменение к другому периоду", unit="see dimension unit",
                  measure="absolute_change_from_reference_period", dimensions=DIMS + ("reference",)),
    )

    def __init__(self) -> None:
        super().__init__()
        self._ru_votes: dict[tuple[str, str], Counter] = defaultdict(Counter)
        for _rx, code, hy, ru, en in _UNIT_RES:
            self.add_dim_value("unit", code, name_hy=hy, name_ru=ru, name_en=en)
        self.add_dim_value("unit", "-", name_en="not specified", name_hy="նշված չէ", name_ru="не указана")
        self.add_dim_value("unit", "pct", name_en="percent", name_hy="տոկոս", name_ru="процент")

    # ------------------------------------------------------------------ clustering
    def _cluster(self, tables: list[dict]) -> dict[int, Group]:
        """Group "the same table" across issues (see :mod:`armstat.series.matching`)."""
        for t in tables:
            heading = t.get("heading") or t["title"] or t["caption"]
            t["sig"] = replace(make_signature(heading, t["row_labels"], t["header_text"], loose_key,
                                              t["sheet_name"] if t["source"] == "sheet" else None),
                               subject=subject_of(t["section"], heading))
        stats: Counter = Counter()
        assigned = match_tables(tables, threshold=self.min_similarity, stitch_threshold=self.stitch_similarity,
                                stats=stats)
        for k, v in stats.items():
            self.count(k, v)
        # stable codes: section + hash of the title and rows of the earliest member
        first: dict[int, str] = {}
        for t in sorted(tables, key=lambda x: (x["published_date"] or date.min, x["table_no"])):
            g = assigned[t["table_id"]]
            first.setdefault(g.uid, _clean(t["title"] or t["caption"] or t["header_text"] or "")
                             + "|" + "|".join(sorted(t["sig"].rows))[:200])
            # one issue that names the numbers is enough: the header of another may be lost
            g.points = g.points or any(names_points(x) for x in (t["header_text"] or "").split(" | "))
        seen: set[str] = set()
        for g in {g.uid: g for g in assigned.values()}.values():
            code = f"{g.section}.{_code(g.section, first[g.uid], n=6)}"
            while code in seen:
                code += "x"
            seen.add(code)
            g.code = code
        self.count("tables", len(assigned))
        self.count("table_clusters", len(seen))
        return assigned

    # ------------------------------------------------------------------ collect
    def _load_section_names(self, ctx: Context) -> None:
        """Section names from the publication content tables (item '1.2.1. Industry' <-> file '..._121').

        Many sections change their subject from issue to issue ("1.1.2" is quarterly GDP in one
        issue and value added by activity in another; the social block rotates topics). The name
        is the most frequent label without periods; the names in the three languages come from
        the same issue, and a section whose most frequent label covers less than half of its issues
        gets a note.
        """
        self.section_names: dict[str, dict] = {}
        if not self.sections_from_files:  # one section: the whole publication
            row = ctx.registry.execute("SELECT name_hy, name_ru, name_en FROM series WHERE series_code = ?",
                                       [self.code]).fetchone()
            if row:
                self.section_names["-"] = {"name_hy": row[0], "name_ru": row[1], "name_en": row[2]}
            return
        strip = re.compile(r"^\s*\d+(\.\d+)*\.?\s*")
        rows = ctx.registry.execute("""
                SELECT replace(i.section_code, '.', ''), p.published_date, i.label_hy, i.label_ru, i.label_en
                FROM publication_items i JOIN publications p USING (pub_id)
                WHERE p.series_code = ? AND i.section_code IS NOT NULL
                ORDER BY p.published_date DESC""", [self.code]).fetchall()
        by_code: dict[str, list[tuple]] = defaultdict(list)
        for code, _d, hy, ru, en in rows:
            labels = [" ".join(strip_periods(strip.sub("", x or "")).split()).strip(" .,-–") or None
                      for x in (hy, ru, en)]
            key = loose_key(labels[0] or labels[1] or labels[2] or "", stopwords=True)
            if key:
                by_code[code].append((key, *labels))
        for code, items in by_code.items():
            counts = Counter(k for k, *_ in items)
            key, n = counts.most_common(1)[0]
            same = [x for x in items if x[0] == key]  # newest first
            names = {}
            for i, lang in enumerate(("hy", "ru", "en"), start=1):
                names[f"name_{lang}"] = next((x[i] for x in same if x[i]), None)
            if n < 0.5 * len(items):
                names["note"] = (f"content varies between issues: {len(counts)} different subjects in "
                                 f"{len(items)} issues; the name is the most frequent one")
            self.section_names[code] = names

    def collect(self, ctx: Context) -> Iterator[Obs]:
        obs = self.single_numbers(self._collect(ctx))  # their size would mislead the units
        self._merge_unknown_units(obs)
        yield from obs

    def _merge_unknown_units(self, obs: list[Obs]) -> None:
        """Join the parts of a series whose unit is stated in some issues only.

        The unit is a dimension of the series, so a table whose title names the unit in the
        Excel issues but not in the Word ones gives two series: unit "-" and, say, "mln_usd".
        The "-" part takes the known unit when the values of the periods published in both agree
        (within 1%) or, without common periods, when their magnitudes are close (medians within a
        factor of 5) - a part in other units (thousands instead of millions) stays apart.
        """
        groups: dict[tuple, dict[str, list[Obs]]] = defaultdict(lambda: defaultdict(list))
        for o in obs:
            if o.indicator == "value":
                key = tuple(sorted((k, v) for k, v in o.dims.items() if k != "unit"))
                groups[key][o.dims["unit"]].append(o)
        for by_unit in groups.values():
            if len(by_unit) != 2 or "-" not in by_unit:
                continue
            unit = next(u for u in by_unit if u != "-")
            dash, known = by_unit["-"], by_unit[unit]
            known_values: dict[tuple, list[float]] = defaultdict(list)
            for o in known:
                known_values[(o.period_start, o.period_end)].append(o.value)
            common = [(o.value, known_values[(o.period_start, o.period_end)]) for o in dash
                      if (o.period_start, o.period_end) in known_values]
            if common:
                agree = sum(1 for v, ks in common if any(abs(v - k) <= 0.01 * max(abs(k), 1e-9) for k in ks))
                merge = agree >= 0.8 * len(common)
                reason = "overlap"
            else:
                md, mk = median(abs(o.value) for o in dash), median(abs(o.value) for o in known)
                merge = md > 0 and mk > 0 and 0.2 <= md / mk <= 5
                reason = "scale"
            if merge:
                for o in dash:
                    o.dims["unit"] = unit
                self.count(f"unit_merged_{reason}")
            else:
                self.count("unit_not_merged")

    def _collect(self, ctx: Context) -> Iterator[Obs]:
        self._load_section_names(ctx)
        scripts = ", ".join(f"'{s}'" for s in self.scripts)
        hy = self._correct_tables(ctx, ctx.tables(f"t.is_primary AND d.text_script IN ({scripts})"))
        ru = [t for t in ctx.tables("t.is_primary AND d.text_script = 'ru'")]
        item_sections = dict(ctx.registry.execute("""
            SELECT f.sha256, any_value(replace(i.section_code, '.', ''))
            FROM files f JOIN resources r ON r.url = f.url
            JOIN publication_items i ON i.pub_id = r.pub_id AND i.item_no = r.item_no
            JOIN publications p ON p.pub_id = r.pub_id
            WHERE p.series_code = ? AND i.section_code IS NOT NULL AND f.member_path = ''
            GROUP BY f.sha256""", [self.code]).fetchall())
        for t in hy + ru:
            t["section"] = ((file_section(t["file_name"]) or item_sections.get(t["sha256"]) or "-")
                            if self.sections_from_files else "-")
        hy = [t for t in hy if t["section"] not in self.skip_sections and (t["n_numbers"] or 0) > 0]
        hy = self._prepare_tables(ctx, self._one_script_per_issue(hy))
        corrected = text_corrections(self.code).keys() | column_corrections(self.code).keys()
        for file, table_no in corrected - {(t["sha256"], t["table_no"]) for t in hy}:
            log.warning("%s: correction of table %d of %s does not apply", self.code, table_no, file[:8])
            self.count("corrections_not_applied")
        self._repair_labels(hy)
        self._complete_headings(ctx, hy)
        if self.territory_headings:
            self._carry_territories(hy)
        log.info("%s: %d Armenian tables, %d Russian tables", self.code, len(hy), len(ru))
        clusters = self._cluster(hy)
        # Russian tables of the same issue and section; the matching one is found by its values
        ru_by_section: dict[tuple, list[dict]] = defaultdict(list)
        for t in ru:
            ru_by_section[(t["pub_id"], t["section"])].append(t)
        # newest issues first: names are taken from the most recent issue
        pubs = sorted({t["pub_id"] for t in hy}, key=lambda p: max(
            (t["published_date"] for t in hy if t["pub_id"] == p), default=date.min), reverse=True)
        by_pub: dict[int, list[dict]] = defaultdict(list)
        for t in hy:
            by_pub[t["pub_id"]].append(t)
        align_stats: Counter = Counter()
        for i in range(0, len(pubs), self.batch_size):
            batch = [t for p in pubs[i:i + self.batch_size] for t in by_pub[p]]
            rows = self._observations(ctx, batch)
            if n := side_by_side(rows):
                self.count("tables_side_by_side", n)
            mixed = {t["table_id"] for t in batch if t["text_script"] == "mixed"}
            for r in rows:
                for f in ("row_label", "row_group", "col_label"):
                    r[f] = repair_armscii(r[f])
            self._column_headers(batch, rows)
            for r in rows:
                if r["table_id"] in mixed:
                    self._split_cell_labels(r)
            ru_batch = [rt for key in {(t["pub_id"], t["section"]) for t in batch} for rt in ru_by_section.get(key, [])]
            ru_cells: dict[int, TableCells] = {}
            if ru_batch:
                ru_obs: dict[int, list[dict]] = defaultdict(list)
                ru_rows = self._in_their_columns(ctx, ru_batch, ctx.staging_observations(ru_batch), count=False)
                side_by_side(ru_rows)
                self._column_headers(ru_batch, ru_rows, count=False)
                for r in ru_rows:
                    ru_obs[r["table_id"]].append(r)
                ru_cells = {tid: TableCells.from_obs(o) for tid, o in ru_obs.items()}
            ru_meta_by_id = {rt["table_id"]: rt for rt in ru_batch}
            ru_groups: dict[tuple, Candidates] = {}
            obs_by_table: dict[int, list[dict]] = defaultdict(list)
            for r in rows:
                obs_by_table[r["table_id"]].append(r)
            for t in batch:
                obs = obs_by_table.get(t["table_id"], [])
                key = (t["pub_id"], t["section"])
                if key not in ru_groups:
                    ru_groups[key] = Candidates([(rt["table_id"], rt["table_no"], ru_cells[rt["table_id"]])
                                                 for rt in ru_by_section.get(key, []) if rt["table_id"] in ru_cells])
                cands = ru_groups[key]
                al = align_table(TableCells.from_obs(obs), cands, t["table_no"], stats=align_stats) if obs else None
                ru_meta = ru_meta_by_id.get(al.ru_table_id) if al else None
                ru_labels = {"rows": al.rows, "cols": al.cols} if al else None
                yield from self._table(t, clusters[t["table_id"]], obs, ru_labels, ru_meta)
        for k, v in align_stats.items():
            self.count(k, v)
        self._finalize_names()

    def _repair_labels(self, tables: list[dict]) -> None:
        for t in tables:
            for f in ("title", "caption", "unit", "header_text", "row_labels"):
                t[f] = repair_armscii(t[f])
            if t["text_script"] == "mixed":
                self._split_table_labels(t)

    def _complete_headings(self, ctx: Context, tables: list[dict]) -> None:
        """``heading`` = the title with its beginning, for Word tables whose title is cut, in the sections
        where tables are told apart by their subject. The title itself stays as extracted: it gives the
        periods, the unit and the code of the table."""
        by_file: dict[str, list[dict]] = defaultdict(list)
        for t in tables:
            if t["source"] == "docx" and t["section"] in SUBJECTS:
                by_file[t["sha256"]].append(t)
        cut = {sha: ts for sha, ts in by_file.items() if any(is_cut(t["title"] or t["caption"]) for t in ts)}
        text: dict[str, list[str]] = defaultdict(list)
        for (sha, _no), page in sorted(ctx.staging_pages([ts[0] for ts in cut.values()]).items()) if cut else ():
            text[sha].append(repair_armscii(page) or "")
        for sha, ts in cut.items():
            ts.sort(key=lambda t: t["table_no"])
            for i, before in cut_beginnings("\n".join(text[sha]), [t["caption"] for t in ts]).items():
                if (ts[i]["title"] or ts[i]["caption"]) == ts[i]["caption"]:
                    ts[i]["heading"] = f"{before} {ts[i]['caption']}"
                    self.count("headings_completed")

    def _prepare_tables(self, ctx: Context, tables: list[dict]) -> list[dict]:
        """The tables to match across issues; a subclass may split them or give them a heading."""
        return tables

    def _observations(self, ctx: Context, tables: list[dict]) -> list[dict]:
        rows = ctx.staging_observations(tables)
        rows = self._in_their_columns(ctx, tables, rows, self._noted_years(tables, rows) if self.repairs_headers else {})
        if self.repairs_headers:
            for o in rows:
                o["col_label"] = quarters_in_full(o["col_label"])
        return rows

    @staticmethod
    def _noted_years(tables: list[dict], rows: list[dict]) -> dict[int, tuple[int, dict[int, int]]]:
        """{table: (row, {column: year})} of the headers with the number of a footnote at a year."""
        obs_of: dict[int, list[dict]] = defaultdict(list)
        for r in rows:
            obs_of[r["table_id"]].append(r)
        years: dict[int, tuple[int, dict[int, int]]] = {}
        for t in tables:
            if (obs := obs_of.get(t["table_id"])) and t.get("period_end"):
                for row in sorted({o["row"] for o in obs})[:2]:
                    if found := noted_years([o for o in obs if o["row"] == row], t["period_end"].year + 1):
                        years[t["table_id"]] = row, found
                        break
        return years

    def _in_their_columns(self, ctx: Context, tables: list[dict], rows: list[dict],
                          years: dict[int, tuple[int, dict[int, int]]] | None = None, count: bool = True) -> list[dict]:
        """The observations with the right column and its label where the cells of a Word table or a
        sheet do not lie under the headers of their columns; ``source_col`` keeps the place of the
        cell. ``years``: the headers to read again first (:meth:`_noted_years`)."""
        years = years or {}
        obs_of: dict[int, list[dict]] = defaultdict(list)
        for r in rows:
            obs_of[r["table_id"]].append(r)
        cells: dict[int, list[dict]] = defaultdict(list)
        texts, columns = text_corrections(self.code), column_corrections(self.code)
        whole = [t for t in tables if t["table_id"] in years or t["source"] == "docx" or (t["sha256"], t["table_no"]) in columns]
        read = {t["table_id"] for t in whole}
        for c in ctx.staging_cells(whole, [t for t in tables if t["source"] == "sheet" and t["table_id"] not in read]):
            cells[c["table_id"]].append(c)
        stats: Counter = Counter()
        for t in tables:
            if pairs := texts.get((t["sha256"], t["table_no"])):
                self._correct_texts(t, obs_of.get(t["table_id"], []), cells.get(t["table_id"], []), pairs)
                stats["corrections_applied"] += 1
        for t in tables:
            tid = t["table_id"]
            if tid not in cells or tid not in obs_of:
                continue
            grid = to_grid(t["source"], cells[tid], t["caption"])
            if tid in years:
                header = with_years(grid, *years[tid])
                obs_of[tid] = [{"table_id": tid, **o} for o in header.observations]
                stats["tables_with_noted_years"] += 1
            else:
                header = normalise(grid)
            if t["source"] == "pdf":
                continue
            if right := columns.get((t["sha256"], t["table_no"])):
                obs_of[tid] = [o for o in obs_of[tid] if o["col"] not in right["repeated"]]
                under = dict(right["under"])
                labels = labels_under(grid, header.header_rows, {(o["row"], o["col"]): under[o["col"]] for o in obs_of[tid] if o["col"] in under})
                stats["corrections_applied"] += 1
            else:
                figures: dict[int, list[int]] = defaultdict(list)
                for o in obs_of[tid]:
                    figures[o["row"]].append(o["col"])
                labels = labels_in_order(grid, header.header_rows, figures)
            stats["tables_with_shifted_cells"] += bool(labels)
            for o in obs_of[tid]:
                if (cell := (o["row"], o["col"])) in labels:
                    col, label = labels[cell]
                    stats["labels_by_order"] += label != o["col_label"]
                    o.update(col=col, col_label=label, source_col=o["col"])
            if t["source"] == "sheet":
                changed = relabel(grid, header, obs_of[tid], lambda part, t=t: self._heading(t, part),
                                  last_year=t["period_end"].year + 1 if t.get("period_end") else None)
                stats["labels_of_lower_tables"] += changed
                stats["sheets_with_lower_tables"] += bool(changed)
        if count:
            for what, n in stats.items():
                self.count(what, n)
        return [o for t in tables for o in obs_of.get(t["table_id"], [])]

    @staticmethod
    def _correct_texts(t: dict, rows: list[dict], cells: list[dict], pairs: list[list[str]]) -> None:
        """Periods left from an old issue over the columns of a table, named in series/corrections.toml.
        "2009" over the columns is not the "2009" of "to the same month of 2009"."""
        for printed, right in pairs:
            for x, key in ((t, "title"), (t, "header_text"), *((r, "col_label") for r in rows), *((c, "text") for c in cells)):
                if x.get(key):
                    x[key] = re.sub(re.escape(printed) + r"(?!\s+\w)", right, x[key])

    def _correct_tables(self, ctx: Context, tables: list[dict]) -> list[dict]:
        """Tables without those Armstat published by mistake: each gives its place to the right
        table of the same issue, named in series/corrections.toml."""
        for c in table_corrections(self.code):
            wrong = next((t for t in tables if t["sha256"] == c["file"] and t["table_no"] == c["table"]), None)
            right = ctx.tables(f"t.sha256 = '{c['use_file']}' AND t.table_no = {int(c['use_table'])}")
            if wrong is None or not right:  # the file was published anew: the entry is out of date
                log.warning("%s: correction for issue %s does not apply", self.code, c["pub_id"])
                self.count("corrections_not_applied")
                continue
            right[0]["title"] = f"{right[0]['title'] or ''} {c.get('add_to_title', '')}".strip()
            tables = [right[0] if t is wrong else t for t in tables]
            self.count("corrections_applied")
        return tables

    # ------------------------------------------------------------------ scripts
    def _one_script_per_issue(self, tables: list[dict]) -> list[dict]:
        """Tables of the preferred script of every issue: an issue published both in Armenian and
        in English gives its values once."""
        rank = {s: i for i, s in enumerate(self.scripts)}
        best: dict[int, int] = {}
        for t in tables:
            best[t["pub_id"]] = min(best.get(t["pub_id"], len(rank)), rank[t["text_script"]])
        keep = [t for t in tables if rank[t["text_script"]] == best[t["pub_id"]]]
        if len(keep) < len(tables):
            self.count("tables_other_script_skipped", len(tables) - len(keep))
        self.count("tables_mixed_script", sum(1 for t in keep if t["text_script"] == "mixed"))
        return keep

    _HEADING_TYPES = ("country", "capital", "marz")

    @classmethod
    def heading_territory(cls, idx, text: str | None) -> str | None:
        """Code of the country, Yerevan or a marz named by a table heading: the whole heading
        ("Կոտայք", "ՀՀ ՎԱՅՈՑ ՁՈՐԻ ՄԱՐԶ") or its last one to three words, where a page heading
        follows a footnote ("… նախորդ տարվա … ծավալին Հայաստանի Հանրապետություն")."""
        # some PDF fonts give the ligature "և" as a dash: "Եր—ան"
        words = re.sub(r"(?<=[Ա-և])[—–](?=[Ա-և])", "և", text or "").split()
        if words[:1] == ["ՀՀ"]:
            words = words[1:]
        if not words:
            return None
        for cand in (" ".join(words), " ".join(words[-3:]), " ".join(words[-2:]), words[-1]):
            code = idx.resolve(cand)
            if code and idx.get(code).type in cls._HEADING_TYPES:
                return code
        return None

    def _carry_territories(self, tables: list[dict]) -> None:
        """Bulletins by marz printed as PDF name the marz once, above the first table of its block;
        the tables of the following pages have only the row of column numbers ("Ա 1 3 4 2") as
        their title. Every table of a PDF or Word file takes the territory of the last heading
        before it as its title (what stands there is the row of column numbers, a cell of the
        table or a footnote), so that "the same table" is matched within one territory."""
        from ..territories import TerritoryIndex

        idx = TerritoryIndex()
        by_file: dict[str, list[dict]] = defaultdict(list)
        for t in tables:
            if t["source"] != "sheet":  # workbooks have a sheet per territory
                by_file[t["sha256"]].append(t)
        for file_tables in by_file.values():
            current = None
            for t in sorted(file_tables, key=lambda x: x["table_no"]):
                # the heading is the title ("Կոտայք") or the caption above a title of periods
                # ("2009թ. / 2008թ." under "ՀՀ ԱՐԱԳԱԾՈՏՆԻ ՄԱՐԶ")
                current = (self.heading_territory(idx, t["title"]) or self.heading_territory(idx, t.get("caption"))
                           or current)
                if current is not None:
                    t["title"] = idx.get(current).name_hy
                    self.count("tables_under_territory_heading")

    def _column_headers(self, tables: list[dict], rows: list[dict], count: bool = True) -> None:
        """Column labels of tables continued over several pages, without the column numbers.

        A PDF table that runs over several pages repeats only the row of column numbers on the
        following pages ("Ա | 1 | 2 | 3 | 4"). Such a table takes the labels of the last table
        before it in the same file whose labels end with the column numbers, column by column
        by their number; numbers the header lacks (the code and count columns, numbered on the
        following pages only) keep their labels. When that table's own labels have no numbers
        but stand over the same columns, they are taken by position. A table with a header of
        its own ends the carrying; a data row taken into the header ("3 | 2050 | 2000",
        "4 | - | X") is none. The numbers then leave all
        labels: the same column has another number in other issues ("Փաստացի" is column 3 in
        2010 and column 2 in 2022).
        """
        def tally(what: str) -> None:
            if count:
                self.count(what)

        obs_of: dict[int, list[dict]] = defaultdict(list)
        for r in rows:
            obs_of[r["table_id"]].append(r)
        by_file: dict[str, list[dict]] = defaultdict(list)
        for t in tables:
            if t["source"] != "sheet":
                by_file[t["sha256"]].append(t)
        for file_tables in by_file.values():
            header: dict[int, str] | None = None  # {column number: label without the number}
            unnumbered: dict[int, str] | None = None  # {col: label} of a header without numbers
            for t in sorted(file_tables, key=lambda x: x["table_no"]):
                obs = obs_of.get(t["table_id"], [])
                labels: dict[int, str] = {}
                for o in obs:
                    if not labels.get(o["col"]):
                        labels[o["col"]] = o["col_label"] or ""
                nums = column_numbers(labels)
                bare = nums is not None and not any(rest for _, rest in nums.values())
                if nums is None or (not bare and len(nums) < 2):
                    own = {c: label for c, label in labels.items() if _has_text(label) and not _STUB_LETTER_RE.match(label)}
                    if own:  # a header of its own (figures and dashes only are none)
                        header, unnumbered = None, own if len(own) >= 2 else None
                    continue
                if not bare:
                    header = {n: rest for n, rest in nums.values()}
                    unnumbered = None
                    labels_now = {c: rest for c, (_, rest) in nums.items()}
                elif header is not None and _follows(header, [n for n, _ in nums.values()]):
                    labels_now = {c: header[n] for c, (n, _) in nums.items() if n in header}
                    tally("tables_continued_header_carried")
                elif header is None and unnumbered is not None and set(unnumbered) == set(nums):
                    labels_now = unnumbered
                    tally("tables_continued_header_by_position")
                else:
                    tally("tables_continued_without_header")
                    continue
                for o in obs:
                    if o["col"] in labels_now:
                        o["col_label"] = labels_now[o["col"]]

    @staticmethod
    def _split_table_labels(t: dict) -> None:
        """Bilingual table: Armenian texts for matching and parsing, the English title for names."""
        t["title_en"] = split_bilingual(t["title"] or t["caption"])[1]
        for f in ("title", "caption", "unit", "header_text", "row_labels"):
            t[f] = split_bilingual(t[f])[0]

    @staticmethod
    def _split_cell_labels(r: dict) -> None:
        r["row_label"], en = split_bilingual(r["row_label"])
        alt = r.get("row_label_alt")
        # an English stub on the right of the table ("Արարատ ... Ararat")
        if alt and _LATIN_LETTER_RE.search(alt) and not _HY_LETTER_RE.search(alt):
            en = alt
        r["row_label_en"] = en
        r["row_group"], r["row_group_en"] = split_bilingual(r["row_group"])
        r["col_label"], r["col_label_en"] = split_bilingual(r["col_label"])

    @staticmethod
    def _fallback_table_names(t: dict) -> tuple[str, str | None]:
        if sheet_key(t.get("sheet_name")):  # a meaningful sheet name ("Աղյուսակ 3", not "Sheet1")
            return split_bilingual(t["sheet_name"]) if t.get("text_script") == "mixed" else (t["sheet_name"], None)

        def no_period(x: str | None) -> str | None:
            x = re.sub(r"\((?:in )?(?:armenian|english|russian)[^)]*\)", " ", x or "", flags=re.I)
            return " ".join(strip_periods(x).split()).strip(" ,.-–") or None

        return no_period(t.get("pub_title_hy")) or "", no_period(t.get("pub_title_en"))

    # ------------------------------------------------------------------ names
    def _vote(self, dim: str, code: str, name_ru: str | None) -> None:
        """Russian names are voted: the same Armenian label is seen in many tables and issues."""
        if name_ru:
            self._ru_votes[(dim, code)][name_ru] += 1

    def _finalize_names(self) -> None:
        for (dim, code), votes in self._ru_votes.items():
            dv = self.dim_values.get(dim, {}).get(code)
            if dv is not None:
                dv.name_ru = votes.most_common(1)[0][0]
        # repeated row labels ("item#2") have the names of their base item
        for code, dv in self.dim_values.get("item", {}).items():
            if "#" in code:
                base = self.dim_values["item"].get(code.split("#")[0])
                if base is not None:
                    dv.name_hy = dv.name_hy or base.name_hy
                    dv.name_ru = dv.name_ru or base.name_ru

    # ------------------------------------------------------------------ one table
    def _column_periods(self, col_labels: dict[int, str], table_year: int, issue_end: date | None = None,
                        stacked: bool = False) -> dict[int, tuple]:
        """{column: (label, periods)} of the columns of one header, from left to right. ``issue_end``: of
        a lower table of a sheet. There "31.03.2021" stands for the months up to that day, as
        "31.12.2020" does for the year, and a month after the issue without a year is that of the year before.
        ``stacked``: a sheet with lower tables, where a line names the quarter of the years above it."""
        col_info: dict[int, tuple] = {}
        last_year = None
        # standalone Roman numerals under a year: quarters (I-IV only) or months (up to XII)
        romans = {c: _roman_of(lbl) for c, lbl in col_labels.items()}
        roman_max = max((r for r in romans.values() if r), default=0)
        # adjacent columns under one heading that names a year for each of them ("Փաստացի
        # հունվար-ապրիլ 2006թ. 2005թ." over two columns whose own years were not split off):
        # the years go to the columns in their order
        own_year: dict[int, tuple[int, int]] = {}
        shared: dict[str, list[int]] = defaultdict(list)
        for col in col_labels:
            shared[col_labels[col]].append(col)
        for label, cols in shared.items():
            years = [p.span for p in find_periods(label) if p.form == "year" and p.year]
            if 2 <= len(cols) == len(years) and (cols[-1] - cols[0]) % NEXT == len(cols) - 1:
                own_year.update(zip(cols, years, strict=True))
        listed_year = self._years_listed_in_top_cell(col_labels)
        for col in col_labels:
            label = col_labels[col]
            ps = find_periods(label)
            if stacked:
                ps = [p for p in ps if p not in self._base_years(label)]
            if issue_end:
                ps = self._up_to_days(label, ps)
            if stacked:
                ps = self._quarter_of_years(label, ps)
            if col in own_year:
                ps = [p for p in ps if p.form != "year" or p.span == own_year[col]]
            elif col in listed_year:
                y = listed_year[col]
                ps = [p.with_year(y) for p in ps if p.form != "year"] or [PeriodRef(y, 1, 12, (0, 0), "year")]
            rn = romans[col]
            if rn and ps and all(p.form == "year" for p in ps):
                # "2019 / 2018 | III": the third quarter of both; else that of the year right above it
                both = stacked and len(ps) == 2 and label[ps[0].span[1]:ps[1].span[0]].strip(" .թг") == "/"
                m1, m2, form = (3 * rn - 2, 3 * rn, "quarter") if roman_max <= 4 else (rn, rn, "month")
                ps = [PeriodRef(p.year, m1, m2, p.span, form) for p in (ps if both else ps[-1:])]
            filled = []
            for i, p in enumerate(ps):
                if p.year:
                    last_year = p.year
                    filled.append(p)
                    continue
                # months over the years of their columns ("հունվար-հունիս | 2021թ.") take the
                # year below them, not the one of the column on the left; a year compared with
                # ("… 2021թ. նկատմամբ") is not theirs
                below = next((q.year for q in ps[i + 1:] if q.year and not self._is_reference(label, q)), None)
                p = p.with_year(below or last_year or table_year)
                if issue_end:
                    p = self._first_day(label, p)
                    if not below and self._after(p, issue_end):
                        p = p.with_year(p.year - 1)
                filled.append(p)
            col_info[col] = (label, self._compared_years(label, ps, filled, table_year, stacked))
        return col_info

    @staticmethod
    def _first_day(label: str, p: PeriodRef) -> PeriodRef:
        """"As of 1 April" is a day."""
        return PeriodRef(p.year, p.m1, p.m1, p.span, "date") if p.form == "month" and _AS_OF_FIRST_RE.match(label[p.span[1]:]) else p

    @staticmethod
    def _after(p: PeriodRef, issue_end: date) -> bool:
        """The issue for April has the stock of 1 May, but not the figures of May."""
        return p.dates()[0] > issue_end + timedelta(days=1) if p.form == "date" else p.dates()[1] > issue_end

    @classmethod
    def _compared_years(cls, label: str, ps: list[PeriodRef], filled: list[PeriodRef], table_year: int,
                        stacked: bool) -> list[PeriodRef]:
        """The years of the periods a column compares, where the header does not say them right above the figures.
        ``stacked``: of a sheet with lower tables. The months of a table alone on its page before the month they
        are compared with ("June | to December 2008" read as June 2007) stay as they were."""
        n = next((i for i in range(len(ps) - 1, 0, -1) if ps[i - 1].form == "year" and ps[i].year
                  and label[ps[i - 1].span[1]:ps[i].span[0]].strip(" .|թг") == "/"), 0)
        if n and _CHANGE_SIGN_RE.search(label):
            a, b, before, after = filled[n - 1], filled[n], filled[:n - 1], filled[n + 1:]
            if b.form == "year" and not after and all(p.form == "year" for p in before):
                if a.year < b.year:  # "%, 2017 / 2018"
                    a, b = b, a
                # "2022 | %, 2023 / 2022" beside "2023 | %, 2023 / 2022": a line over the columns of both years,
                # so 2022 to 2021; in "Vacancies, 2022-2023 | %, 2023 / 2022" the years of the title
                own = before[0] if len(before) == 1 and before[0].year == b.year else None
                return [own, b.with_year(2 * b.year - a.year)] if own else [a, b]
            if b.form != "year" and not before and len(after) == 1 and not ps[-1].year:
                # "%, 2022 / 2021 | I quarter` | to IV quarter": the years are read alone
                filled, ps = [b.with_year(a.year), after[0].with_year(a.year)], ps[n:]
        out = list(filled)
        for i, p in enumerate(ps):
            if p.year:
                continue
            if cls._is_reference(label, p):  # "I quarter` | to IV quarter", "| to I quarter": of the year before
                if stacked and i and p.form == out[i - 1].form == "quarter" and out[i].year == out[i - 1].year and p.m2 >= out[i - 1].m2:
                    out[i] = p.with_year(out[i].year - 1)
                continue
            for q in ps:  # "June | to May 2008", "to the same month of 2010 | August": after the period compared with
                same = q.form == "year" and _SAME_PERIOD_RE.match(label[q.span[1]:])
                after = label[q.span[1]:q.span[1] + 25]
                if q.year and (same or (q.form != "year" and (stacked or _CUT_TO_RE.match(after)) and cls._is_reference(label, q))):
                    m2 = p.m2 if same else q.m2
                    if (out[i].year, p.m2) <= (q.year, m2) and (year := q.year + (p.m2 <= m2)) <= table_year:
                        out[i] = p.with_year(year)
        return out

    @staticmethod
    def _base_years(label: str) -> list[PeriodRef]:
        return [p for p in find_periods(label) if p.form == "year" and _BASE_RE.match(label[p.span[1]:])]

    @classmethod
    def _quarter_of_years(cls, label: str, ps: list[PeriodRef]) -> list[PeriodRef]:
        """"2026, drams | II quarter", "%, 2026 / 2025 | II quarter": the quarter of the years, not the years."""
        if len(ps) < 2 or cls._is_reference(label, ps[-1]) or any(p.form != "year" for p in ps[:-1]):
            return ps
        *years, part = ps
        if part.year:  # "2025 | II quarter" is read as one period already
            ratio = len(years) == 1 and part.form != "year" and "%" in label and label[years[0].span[1]:part.span[0]].strip(" .թг") == "/"
            return [PeriodRef(years[0].year, part.m1, part.m2, years[0].span, part.form), part] if ratio else ps
        if len(years) > 1 and "/" not in label[years[0].span[1]:years[1].span[0]]:
            return ps
        return [PeriodRef(p.year, part.m1, part.m2, p.span, part.form) for p in years]

    @staticmethod
    def _up_to_days(label: str, ps: list[PeriodRef]) -> list[PeriodRef]:
        """"31.03.2021": January-March 2021; "01.10.2017-31.10.2017": October. Read by the year alone otherwise."""
        out: list[PeriodRef] = []
        first = None  # the month of a first day
        for p in ps:
            day = _DAY_RE.search(label[:p.span[0]]) if p.form == "year" else None
            if day and int(day[1]) >= 25:
                m1, m2 = 1, int(day[2])
                if first and out[-1].year == p.year and first <= m2:
                    m1 = first
                    out.pop()
                p = PeriodRef(p.year, m1, m2, p.span, "month" if m1 == m2 else "quarter" if m2 - m1 == 2 and m2 % 3 == 0
                              else "year" if m2 - m1 == 11 else "range")
            first = int(day[2]) if day and day[1] == "01" else None
            out.append(p)
        return out

    @staticmethod
    def _issue_end(t: dict) -> date | None:
        """A snapshot issue ("as of 1 January 2026") may name its date as a month ("2026թ. հունվար")."""
        end = t["period_end"]
        return end.replace(day=calendar.monthrange(end.year, end.month)[1]) if end and t.get("period_type") == "date" else end

    def _heading(self, t: dict, part: LowerTable | None = None) -> Heading:
        """What the title and the unit line ("մլն դրամ", "ընդամենի նկատմամբ, %") say of the columns. ``part``:
        a lower table of a sheet; what its own title and unit line do not say holds for the whole sheet."""
        issue_end = self._issue_end(t)
        title, unit_line = t["title"] or t["caption"] or "", " ".join((t["unit"] or "").split())
        periods = self._title_periods(title, issue_end) if issue_end else []
        if part is not None:
            own = repair_armscii(part.title)
            if own and t.get("text_script") == "mixed":
                own = split_bilingual(own)[0]
            if own:
                title = own
                # not of a line in brackets: "basket, IV quarter 2015 (by the method …, households of 2009)"
                dated = _QUARTER_FIRST_RE.sub(r"\2 \1", title)
                named = [ps for x in (re.sub(r"\([^()]*(?:\)|$)", " ", dated), dated)
                         if issue_end and (ps := self._title_periods(x, issue_end))]
                named = named[0] if named else []
                if len(named) == 1 and named[0].form == "year" and named[0].dates()[1] > issue_end:
                    # "2019" in the issue for October: its period, or a month that was not read
                    periods = [p for p in periods if p.year == named[0].year]
                else:
                    periods = named or periods
            if part.unit:
                unit_line = part.unit
            elif own and title_unit(own):
                unit_line = ""
        return Heading(title, tuple(periods), tuple((p.year, p.m1, p.m2, p.form) for p in periods), unit_line,
                       find_unit(unit_line)[0] if unit_line else None, title_unit(title), bool(_STRUCT_RE.search(title)),
                       bool(_SHARE_RE.search(title)), bool(_PCT_UNIT_RE.search(unit_line)) or bool(_PCT_TITLE_RE.search(title)))

    def _table(self, t: dict, cluster: Group, obs: list[dict], ru: dict | None, rt: dict | None) -> Iterator[Obs]:
        if not obs:
            return
        title = t["title"] or t["caption"] or ""
        pub_end: date | None = t["period_end"]
        if pub_end is None:
            self.count("skipped_no_publication_period", len(obs))
            return
        issue_end = self._issue_end(t)
        # the tables of a sheet under its first one have columns, and maybe a title and a unit, of their own
        below = {o["col"] // NEXT: o["below"] for o in obs if o["col"] >= NEXT}
        headings = {0: self._heading(t), **{n: self._heading(t, part) for n, part in below.items()}}
        table_years = {n: h.periods[-1].year if h.periods else pub_end.year for n, h in headings.items()}
        # "…, 2021թ." over a lower table of the issue for March 2022: figures of 2021
        past_years = {n: PeriodRef(y, 1, 12, (0, 0), "year") for n, y in table_years.items()
                      if n and y < pub_end.year and headings[n].periods[-1].form == "year" and t.get("period_type") != "date"}
        table_year = table_years[0]
        # names
        self.add_dim_value("section", t["section"], **self.section_names.get(t["section"], {}))
        name_hy, name_en = t.get("heading") or title, t.get("title_en")
        if not name_hy and not self.sections_from_files:
            # a sheet without a title above the table: its name, else the publication title
            name_hy, name_en = self._fallback_table_names(t)
        self.add_dim_value("table", cluster.code, name_hy=" ".join(name_hy.split())[:300] or None,
                           name_en=" ".join((name_en or "").split())[:300] or None,
                           parent_code=t["section"])
        if rt:
            self._vote("table", cluster.code, " ".join((rt["title"] or rt["caption"] or "").split())[:300] or None)
        # in "structure" tables, columns with 100 in the total row are shares
        col_total100 = {o["col"] for o in obs if o["value"] is not None and abs(o["value"] - 100) < 0.051
                        and _TOTAL_RE.match(o["row_label"] or "")}
        # columns: periods with years carried from left to right, within one table of a sheet
        col_labels = {col: join_split_months(join_split_words(
                          next((o["col_label"] for o in obs if o["col"] == col and o["col_label"]), "") or ""))
                      for col in sorted({o["col"] for o in obs})}
        col_info: dict[int, tuple] = {}
        for n in sorted(headings):
            own = {o["row"] for o in obs if o["col"] // NEXT == n}
            cols = ({c for c in col_labels if c < NEXT} if not n else {o["col"] for o in obs if o["row"] in own})
            info = self._column_periods({c: col_labels[c] for c in sorted(cols, key=lambda c: c % NEXT)}, table_years[n],
                                        issue_end if n else None, stacked=len(headings) > 1)
            if n and (_NEW_YEAR_RE.search(headings[n].title) or _NEW_YEARS_RE.search(headings[n].title)) and all(
                    p.form == "year" for _, ps in info.values() for p in ps):
                info = {c: (x, [PeriodRef(p.year, 1, 1, p.span, "date") for p in ps]) for c, (x, ps) in info.items()}
            self._years_alone(t, info)
            if len(headings) > 1:  # "2014=100 | III quarter": the quarter against 2014
                info = {c: (x, ps + self._base_years(x) if ps else ps) for c, (x, ps) in info.items()}
            col_info |= {c: x for c, x in info.items() if c // NEXT == n}
        # rows: a row is a "period row" (months in rows), a "measure row" ("in % to the previous
        # month" in the stub of a table with periods in columns) or an item row
        row_info: dict[int, dict] = {}
        current = table_year
        named = False  # the rows name their year, not the title of the table
        last_group, in_heading, table = None, False, None
        dup: dict[str, int] = defaultdict(int)
        place = 0
        for r in sorted({o["row"] for o in obs}):
            if r // ROWS_APART != place:  # the next of the tables side by side, with the same names or others
                place, current, last_group, in_heading = r // ROWS_APART, table_year, None, False
                dup.clear()
            label = next((o["row_label"] for o in obs if o["row"] == r), "") or ""
            inh = next((o["row_label_inherited"] for o in obs if o["row"] == r), False)
            part = next((o.get("below") for o in obs if o["row"] == r), None)
            if part is not table and part is not None and part.header:  # the years of the rows begin anew
                table_year = current = table_years[max(o["col"] // NEXT for o in obs if o["row"] == r)]
                named = False
            table = part
            # a year heading over a block of rows ("2000 թվական" over its months and quarters)
            group = next((o["row_group"] for o in obs if o["row"] == r and o["row_group"]), None)
            if group != last_group:
                gps = find_periods(group) if group else []
                heading = (gps[0].year if len(gps) == 1 and gps[0].form == "year" and "%" not in group
                           and len(loose_key(strip_periods(group), stopwords=True)) <= 3 else None)
                if heading:  # not a measure group such as "%, 2022թ. / 2021թ."
                    current, named = heading, True
                elif in_heading:  # the block of the year heading ends
                    current, named = table_year, False
                in_heading, last_group = heading is not None, group
            ps = find_periods(join_split_words(label))
            filled = []
            for p in ps:
                if p.year:
                    current, named = p.year, True
                q = p if p.year else p.with_year(current)
                if part is not None:
                    q = self._first_day(label, q)
                    if not p.year and self._after(q, issue_end):  # "December" in a lower table of the issue for January
                        q = q.with_year(q.year - 1)
                filled.append(q)
            measure, target, ref = self._measure(label, filled, "") if not inh else ("level", None, None)
            if part is not None:
                measure, target, ref = self._lower_measure(label, filled, "", (measure, target, ref))
            rest = _clean(_MEASURE_WORDS_RE.sub(" ", re.sub(r"-\s+", "", strip_periods(label))))
            if part is not None and measure == "level" and target is not None:  # "as of 1 April" in the rows
                rest = _AS_OF_RE.sub("", rest)
            info = {"measure": measure, "target": target, "ref": ref, "periods": filled, "named": named,
                    "year": current if in_heading else next((o.get("row_year") for o in obs if o["row"] == r), None)}
            if filled and len(loose_key(rest, stopwords=True)) <= 3 and not inh:
                info["kind"] = "period"
                # tables with several blocks of months ("Export" months..., "Import" months...)
                group = next((o["row_group"] for o in obs if o["row"] == r and o["row_group"]), None)
                gkey = row_key(group, cluster.points) if group and not find_periods(group) else ""
                info["item"] = _code(gkey) if gkey else "-"
                if gkey:
                    group_en = next((o.get("row_group_en") for o in obs if o["row"] == r and o.get("row_group_en")),
                                    None)
                    self.add_dim_value("item", info["item"], name_hy=" ".join(group.split()),
                                       name_en=" ".join(group_en.split()) if group_en else None)
            elif measure != "level" and len(loose_key(rest, stopwords=True)) <= 3:
                info["kind"] = "measure"
                info["item"] = "-"
            else:
                info["kind"] = "item"
                key = row_key(label, cluster.points) + (" [2]" if inh else "")
                dup[key] += 1
                if dup[key] > 1:
                    key += f" #{dup[key]}"
                info["item"] = _code(key)
                ru_name = (ru or {}).get("rows", {}).get(r) if ru else None
                en_name = next((o.get("row_label_en") for o in obs if o["row"] == r), None)
                self.add_dim_value("item", info["item"], name_hy=" ".join(label.split()) or None,
                                   name_en=" ".join(en_name.split()) if en_name else None)
                self._vote("item", info["item"], " ".join(ru_name.split()) if ru_name else None)
            row_info[r] = info
        # the months of 2014 and, below them, those of 2015 under the header "2014" of a page
        blocks: dict[tuple, int] = defaultdict(int)
        rows_of = {o["row"]: (o["row"] // ROWS_APART, id(o.get("below"))) for o in obs}
        for r, info in row_info.items():
            if info["kind"] == "period" and not info["named"]:
                p = info["target"] or info["periods"][0]
                key = (rows_of[r], info["item"], info["measure"], p.m1, p.m2)
                blocks[key] += 1
                info["block"] = blocks[key]
        n_blocks = {k: max(n for (x, *_), n in blocks.items() if x == k) for k in {k for k, *_ in blocks}}
        # per column: measure, the measure named by the unit line, unit and variable
        col_cache: dict[int, dict] = {}
        old_pairs = {n for n, h in headings.items() if self._old_pair(
            " | ".join([h.title, "" if n else t.get("header_text") or "", *(x for col, (x, _) in col_info.items() if col // NEXT == n)]))}
        for col, (label, cps) in col_info.items():
            h = headings[col // NEXT]
            c_unit, rest = find_unit(label)
            if col >= NEXT:  # the day and the month belong to the period, "31.03.2021", the month to the measure
                rest = _SAME_MONTH_RE.sub("", _DAY_OF_YEAR_RE.sub("", rest))
            # a word hyphenated over two header rows: "Ընդա- | մենը"
            rest = _HEADER_HYPHEN_RE.sub("", rest)
            variable = _clean(_MEASURE_WORDS_RE.sub(" ", re.sub(r"-\s+", "", strip_periods(rest))))
            measure = self._measure(label, cps, h.title)
            if col >= NEXT:
                measure = self._lower_measure(label, cps, h.unit_line, measure)
            col_cache[col] = {
                "measure": measure, "unit": c_unit, "variable": variable,
                "vkey": loose_key(variable, stopwords=True), "vkey_full": loose_key(variable),
                "year": self._year_over(label) or (
                    self._year_compared(label, cps, measure, table_years[col // NEXT]) if col // NEXT not in old_pairs else None),
                "measure_unit_line": (self._unit_line_measure(label, cps, h.title, h.unit_line)
                                      if h.unit_line and h.unit is None and c_unit is None else None)}
        share_periods = self._periods_of_shares(col_info, col_cache)
        named_years: dict[int, int] = {}  # the last year over the columns of a table
        for col, cc in col_cache.items():
            named_years[col // NEXT] = max(named_years.get(col // NEXT, 0), cc["year"] or 0)
        # an absolute change without the periods it compares: those of two level columns beside it,
        # when the values of the rows confirm the difference
        level = [(col, ps[0]) for col, (_label, ps) in col_info.items()
                 if ps and ps[0].year and len({(p.year, p.m1, p.m2) for p in ps}) == 1
                 and col_cache[col]["measure"][0] == "level"]
        values = {(o["row"], o["col"]): o["value"] for o in obs if o["value"] is not None}
        for col, cc in col_cache.items():
            m, tgt, _ref = cc["measure"]
            cc["yoy_pair"] = None
            if m == "abs" or (m == "abs_yoy" and tgt is None):
                beside = {c for r, c in values if (r, col) in values}  # not of another table of the sheet
                cc["yoy_pair"] = self._yoy_pair([x for x in level if x[0] in beside], tgt, values, col)
        years = year_cells([{**o, "col": o["col"] % NEXT} for o in obs] if len(headings) > 1 else obs)
        self.count("skipped_years", len(years))
        recs: list[dict] = []
        for o in obs:
            if o["value"] is None or (o["row"], o["col"] % NEXT) in years:
                continue
            h = headings[o["col"] // NEXT]
            label, cps = col_info[o["col"]]
            cc = col_cache[o["col"]]
            ri = row_info[o["row"]]
            measure, target, ref = cc["measure"]
            if ri["kind"] == "period":
                # the period is in the row; the row may also carry the measure ("2014 to 2013, %")
                if ri["measure"] != "level":
                    measure, ref = ri["measure"], ri["ref"]
                row_target = ri["target"] or ri["periods"][0]
                if cc["year"] and not ri["named"]:  # months under "2014", or under "2014 | 2015"
                    n = o["col"] // NEXT
                    last = table_years[n] if table_years[n] >= pub_end.year - self.max_lookback_years else pub_end.year
                    next_years = ri["block"] > 1 and named_years[n] + n_blocks[rows_of[o["row"]]] - 1 == last
                    row_target = row_target.with_year(named_years[n] + ri["block"] - 1 if next_years else cc["year"])
                if (measure in ("abs_ref", "ref_explicit") and target is not None and ref is not None and target.year and ref.year
                        and row_target.year and (target.m1, target.m2) == (ref.m1, ref.m2) and not _BASE_RE.match(label[ref.span[1]:])):
                    # "2004թ. տվյալների բացարձակ փոփոխությունը 2003թ. տվյալների նկատմամբ", "%, 2004թ. / 2003թ."
                    # over the months of 2004 in rows: each month against the same month of 2003
                    ref = PeriodRef(row_target.year - (target.year - ref.year), row_target.m1, row_target.m2,
                                    ref.span, row_target.form)
                target = row_target
            elif ri["kind"] == "measure":
                measure, ref = ri["measure"], ri["ref"] or ref
                if target is None and ref is None:
                    target = past_years.get(o["col"] // NEXT)
                if target is None:
                    target = self._default_target(ref, h.periods, pub_end, t)
            else:
                if measure == "level" and ri["measure"] != "level":
                    measure, ref = ri["measure"], ri["ref"]
                elif cc["yoy_pair"] is not None:
                    measure, target, ref = cc["yoy_pair"]
                    self.count("abs_periods_from_columns" if measure == "abs_ref" else "abs_header_but_ratio_values")
                if target is None and ref is None:
                    target = share_periods.get(o["col"])
                if target is None and o["col"] >= NEXT and ri["year"] and ri["year"] < pub_end.year:
                    target = PeriodRef(ri["year"], 1, 12, (0, 0), "year")  # the year over a block of rows or beside the name
                if target is None and ref is None:
                    target = past_years.get(o["col"] // NEXT)
                if target is None:
                    target = self._default_target(ref, h.periods, pub_end, t)
            col_unit = cc["unit"]
            unit_pct = False
            to_gdp = bool(_TO_GDP_RE.search(label))  # in a table "in % to the total" too
            if measure == "level" and cc["measure_unit_line"] is not None and not to_gdp:
                m2, t2, r2 = cc["measure_unit_line"]
                if m2 == "ref_explicit" and r2 is None:
                    unit_pct = True  # "in % to" without the reference period: keep as a percentage
                elif m2 != "level":
                    measure, ref = m2, r2
                    if ri["kind"] != "period" and t2 is not None:
                        target = t2
                elif _PCT_UNIT_RE.search(h.unit_line):
                    unit_pct = True
            if (measure == "level" and h.struct and col_unit is None and h.unit is None and h.title_unit is None
                    and (h.percent or o["col"] in col_total100) and not _GROWTH_RE.search(label) and not to_gdp):
                measure = "share"
                self.count("share_from_structure")
            item_code = ri["item"]
            if target is None or target.year is None:
                self.count("skipped_no_period")
                continue
            if o["col"] >= NEXT and target.form == "year" and (
                    target.year > pub_end.year or target.year < pub_end.year - self.max_lookback_years
                    or (measure != "level" and target.dates()[1] > issue_end)):
                # "2019" over a lower table of the issue for 2018, "dates of the documents 1982-2012"
                target = self._default_target(None, (), pub_end, t)
                self.count("lower_tables_with_period_of_issue")
            if measure == "ref_explicit":
                measure = self._relation(target, ref)
            elif measure.startswith("abs"):
                ref = self._abs_reference(measure, target, ref)
                measure = "abs_yoy" if ref is not None and ref.year and self._relation(target, ref) == "yoy" else "abs_ref"
            if target.year < pub_end.year - self.max_lookback_years:
                self.count("skipped_implausible_year")
                continue
            if target.form == "date":  # the stock "as of" the date of a snapshot issue or 1 January
                start = end = t["period_end"] if t.get("period_type") == "date" else date(target.year, target.m1, 1)
            else:
                start, end = target.dates()
            # an issue for 2002 has the stock of 1 January 2003
            if end > (issue_end + timedelta(days=1) if target.form == "date" else issue_end):
                self.count("skipped_after_issue_period")
                continue
            # levels and absolute changes have the unit of the level (percentage points of a rate in %)
            lvl = measure in ("level", "abs_yoy", "abs_ref")
            unit = col_unit
            if unit is None and measure == "level" and ("%" in label or to_gdp):
                unit = "pct"  # "growth rate, %" in a table "thousand dollars"
            if measure == "level" and _ROW_PER_CENT_RE.match(o["row_label"] or ""):
                unit = "pct"
            if unit is None:
                unit = h.unit
            if unit is None and lvl:
                unit, _ = find_unit(o["row_label"])  # "export, mln. dollars" in the stub
            if unit is None and lvl:
                unit, _ = find_unit(o["row_group"])  # a group row "Export, thousand dollars"
            if unit is None and lvl:
                unit = h.title_unit
            if unit is None and lvl and ("%" in label or unit_pct or h.percent):
                unit = "pct"
            if not lvl:
                unit = None  # percentages: the unit is implied by the indicator
            indicator = {"level": "value", "yoy": "pct_yoy", "prev": "pct_prev", "dec": "pct_dec",
                         "share": "share", "abs_yoy": "abs_yoy", "abs_ref": "abs_ref"}.get(measure, "pct_ref")
            ref_code = None
            if indicator == "pct_ref" and ref is None:
                self.count("skipped_unknown_reference")
                continue
            if indicator == "abs_ref" and (ref is None or ref.year is None):
                ref_code = "-"  # not named by the table
                self.count("abs_unknown_reference")
            elif indicator in ("pct_ref", "abs_ref"):
                rs, re_ = ref.dates()
                ref_code = f"{rs:%Y-%m}..{re_:%Y-%m}" if rs != re_.replace(day=1) else f"{rs:%Y-%m}"
            recs.append({"o": o, "indicator": indicator, "item": item_code, "unit": unit or "-", "ref": ref_code,
                         "kind": "date" if target.form == "date" else target.kind, "start": start, "end": end,
                         "variable": cc["variable"],
                         "vkey": cc["vkey"], "vkey_full": cc["vkey_full"]})
        yield from self._emit(t, cluster, recs, ru)

    def _emit(self, t: dict, cluster: Group, recs: list[dict], ru: dict | None) -> Iterator[Obs]:
        """Resolve key collisions inside one table and yield observations.

        Two cells of the same table and issue must not map to the same series and period. When
        they do, the columns are first told apart by their full text (without dropping words such
        as "total", "of which"), then by their position; rows by their position.
        """
        def key(r: dict) -> tuple:
            return (r["indicator"], r["item"], r["vkey"], r["unit"], r["ref"], r["start"], r["end"])

        for step in ("full", "column", "row"):
            groups: dict[tuple, list[dict]] = defaultdict(list)
            for r in recs:
                groups[key(r)].append(r)
            clashes = [g for g in groups.values() if len(g) > 1]
            if not clashes:
                break
            for g in clashes:
                cols = sorted({r["o"]["col"] % NEXT for r in g})
                rows = sorted({r["o"]["row"] for r in g})
                if step == "full" and len(cols) > 1:
                    bad = {r["o"]["col"] for r in g}
                    for r in recs:
                        if r["o"]["col"] in bad and r["vkey_full"] != r["vkey"]:
                            r["vkey"] = r["vkey_full"]
                    self.count("collisions_full_text")
                elif step == "column" and len(cols) > 1:
                    for r in g:
                        r["vkey"] = f"{r['vkey']}#{cols.index(r['o']['col'] % NEXT) + 1}"
                        r["variable"] = f"{r['variable']} #{cols.index(r['o']['col'] % NEXT) + 1}".strip()
                    self.count("collisions_column_position")
                elif step == "row" and len(rows) > 1:
                    for r in g:
                        r["item"] = f"{r['item']}#{rows.index(r['o']['row']) + 1}"
                    self.count("collisions_row_position")
        seen: set[tuple] = set()
        for r in recs:
            k = key(r)
            if k in seen:
                self.count("collisions_dropped")
                continue
            seen.add(k)
            o = r["o"]
            var_code = _code(r["vkey"]) if r["vkey"] else "-"
            if r["vkey"]:
                ru_col = (ru or {}).get("cols", {}).get(o["col"]) if ru else None
                ru_var = _clean(_MEASURE_WORDS_RE.sub(" ", strip_periods(find_unit(ru_col)[1]))) if ru_col else None
                if ru_var and "#" in r["vkey"]:
                    ru_var += " #" + r["vkey"].rsplit("#", 1)[1]
                en_col = o.get("col_label_en")
                en_var = _clean(_EN_MEASURE_WORDS_RE.sub(" ", strip_periods(en_col))) if en_col else None
                if en_var and "#" in r["vkey"]:
                    en_var += " #" + r["vkey"].rsplit("#", 1)[1]
                self.add_dim_value("variable", var_code, name_hy=r["variable"] or None, name_en=en_var or None)
                self._vote("variable", var_code, ru_var or None)
            if "#" in r["item"]:
                self.add_dim_value("item", r["item"], note="repeated row label")
            dims = {"section": t["section"], "table": cluster.code, "item": r["item"], "variable": var_code,
                    "unit": r["unit"]}
            if r["ref"] == "-":
                dims["reference"] = "-"
                self.add_dim_value("reference", "-", name_en="not named by the table", name_hy="Աղյուսակում նշված չէ",
                                   name_ru="Не указан в таблице")
            elif r["ref"]:
                dims["reference"] = r["ref"]
                self.add_dim_value("reference", r["ref"], name_en=r["ref"], name_hy=r["ref"], name_ru=r["ref"])
            self.count(f"obs_{r['indicator']}")
            yield Obs(r["indicator"], dims, r["kind"], r["start"], r["end"], o["value"], t["pub_id"], t["sha256"],
                      t["sheet_name"] or str(t["table_no"]), o.get("source_row", o["row"]),
                      o.get("source_col", o["col"]), o["value_text"])

    @staticmethod
    def _years_listed_in_top_cell(col_labels: dict[int, str]) -> dict[int, int]:
        """One top header cell over k columns that lists k years one after the other, where the
        months took the first year ("Փաստացի հունվար հունիս 2006թ. 2005թ." over the columns of
        2006 and 2005 in the editions of 2002-2009): the i-th column is of the i-th year. A
        column may repeat its own year in a row below ("… 2006թ. 2005թ. | 2006թ."). Years joined
        by anything but spaces ("2023թ. / 2022թ.", "2015թ. IV եռամսյակ | 2014թ. … նկատմամբ") are
        a comparison of one column, not a list."""
        groups: dict[str, list[int]] = defaultdict(list)
        below: dict[int, str] = {}
        for col in sorted(col_labels):
            parts = [s.strip() for s in col_labels[col].split("|")]
            if len(parts) > 1 and re.fullmatch(r"\d{0,2}", parts[-1]):
                parts = parts[:-1]  # the column number, or the empty place of a lost one
            if parts[0]:
                groups[parts[0]].append(col)
                below[col] = " ".join(parts[1:])
        out: dict[int, int] = {}
        for top, cols in groups.items():
            runs = _YEAR_LIST_RE.findall(top)
            if len(cols) < 2 or len(runs) != 1:
                continue
            years = [int(y) for y in _YEAR_RE.findall(runs[0])]
            if (len(years) != len(cols) or len(set(years)) != len(years)
                    or len(_YEAR_RE.findall(top)) != len(years)):
                continue
            if all(set(map(int, _YEAR_RE.findall(below[c]))) <= {y} for c, y in zip(cols, years, strict=True)):
                out.update(zip(cols, years, strict=True))
        return out

    def _years_alone(self, t: dict, col_info: dict[int, tuple]) -> None:
        """What the years without months over the columns stand for."""
        self._bare_years_as_issue_months(t, col_info)

    @staticmethod
    def _bare_years_as_issue_months(t: dict, col_info: dict[int, tuple]) -> None:
        """A year alone over a column of an issue that ends before December ("2011թ." in the
        issue of January-June 2011, the line of months under "Փաստացի" lost to the title) is
        not the whole year, which has not ended, but the months of the issue; so is an earlier
        year alone over the same variable ("2010թ." beside it). The same goes for two years compared
        ("%, 2023թ. / 2022թ." in the issue of September 2023: September of each year), also by an
        absolute change ("2023թ. բացարձակ փոփոխությունը 2022թ. նկատմամբ")."""
        start, end = t.get("period_start"), t.get("period_end")
        if t.get("period_type") not in ("ytd", "month") or not start or not end or start.year != end.year:
            return
        if any(p.form != "year" for _, ps in col_info.values() for p in ps):
            return  # the header names its months: a year alone there is something else
        bare = {col: (label, ps) for col, (label, ps) in col_info.items()
                if all(p.year for p in ps) and len(ps) in (1, 2)}
        current = {_clean(strip_periods(label)) for label, ps in bare.values() if ps[0].year == end.year}
        form = "month" if start.month == end.month else "range"
        for col, (label, ps) in bare.items():
            if ps[0].year <= end.year and _clean(strip_periods(label)) in current:
                col_info[col] = (label, [PeriodRef(p.year, start.month, end.month, p.span, form) for p in ps])

    @staticmethod
    def _periods_of_shares(col_info: dict[int, tuple], col_cache: dict[int, dict]) -> dict[int, PeriodRef]:
        """{column: period} of the shares without a period in a lower table: "2014 | Share, % | 2015 | Share, %" has
        each share under the same name beside the amounts it is of."""
        columns: dict[tuple[int, str], list[int]] = defaultdict(list)
        for col, (label, ps) in col_info.items():
            if col >= NEXT and not ps and col_cache[col]["measure"][0] == "share":
                columns[col // NEXT, label].append(col)
        out: dict[int, PeriodRef] = {}
        for cols in columns.values():
            periods = [ps[0] for c in cols if len(ps := col_info.get(c - 1, ("", []))[1]) == 1 and col_cache[c - 1]["measure"][0] == "level"]
            if len(periods) == len(cols) == len({p.dates() for p in periods}) > 1:
                out.update(zip(cols, periods, strict=True))
        return out

    @classmethod
    def _year_over(cls, label: str) -> int | None:
        """The year a column names for the months in its rows: "Total | 2014", "in % to December of the previous
        year | 2014", not "2014 = 100" or "in % to 2014". A year at the end of a text may be left from an old
        issue ("%, of the total demand, 2022" over the months of 2025)."""
        ps = find_periods(label)
        own = [p for p in ps if not (cls._is_reference(label, p) and not p.year) and not _BASE_RE.match(label[p.span[1]:])]
        if len(own) != 1 or own[0].form != "year" or cls._is_reference(label, own[0]) or label[:own[0].span[0]].rstrip()[-1:] not in ("", "|"):
            return None
        after = label[own[0].span[1]:].replace("|", " ").strip()
        return None if after.startswith(("համապատասխան", "նույն")) else own[0].year

    @staticmethod
    def _year_compared(label: str, cps: list[PeriodRef], measure: tuple[str, PeriodRef | None, PeriodRef | None],
                       table_year: int) -> int | None:
        """The same of a column that names two years and no months: 2019 of "%, 2019 / 2018", 2004 of "2004 |
        in % to the corresponding period of 2003". And 2018 of "%, to the same month of 2017" under a title left
        from 2008."""
        kind, target, _ = measure
        if kind == "yoy" and target is None and len(cps) == 1 and cps[0].year >= table_year:
            return cps[0].year + 1
        years = len(cps) > 1 and _roman_of(label) is None and all(p.form == "year" for p in find_periods(label))
        return target.year if years and target is not None and kind not in ("level", "share") else None

    @staticmethod
    def _old_pair(header: str) -> bool:
        """"%, 2019 / 2018", the only pair of years in the header of "…, 2020": left from the issues of the year
        before, for the table has the figures of 2020 and their ratios to 2019."""
        pairs = {int(y) for pair in _YEAR_PAIR_RE.findall(header) for y in _YEAR_RE.findall(pair)}
        named = {int(y) for y in _YEAR_RE.findall(_YEAR_PAIR_RE.sub("", header))}
        return len(named) == 1 and pairs == {max(named) - 1, max(named) - 2}

    @staticmethod
    def _lower_measure(label: str, cps: list[PeriodRef], unit_line: str, measure: tuple[str, PeriodRef | None, PeriodRef | None],
                       ) -> tuple[str, PeriodRef | None, PeriodRef | None]:
        """The measure of a column or row of a lower table, but under "+ / -" stand differences, and "persons, as of
        the end of January", "13-14 September" are levels, though the month is in the genitive as one compared with."""
        kind, target, ref = measure
        if (kind == "ref_explicit" and target is None and len(cps) == 1 and ref is cps[0] and "%" not in unit_line
                and "%" not in label and not _REF_RE.search(label) and not _REF_AFTER_RE.search(label[ref.span[1]:])):
            # "will be 6 years old before 1 September" names no period
            return "level", None if _BEFORE_RE.search(label[:ref.span[0]]) else ref, None
        if kind in _DIFFERENCES and (_DIFFERENCE_RE.search(label) or _DIFFERENCE_RE.search(unit_line)):
            return _DIFFERENCES[kind], target, ref
        return measure

    # ------------------------------------------------------------------ measures
    @staticmethod
    def _is_reference(label: str, p: PeriodRef) -> bool:
        """A period mention is the reference ("... in % to X") rather than the target."""
        a, b = p.span
        mention = label[a:b].strip()
        if re.search(r"[\u0531-\u0587]", mention):
            last = re.findall(r"[\u0531-\u0587]+", mention)
            if last and last[-1].endswith("ի"):  # Armenian genitive: "սեպտեմբերի", "կիսամյակի"
                return True
            # "… in % to | 2014" of a header in the order of its rows
            return bool(_REF_AFTER_RE.match(label[b:b + 25])) or (label[b:].strip() == "-ի" and bool(re.search(r"նկատմամբ[\s|]*$", label[:a])))
        before = label[max(0, a - 12):a].lower()
        return bool(re.search(r"(?:^|\s)(?:к|to|over|compared with)\s*$", before))

    def _measure(self, label: str, cps: list[PeriodRef], title: str) -> tuple[str, PeriodRef | None,
                                                                              PeriodRef | None]:
        """(measure, target period, reference period) of a column."""
        flat = " ".join(label.replace("|", " ").split())
        # line-break hyphenation inside words: "ժամանակա-շրջանի", "նկատ- մամբ", "տեսակա-րար"
        flat = re.sub(r"(?<=[\u0531-\u0587а-я])[-\u00ad]\s*(?=[\u0531-\u0587а-я])", "", flat)
        targets = [p for p in cps if not self._is_reference(label, p)]
        refs = [p for p in cps if self._is_reference(label, p)]
        target = targets[0] if targets else None
        if _ABS_CHANGE_RE.search(flat) and not _RATIO_RE.search(flat) and not _GROWTH_RE.search(flat):
            return self._abs_measure(label, flat, cps, targets, refs)
        if len(targets) >= 2 and _PLUS_MINUS_RE.search(label):
            return "abs_ref", targets[0], targets[1]
        # "2025թ. համապատասխան ժամանակաշրջանի նկատմամբ", "2017թ. նույն ամսվա նկատմամբ": the same period of 2025
        for p in list(targets):
            after = re.sub(r"\s?-\s*", "", label[p.span[1]:p.span[1] + 30].replace("|", " ")).strip()
            if p.form == "year" and after.startswith(("համապատասխան", "նույն")):
                targets.remove(p)
                target = targets[0] if targets else None
                if target is not None and p.year == target.year - 1:
                    return "yoy", target, None
                if target is None:
                    return "yoy", None, None
                return "ref_explicit", target, PeriodRef(p.year, target.m1, target.m2, p.span, target.form)
        if _SHARE_RE.search(flat) or (_SHARE_RE.search(title) and "%" in flat and not _REF_RE.search(flat)
                                      and not _GROWTH_RE.search(flat)):
            return "share", target, None
        if _DEC_RE.search(flat):
            return "dec", target, None
        if refs:
            return "ref_explicit", target, refs[0]
        if _YOY_RE.search(flat):
            return "yoy", target, None
        if _PREV_RE.search(flat):
            return "prev", target, None
        # "% 2026 / 2025", "2014=100 | 2016"
        if len(targets) >= 2 and ("%" in flat or _REF_RE.search(flat) or _BASE_RE.match(label[targets[1].span[1]:])):
            return "ref_explicit", targets[0], targets[1]
        if _REF_RE.search(flat):
            words = _TO_RE.findall(flat)
            if len(words) != len(_REF_RE.findall(flat)) or any(_PERIOD_WORD_RE.search(w) for w in words):
                return "ref_explicit", target, None
        return "level", target, None

    @staticmethod
    def _abs_measure(label: str, flat: str, cps: list[PeriodRef], targets: list[PeriodRef],
                     refs: list[PeriodRef]) -> tuple[str, PeriodRef | None, PeriodRef | None]:
        """(measure, target, reference) of an absolute change. Two periods named: the reference is the
        last one followed by "նկատմամբ" (else the last one), the target the first other one: in
        "2008թ. I կիսամյակի բացարձակ փոփոխությունը 2007թ. I կիսամյակի նկատմամբ" both are in the
        genitive, in "2004թ. մարտի վերջի բացարձակ փոփոխությունը 2003թ. տարեվերջի նկատմամբ" the
        target only. Otherwise the words name the relation ("abs_yoy", "abs_prev", "abs_dec": the
        reference follows from the target) or nothing ("abs": the other columns may give it)."""
        if len(cps) >= 2:
            compared = [p for p in cps if _COMPARED_WITH_RE.match(label[p.span[1]:p.span[1] + 40])]
            ref = compared[-1] if compared else cps[-1]
            return "abs_ref", next(p for p in cps if p is not ref), ref
        target = targets[0] if targets else None
        if _DEC_RE.search(flat):
            return "abs_dec", target, None
        if _YOY_RE.search(flat):
            return "abs_yoy", target, None
        if _PREV_RE.search(flat):
            return "abs_prev", target, None
        if refs:
            return "abs_ref", None, refs[0]
        return "abs", target, None

    @staticmethod
    def _abs_reference(measure: str, target: PeriodRef, ref: PeriodRef | None) -> PeriodRef | None:
        """The reference period of an absolute change by its relation to the target."""
        if measure == "abs_yoy":
            return PeriodRef(target.year - 1, target.m1, target.m2, (0, 0), target.form)
        if measure == "abs_dec":
            return PeriodRef(target.year - 1, 12, 12, (0, 0), "month")
        if measure == "abs_prev":
            length = target.m2 - target.m1 + 1
            idx = target.year * 12 + target.m1 - 1 - length
            if idx % 12 + length > 12:  # over the turn of the year ("November-January")
                return None
            return PeriodRef(idx // 12, idx % 12 + 1, idx % 12 + length, (0, 0), target.form)
        return ref if measure == "abs_ref" else None

    @staticmethod
    def _yoy_pair(level: list[tuple[int, PeriodRef]], target: PeriodRef | None, values: dict[tuple[int, int], float],
                  col: int) -> tuple[str, PeriodRef, PeriodRef | None] | None:
        """(measure, target, reference) of an absolute change column that does not name both periods:
        those of two level columns of the same months a year apart, the latest such pair unless the
        column names its target. In the balance of payments "Բացարձակ փոփոխությունը" stands beside
        "2018թ. հունվար-սեպտեմբեր", "2019թ. I, II, III եռամսյակ" and "2019թ. հունվար-սեպտեմբեր":
        January-September 2019 against January-September 2018. The values of the rows decide: the
        differences of the two columns give "abs_ref"; their ratios in percent ("2024թ. բացարձակ
        ցուցանիշի փոփոխությունը", the rest of the heading lost: 91.9 = 100 * 13122 / 14273) "yoy";
        neither, no pair."""
        by_period: dict[tuple, list[int]] = defaultdict(list)
        for c, p in level:
            by_period[(p.year, p.m1, p.m2)].append(c)
        pairs = [p for c, p in level if (p.year - 1, p.m1, p.m2) in by_period
                 and (target is None or (p.year, p.m1, p.m2) == (target.year, target.m1, target.m2))]
        if not pairs:
            return None
        p = max(pairs, key=lambda q: (q.year, q.m2, q.m2 - q.m1))
        rows = {r for r, c in values if c == col}
        best = (0, 0)  # rows given by the difference only, by the ratio only
        for tc in by_period[(p.year, p.m1, p.m2)]:
            for rc in by_period[(p.year - 1, p.m1, p.m2)]:
                diff = ratio = 0
                for r in rows:
                    v, a, b = values[(r, col)], values.get((r, tc)), values.get((r, rc))
                    if a is None or b is None:
                        continue
                    is_diff = abs(v - (a - b)) <= 0.11 + 1e-4 * max(abs(a), abs(b))
                    is_ratio = b != 0 and abs(v - 100 * a / b) <= 0.06 + 0.002 * abs(v)
                    diff += is_diff and not is_ratio
                    ratio += is_ratio and not is_diff
                best = max(best, (diff, ratio), key=lambda dr: max(dr))
        if best[0] > best[1]:
            return "abs_ref", p, PeriodRef(p.year - 1, p.m1, p.m2, (0, 0), p.form)
        if best[1] > best[0]:
            return "yoy", p, None
        return None

    def _unit_line_measure(self, label: str, cps: list[PeriodRef], title: str,
                           t_unit: str) -> tuple[str, PeriodRef | None, PeriodRef | None]:
        """The measure named by the unit line above the table ("նախորդ ամսվա նկատմամբ, %",
        "ընդամենի նկատմամբ, %") for a column whose header names none. A complete statement in the
        unit line wins; "in % to" alone is completed by the periods of the column ("2026 / 2025")."""
        m_u = self._measure(t_unit, [], "")
        if m_u[0] in ("prev", "yoy", "dec", "share"):
            return m_u[0], None, None
        if m_u[0] == "ref_explicit":
            return self._measure(label + " | " + t_unit, cps, title)
        return "level", None, None

    @staticmethod
    def _relation(target: PeriodRef, ref: PeriodRef | None) -> str:
        if ref is None:
            return "ref"
        if (ref.m1, ref.m2) == (target.m1, target.m2) and ref.year == target.year - 1:
            return "yoy"
        length = target.m2 - target.m1
        if ref.m2 - ref.m1 == length:
            t_idx = target.year * 12 + target.m1
            r_idx = ref.year * 12 + ref.m1
            if t_idx - r_idx == length + 1:
                return "prev"
        if ref.m1 == ref.m2 == 12 and ref.year == target.year - 1:
            return "dec"
        return "ref"

    @classmethod
    def _title_periods(cls, title: str, issue_end: date) -> list[PeriodRef]:
        """The periods of a title that can be the period of the table; the last one is.

        Left out: a period compared with ("2005թ. … (1998թ. … նկատմամբ)"), and the first day after the
        issue with all that is named before it, such as the date of the law on the marzes in the
        paragraph above "2003թ. հունվարի 1-ի դրությամբ". Then the table has the period of the issue.

        A period after the issue does not replace the one compared with, or the table would be left
        out: the catalog may have a wrong year for the issue (1141 of construction).

        A sheet may keep the title of an old issue beside its own ("…, 2024թ. / …, 2018թ."): the one of
        the year of the issue is the title."""
        titles = cls._same_titles(title)
        current = [t for t in titles if any(p.year == issue_end.year for p in find_periods(t))]
        if current and len(current) < len(titles):
            title = current[-1]
        ps = [p for p in find_periods(title) if p.year]
        if ps and cls._as_of_next_day(title, ps[-1], issue_end):
            return []
        own = [p for p in ps if not _COMPARED_WITH_RE.match(title[p.span[1]:p.span[1] + 40])
               and not cls._as_of_next_day(title, p, issue_end)]
        # of a year alone only the start is compared: it stands for its months up to the issue
        if own and own[-1].dates()[0 if own[-1].form == "year" else 1] <= issue_end:
            if len(own) < len(ps) and own[-1].form != "year":
                # lines of the headings of the columns in a wrong order ("2006թ. հունվարը … 2005թ.
                # հունվարի 2002թ. նկատմամբ"): the period that ends with the issue is the one
                own.sort(key=lambda p: p.form != "year" and p.dates()[1] == issue_end)
            return own
        return [p for p in ps if not cls._as_of_next_day(title, p, issue_end)]

    @staticmethod
    def _same_titles(title: str) -> list[str]:
        """The titles in one row of a sheet that differ in their periods, and maybe in a word, only."""
        titles = title.split(" / ")
        keys = [re.sub(r"\d", "", loose_key(strip_periods(t))) for t in titles]
        if len(titles) < 2 or not all(keys) or any(SequenceMatcher(None, keys[0], k).ratio() < 0.9 for k in keys[1:]):
            return []
        return titles

    @staticmethod
    def _as_of_next_day(title: str, p: PeriodRef, issue_end: date) -> bool:
        """"2000թ. ապրիլի 1-ի դրությամբ" in the issue of January-March: the state at the end of the
        issue's own period, not a value of April."""
        return bool(p.form == "month" and _FIRST_DAY_RE.match(title, p.span[1])
                    and date(p.year, p.m1, 1) == issue_end + timedelta(days=1))

    @staticmethod
    def _default_target(ref: PeriodRef | None, title_ps: Sequence[PeriodRef], pub_end: date, t: dict) -> PeriodRef:
        """Target period when the column does not name it."""
        if t.get("period_type") == "date" and ref is None:  # a snapshot issue: the stock as of its date
            return PeriodRef(pub_end.year, pub_end.month, pub_end.month, (0, 0), "date")
        if ref is not None and ref.year:
            length = ref.m2 - ref.m1
            m1 = max(1, pub_end.month - length)
            return PeriodRef(pub_end.year, m1, pub_end.month, (0, 0), ref.form)
        if title_ps and title_ps[-1].form != "year":
            return title_ps[-1]
        ps = t["period_start"]
        if ps and ps.year == pub_end.year:
            form = "month" if ps.month == pub_end.month else "range"
            return PeriodRef(pub_end.year, ps.month, pub_end.month, (0, 0), form)
        return PeriodRef(pub_end.year, pub_end.month, pub_end.month, (0, 0), "month")


class SVBuilder(BulletinBuilder):
    code = "sv"


class SimpleBulletinBuilder(BulletinBuilder):
    """Bulletins without section codes in their file names ("2nish_1_06.pdf" is a 2006 issue, not
    section 06): the whole issue is one section. Since the mid-2010s several of them are published as
    bilingual Armenian-English workbooks, used for the issues without an Armenian version."""

    scripts = ("hy", "mixed")
    sections_from_files = False
    skip_sections: set[str] = set()

    def __init__(self) -> None:
        super().__init__()
        # the frequency of the indicators is the one of the series (series.toml), not monthly as in sv
        freq = next((s["frequency"] for s in load_series() if s["code"] == self.code), None)
        if freq:
            self.indicators = tuple(replace(i, frequency=freq) for i in type(self).indicators)


class IndCommoditiesBuilder(SimpleBulletinBuilder):
    code = "ind_commodities"


class IndNace2Builder(SimpleBulletinBuilder):
    code = "ind_nace2"


class IndNace2MarzBuilder(SimpleBulletinBuilder):
    code = "ind_nace2_marz"
    territory_headings = True


class IndNace5Builder(SimpleBulletinBuilder):
    code = "ind_nace5"


class IndSizeBuilder(SimpleBulletinBuilder):
    code = "ind_size"


class CropBulletinBuilder(SimpleBulletinBuilder):
    """Bulletins with a table of the same rows and columns for every crop (see
    :mod:`armstat.series.crops`): such a table belongs to the crop its heading names. The heading is
    taken from the grid, the text of the page or the caption; a grid with several headings is split
    at them. Tables of one crop and one set of measures are one table across issues, whatever their
    layout; a table by marz whose crop is not known is a table of its own. The other tables are
    matched as in every bulletin, by the grids as they were extracted."""

    headings: type[FspHeadings] | type[CropHarvestHeadings]

    def _prepare_tables(self, ctx: Context, tables: list[dict]) -> list[dict]:
        self._as_extracted = [{**t} for t in tables]
        pages = ctx.staging_pages([t for t in tables if t["source"] != "sheet"])
        sections: dict[tuple[str, int], list] = {}
        out: list[dict] = []
        for i in range(0, len(tables), 500):
            part = tables[i:i + 500]
            cells: dict[int, list[dict]] = defaultdict(list)
            for c in ctx.staging_cells([t for t in part if t["source"] in ("pdf", "sheet")
                                        or by_marz(repair_armscii(t["row_labels"]))]):
                cells[c["table_id"]].append(c)
            for t in part:
                for b in (self._split_at_headings(t, cells[t["table_id"]]) or self._split_at_products(t, cells[t["table_id"]])
                          or [t]):
                    out.append(b)
                    if "subject" in b:
                        continue
                    if b["source"] == "pdf" and b["page_no"]:
                        key = (b["sha256"], b["page_no"])
                        if key not in sections:
                            sections[key] = page_sections(pages.get(key, ""), self.headings)
                        first, last = b.get("block", (0, float("inf")))
                        self._heading_from_page(b, [c for c in cells[t["table_id"]] if first <= c["row"] < last], sections[key])
                    if "subject" not in b:
                        self._heading_from_caption(b)
        self._unnumbered_headings(out)
        self._continued_tables(out)
        self._captioned_continuations(out, pages)
        for t in out:
            if t.get("subject") is None and not t.get("other_heading") and self.headings.without_heading(t):
                t["crop_unknown"] = True
            if t.get("crop_unknown"):
                self.count("tables_crop_unknown")
        return out

    def _split_at_headings(self, t: dict, cells: list[dict]) -> list[dict] | None:
        """The tables of a grid with headings among its rows; ``None``: no such rows, or the one
        heading above the table of a sheet, which is its title already."""
        if t["source"] not in ("pdf", "sheet"):  # a heading stands above a table of a Word file
            return None
        heads = heading_rows(cells, self.headings)
        subjects = [self.headings.of_section(text) for *_, text in heads]
        if not any(subjects) or (len(heads) == 1 and t["source"] == "sheet"):
            return None
        ends = [first for first, *_ in heads] + [max(c["row"] for c in cells) + 1]
        starts = [0] + [row + 1 for _, row, _ in heads]
        out = []
        for k, (first, last) in enumerate(zip(starts, ends, strict=True)):
            n = block(t["source"], cells, first, last)
            labels = " | ".join(dict.fromkeys(o["row_label"] or "" for o in n.observations))
            # nothing under "4. Technical crops, …", which stands right above "4.1 …"; above the first
            # heading may be a table whose own heading is not a row of the grid
            if not n.observations or (k == 0 and not MARZ_RE.search(labels)):
                continue
            header = [c["text"] for c in cells if c["row"] - first in n.header_rows]
            part = {**t, "table_id": -(t["table_id"] * 100 + k), "grid_id": t["table_id"], "block": (first, last),
                    "unit": n.unit, "header_text": " | ".join(dict.fromkeys(header)), "row_labels": labels,
                    "n_numbers": len(n.observations)}
            if k:
                text, subject = heads[k - 1][2], self._subject_of(part, subjects[k - 1])
                part.update(title=text, caption=text, subject=subject, other_heading=subject is None)
            out.append(part)
        self.count("grids_split_at_headings")
        self.count("tables_of_split_grids", len(out))
        return out

    def _split_at_products(self, t: dict, cells: list[dict]) -> list[dict] | None:
        """The blocks of a table by product and marz; the periods are in the header of the grid, so its
        observations stay as they are. The rows above the first product are the rest of the last
        block of the table before (:meth:`_captioned_continuations`)."""
        product = getattr(self.headings, "product", None)
        if product is None or not by_marz(repair_armscii(t["row_labels"])):
            return None
        rows: dict[int, list[dict]] = defaultdict(list)
        for c in cells:
            if (c["text"] or "").strip():
                rows[c["row"]].append(c)
        heads = [(r, s, cs[0]["text"]) for r, cs in sorted(rows.items())
                 if len(cs) == 1 and (s := product(repair_armscii(cs[0]["text"])))]
        if not heads:
            return None
        starts, out = [0] + [r for r, *_ in heads], []
        for k, (first, last) in enumerate(zip(starts, starts[1:] + [max(rows) + 1], strict=True)):
            block_cells = [c for r in range(first, last) for c in rows.get(r, [])]
            labels = [c["text"] for c in block_cells if MARZ_RE.search(repair_armscii(c["text"]) or "")]
            if not k and not labels:  # the header
                continue
            part = {**t, "table_id": -(t["table_id"] * 100 + k), "grid_id": t["table_id"], "rows": (first, last),
                    "row_labels": " | ".join(labels), "n_numbers": sum(c["number"] is not None for c in block_cells)}
            if k:
                _, subject, text = heads[k - 1]
                part.update(title=text, caption=text, unit=text, subject=subject)
            else:
                part.update(rest_of_product=True, subject=None)
            out.append(part)
        self.count("grids_split_at_products")
        return out

    def _heading_from_page(self, t: dict, cells: list[dict], sections: list) -> None:
        numbers = numbers_of(c["text"] for c in cells if c["number"] is not None)
        i = find_section(numbers, sections)
        if i is None and under_two_headings(numbers, sections):
            t["other_heading"] = True
            t["crop_unknown"] = self.headings.without_heading(t)
            self.count("grids_under_two_headings")
        elif i == 0:
            t["above_headings"] = True  # maybe the end of the table of the page before
        elif i:
            subject = self._subject_of(t, self.headings.of_section(sections[i][0]))
            if subject is None:
                t.update(other_heading=True, section_heading=sections[i][0][:100])
                return
            own = self.headings.subject(repair_armscii(t["caption"]))
            t["subject"] = subject
            if not (subject.topic and own and own.key == subject.key):  # its own title has the unit too
                t.update(title=subject.title, caption=subject.title)
            self.count("headings_from_page_text")

    @staticmethod
    def _subject_of(t: dict, subject: Subject | None) -> Subject | None:
        """The topics are those of the tables by marz; other tables tell them by their rows."""
        return None if subject and subject.topic and not by_marz(repair_armscii(t["row_labels"])) else subject

    def _heading_from_caption(self, t: dict) -> None:
        if t.get("other_heading") or t.get("above_headings"):
            return
        subject = self._subject_of(t, self.headings.subject(repair_armscii(t["caption"]))
                                   or self.headings.subject(repair_armscii(t["title"])))
        if subject is not None:
            t["subject"] = subject
            if not subject.topic and t["source"] != "sheet" and t["text_script"] != "mixed":  # without the footnotes before it
                t.update(title=subject.title, caption=subject.title)

    def _unnumbered_headings(self, tables: list[dict]) -> None:
        """A heading without its number at the end of a caption: known from other issues."""
        known = {t["subject"].crop: t["subject"] for t in tables if t.get("subject") and not t["subject"].measures}
        for t in tables:
            if t["source"] == "pdf" or t.get("subject") or t.get("other_heading"):
                continue
            text = letters(repair_armscii(t["caption"]) or "")
            crop = max((k for k in known if len(k) >= 15 and text.endswith(k)), key=len, default=None)
            if crop:
                t.update(subject=known[crop], title=known[crop].title, caption=known[crop].title)
                self.count("headings_without_number")

    def _continued_tables(self, tables: list[dict]) -> None:
        """The last rows of a table by marz on the next page of a PDF, above its first heading."""
        by_file: dict[str, list[dict]] = defaultdict(list)
        for t in tables:
            if t["source"] == "pdf":
                by_file[t["sha256"]].append(t)
        for file_tables in by_file.values():
            main: dict | None = None
            for t in sorted(file_tables, key=lambda x: x["table_no"]):
                if t.get("subject") or t.get("other_heading"):
                    main = t if t.get("subject") else None
                elif (t.get("above_headings") and main is not None and t["page_no"] == main["page_no"] + 1
                        and t["n_cols"] == main["n_cols"]
                        and (by_marz(t["row_labels"]) if main["subject"].topic else self.headings.without_heading(t))):
                    t.update(subject=main["subject"], title=main["title"], caption=main["caption"],
                             continues=main["table_id"])
                    self.count("tables_continued_on_next_page")

    def _captioned_continuations(self, tables: list[dict], pages: dict[tuple[str, int], str]) -> None:
        """"Աղյուսակ 3.9.-ի շարունակություն" names no subject: it is that of table 3.9 of the file, whose
        heading is in the text, or else of the table before. The rest is the same table when it has
        other rows; equal rows belong to groups whose names are lost."""
        headings = self.headings
        if not hasattr(headings, "continued"):
            return
        numbered: dict[str, dict[str, str]] = defaultdict(dict)
        for (sha, _no), text in sorted(pages.items()):
            for number, heading in headings.numbered(repair_armscii(text) or "").items():
                numbered[sha].setdefault(number, heading)
        extracted = {t["table_id"]: t for t in self._as_extracted}
        latest: dict[tuple[str, str], dict] = {}  # the last table of a subject in a file
        before: dict[str, dict] = {}
        rows: dict[int, set[str]] = {}  # of a table with all its parts
        for t in sorted(tables, key=lambda x: (x["table_no"], x.get("block") or x.get("rows") or (0, 0))):
            sha, main = t["sha256"], before.get(t["sha256"])
            labels = {letters(x) for x in (repair_armscii(t["row_labels"]) or "").split(" | ")} - {""}
            number = None if t.get("subject") else next(
                (n for f in ("section_heading", "caption", "title", "header_text") if (n := headings.continued(repair_armscii(t.get(f))))), None)
            heading = numbered[sha].get(number or "")
            if t.get("subject"):
                pass
            elif t.get("rest_of_product"):
                if main and main["subject"].topic:
                    t.update(subject=main["subject"], title=main["title"], caption=main["caption"], unit=main["unit"])
            elif number and by_marz(repair_armscii(t["row_labels"])):
                if heading:
                    subject = headings.topic_of(heading)
                    t.update(subject=subject, title=heading, caption=heading)
                elif main and main["subject"].topic:
                    t.update(subject=main["subject"], title=main["title"], caption=main["caption"], unit=t["unit"] or main["unit"])
            elif heading:
                t.update(title=heading, caption=heading)
                extracted[t["table_id"]].update(title=heading, caption=heading)
                self.count("continued_tables_with_heading")
            if (subject := t.get("subject")) is None:
                if t.get("rest_of_product") or (number and by_marz(repair_armscii(t["row_labels"]))):
                    t["crop_unknown"] = True
                before.pop(sha, None)
                continue
            root = latest.get((sha, subject.key))
            if (number or t.get("rest_of_product")) and subject.topic:
                self.count("tables_captioned_as_continued")
                if root and t["n_cols"] == root["n_cols"] and not labels & rows[root["root"]]:
                    t["continues"] = root["root"]
                else:
                    t["rest"] = True
            t["root"] = t.get("continues", t["table_id"])
            rows.setdefault(t["root"], set()).update(labels)
            before[sha] = latest[(sha, subject.key)] = t

    def _observations(self, ctx: Context, tables: list[dict]) -> list[dict]:
        rows = super()._observations(ctx, [t for t in tables if "block" not in t and "rows" not in t])
        parts: dict[int, list[dict]] = defaultdict(list)
        for t in tables:
            if "rows" in t:
                parts[t["grid_id"]].append(t)
        for r in super()._observations(ctx, [{**ts[0], "table_id": grid} for grid, ts in parts.items()]) if parts else []:
            t = next((t for t in parts[r["table_id"]] if t["rows"][0] <= r["row"] < t["rows"][1]), None)
            if t:
                product = " ".join((t["title"] or "").split())
                if r["col"] >= NEXT and r["col_label"] and product:  # over the columns stands the title of the block
                    r["col_label"] = " | ".join(p for p in r["col_label"].split(" | ") if not p.startswith(product)) or None
                rows.append({**r, "table_id": t["table_id"]})
        blocks = [t for t in tables if "block" in t]
        if blocks:
            grids = {t["grid_id"]: {**t, "table_id": t["grid_id"]} for t in blocks}
            cells: dict[int, list[dict]] = defaultdict(list)
            for c in ctx.staging_cells(list(grids.values())):
                cells[c["table_id"]].append(c)
            for t in blocks:
                rows += [{"table_id": t["table_id"], **o}
                         for o in block(t["source"], cells[t["grid_id"]], *t["block"]).observations]
            if self.repairs_headers:
                for r in rows:
                    r["col_label"] = quarters_in_full(r["col_label"])
        # the rows on the next page have no header: that of the first part, column by column
        main = {t["table_id"]: t["continues"] for t in tables if "continues" in t}
        labels = {(r["table_id"], r["col"]): r["col_label"] for r in rows if r["table_id"] in set(main.values())}
        for r in rows:
            if r["table_id"] in main and not r["col_label"]:
                r["col_label"] = labels.get((main[r["table_id"]], r["col"]))
        with_crop = {t["table_id"] for t in tables if t.get("subject")}
        columns: dict[int, dict[int, str | None]] = defaultdict(dict)
        for r in rows:
            if r["table_id"] in with_crop:
                columns[r["table_id"]][r["col"]] = r["col_label"]
        completed = {(t, col): label for t, cols in columns.items() for col, label in complete_measures(cols).items()}
        for r in rows:
            r["col_label"] = completed.get((r["table_id"], r["col"]), r["col_label"])
        return rows

    def _cluster(self, tables: list[dict]) -> dict[int, Group]:
        self._repair_labels(self._as_extracted)
        matched = super()._cluster(self._as_extracted)
        assigned = self._cluster_topics([t for t in tables if (s := t.get("subject")) and s.topic
                                         and "continues" not in t])
        groups: dict[tuple[str, int], Group] = {}  # (heading, which one in the issue)
        # the larger one first: a header read as a table of its own ("2001 | 2002 | …") comes second
        for t in sorted(tables, key=lambda x: -(x["n_numbers"] or 0)):
            if "continues" in t or t["table_id"] in assigned:
                continue
            if t.get("crop_unknown"):
                kind, key = "crop?", f"{t['sha256']}|{t['table_no']}|{t.get('block')}"
            elif t.get("subject"):
                kind, key = "crop", t["subject"].key
            elif "block" in t:  # another table in the grid of a crop ("3.9. Cattle, …" under the grapes)
                kind, key = "heading", letters(t["title"] or "")
            else:
                assigned[t["table_id"]] = matched[t["table_id"]]
                continue
            n = 0
            while (key, n) in groups and t["pub_id"] in groups[(key, n)].pubs:
                n += 1
            if n:
                self.count("tables_same_crop_in_issue")
            code = f"{t['section']}.{_code(kind, key, str(n), n=6)}"
            if kind == "crop?":
                self.add_dim_value("table", code, note="the subject is not known: the heading of the table is lost")
            g = assigned[t["table_id"]] = groups.setdefault((key, n), Group(-len(groups) - 1, t["section"], code=code))
            g.add(t["table_id"], t["pub_id"], t["published_date"] or date.min, None)
        for t in tables:
            if "continues" in t:
                assigned[t["table_id"]] = assigned[t["continues"]]
        self.stats.update(tables=len(assigned), table_clusters=len({g.uid for g in assigned.values()}))
        return assigned

    def _cluster_topics(self, tables: list[dict]) -> dict[int, Group]:
        """Tables of one topic matched by their rows and columns among themselves: an issue may have
        several (the locusts of two years, the end of a long table, which has the same marzes in
        other columns and is matched with such ends only)."""
        section = {t["table_id"]: t["section"] for t in tables}
        for t in tables:
            t["section"] = f"{t['section']}|{t['subject'].key}{'rest' if t.get('rest') else ''}"
            t["sig"] = make_signature(t["subject"].crop, t["row_labels"], t["header_text"], loose_key)
        assigned = match_tables(tables, threshold=self.min_similarity, stitch_threshold=self.stitch_similarity)
        for t in tables:
            t["section"] = section[t["table_id"]]
        nth: Counter = Counter()
        groups = {id(g): g for g in assigned.values()}.values()
        for i, g in enumerate(sorted(groups, key=lambda g: (g.section, g.first, min(m[0] for m in g.members)))):
            own, key = g.section.split("|", 1)
            g.uid, g.section, g.code = -100_000 - i, own, f"{own}.{_code('topic', key, str(nth[key]), n=6)}"
            nth[key] += 1
        self.count("topic_tables", len(assigned))
        self.count("topic_clusters", sum(nth.values()))
        return assigned


class FspBuilder(CropBulletinBuilder):
    code = "fsp"
    headings = FspHeadings
    repairs_headers = True

    def _years_alone(self, t: dict, col_info: dict[int, tuple]) -> None:
        """Stocks of livestock are as of 1 January of the year, in every issue. Beside the quarters of the
        year that has not ended yet the years are whole years, but not that one: over a column of an
        earlier year it is the heading of the quarters, drawn too wide by a PDF ("2006 | 2005")."""
        if self._as_of_new_year(t):
            for col, (label, ps) in col_info.items():
                col_info[col] = (label, [PeriodRef(p.year, 1, 1, p.span, "date") for p in ps])
            return
        super()._years_alone(t, col_info)
        start, end = t.get("period_start"), t.get("period_end")
        if t.get("period_type") not in ("ytd", "month") or not any(p.form == "quarter" for _, ps in col_info.values() for p in ps):
            return
        for col, (label, ps) in col_info.items():
            if any(p.form != "year" for p in ps) or all(p.year != end.year for p in ps):
                continue
            earlier = [p for p in ps if p.year < end.year]
            col_info[col] = (label, earlier or [PeriodRef(p.year, start.month, end.month, p.span, "range") for p in ps])

    @staticmethod
    def _as_of_new_year(t: dict) -> bool:
        """The tables of livestock: "… գլխաքանակը հունվարի 1-ի դրությամբ". Every issue has them, and a
        Word issue may keep nothing of the heading but the unit."""
        subject = t.get("subject")
        return bool((subject and subject.crop in FspHeadings.STOCKS)
                    or any(_NEW_YEAR_RE.search(t.get(f) or "") for f in ("title", "caption", "header_text")))


class ConstructionBuilder(SimpleBulletinBuilder):
    code = "construction"


class PopulationBuilder(SimpleBulletinBuilder):
    code = "population"


class AgriRealizationBuilder(SimpleBulletinBuilder):
    code = "agri_realization"


class CropHarvestBuilder(CropBulletinBuilder):
    code = "crop_harvest"
    headings = CropHarvestHeadings


class AgriMachineryBuilder(SimpleBulletinBuilder):
    code = "agri_machinery"


SIMPLE_BULLETINS = (IndCommoditiesBuilder, IndNace2Builder, IndNace2MarzBuilder, IndNace5Builder, IndSizeBuilder,
                    FspBuilder, ConstructionBuilder, PopulationBuilder, AgriRealizationBuilder, CropHarvestBuilder,
                    AgriMachineryBuilder)
