"""Parsing helpers for row and column labels: months, quarters, years, cities."""

from __future__ import annotations

import re
import unicodedata

MONTHS_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
             "october", "november", "december"]
# regex stems; tolerate frequent typos of the source ("հուվար", "փետվար", "սեպտեբեր")
MONTHS_HY = ["հու?ն?վար", "փետր?վար", "մարտ", "(?:ապրիլ|^ապրել$)", "մայիս", "հունի?ս", "հուլ[լն]?իս", "օգոստոս", "սեպտեմ?բեր",
             "հոկտեմ?բեր", "նոյեմ?բեր", "դեկտեմ?բեր"]
MONTHS_RU = ["январ", "феврал", "март", "апрел", "ма[йя]", "июн", "июл", "август", "сентябр", "октябр",
             "ноябр", "декабр"]
ROMAN_MONTHS = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"]

_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
_MONTH_RES = [
    (i + 1, re.compile(rf"(?<![\wԱ-և]){MONTHS_HY[i]}(?!յան|ուն)[Ա-և]*|\b{MONTHS_EN[i]}\b|"
                       rf"(?<![а-я]){MONTHS_RU[i]}(?!уни)[а-я]*", re.I))
    for i in range(12)
]
_ROMAN_RE = re.compile(r"(?<![\w.])(xii|xi|x|ix|viii|vii|vi|v|iv|iii|ii|i)(?![\w.])", re.I)
_QUARTER_RE = re.compile(r"(?<![\w.])(iv|iii|ii|i|[1-4])\s*(?:-?ին\s*)?(?:ե[ռո]ամսյակ|quarter|квартал)", re.I)


def normalise_label(text: str | None) -> str:
    if not text:
        return ""
    t = unicodedata.normalize("NFC", text).lower().replace("ё", "е")
    t = re.sub(r"[\s ]+", " ", t)
    return t.strip(" .,:;*")


def find_year(text: str) -> int | None:
    years = _YEAR_RE.findall(text or "")
    return int(years[0]) if years else None


def find_month(text: str) -> int | None:
    """Month from a header part: month names (hy/en/ru) or a Roman numeral standing alone."""
    t = text or ""
    for num, rx in _MONTH_RES:
        if rx.search(t):
            return num
    m = _ROMAN_RE.search(t)
    if m and "quarter" not in t.lower() and not re.search("ե[ռո]ամսյակ", t.lower()) and "квартал" not in t.lower():
        return ROMAN_MONTHS.index(m.group(1).lower()) + 1
    return None


def find_quarter(text: str) -> int | None:
    m = _QUARTER_RE.search(text or "")
    if not m:
        return None
    q = m.group(1).lower()
    return {"i": 1, "ii": 2, "iii": 3, "iv": 4}.get(q) or int(q)


# Cities where consumer prices are observed (code, Armenian, English, Russian).
CITIES = [
    ("yerevan", "Երևան", "Yerevan", "Ереван"),
    ("gyumri", "Գյումրի", "Gyumri", "Гюмри"),
    ("vanadzor", "Վանաձոր", "Vanadzor", "Ванадзор"),
    ("vagharshapat", "Վաղարշապատ", "Vagharshapat", "Вагаршапат"),
    ("ashtarak", "Աշտարակ", "Ashtarak", "Аштарак"),
    ("ijevan", "Իջևան", "Ijevan", "Иджеван"),
    ("hrazdan", "Հրազդան", "Hrazdan", "Раздан"),
    ("gavar", "Գավառ", "Gavar", "Гавар"),
    ("yeghegnadzor", "Եղեգնաձոր", "Yeghegnadzor", "Ехегнадзор"),
    ("kapan", "Կապան", "Kapan", "Капан"),
    ("artashat", "Արտաշատ", "Artashat", "Арташат"),
    ("talin", "Թալին", "Talin", "Талин"),
    ("dilijan", "Դիլիջան", "Dilijan", "Дилижан"),
    ("martuni", "Մարտունի", "Martuni", "Мартуни"),
    ("armavir", "Արմավիր", "Armavir", "Армавир"),
    ("goris", "Գորիս", "Goris", "Горис"),
    ("sevan", "Սևան", "Sevan", "Севан"),
    ("charentsavan", "Չարենցավան", "Charentsavan", "Чаренцаван"),
]
_CITY_RES = [(code, re.compile("|".join(re.escape(n) for n in names[0:3]), re.I)) for code, *names in
             [(c[0], c[1], c[2], c[3]) for c in CITIES]]
CITY_NAMES = {c[0]: {"name_hy": c[1], "name_en": c[2], "name_ru": c[3]} for c in CITIES}
_TOTAL_RE = re.compile(r"ՀՀ,?[\s|]*ընդամենը|^\s*RA\b|republic of armenia|республик", re.I)


def find_city(text: str | None) -> str | None:
    """City code from a label; 'AM' for the Republic total ('ՀՀ, ընդամենը')."""
    if not text:
        return None
    if _TOTAL_RE.search(text):
        return "AM"
    t = text.replace("Երևան", "Երևան")
    t = re.sub("եվ", "և", t, flags=re.I)  # capitals spell "և" as "ԵՎ": "ԵՐԵՎԱՆ", "ԻՋԵՎԱՆ"
    t = re.sub("վանաչոր", "Վանաձոր", t, flags=re.I)  # a misspelling of the source ("ՎԱՆԱՉՈՐ")
    for code, rx in _CITY_RES:
        if rx.search(t):
            return code
    return None
