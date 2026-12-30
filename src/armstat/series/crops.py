"""Tables of sown areas, yield and harvest told apart by the crop their heading names.

In ``fsp`` and ``crop_harvest`` the tables of all crops have the same rows (the marzes) and the
same columns; the crop is named by the heading only. The matching of :mod:`armstat.series.matching`
compares rows, columns and titles, so a table whose heading is lost joins the series of another
crop. The heading is lost in three ways:

* on a turned page of a PDF the caption is read from the wrong strip of the page (a column of the
  table itself), and a heading of three lines is cut to its last ones ("բերքատվությունը, ընդամենը
  բոլոր տնտեսություններում, ըստ մարզերի");
* the heading is a row of the grid, so that it ends up in the column labels;
* one grid holds several tables, each under its heading: the sheets of the workbooks ("3. …",
  "3.1 …", "3.2.1 …") and pages with two tables in one frame.

The functions here find the heading in the text of the page, which has all of them, or in the rows
of the grid, and name the subject of the table: the crop and what is measured.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise

from ..extract.grid import Cell, Grid, Normalised, normalise
from ..extract.numbers import is_year_like

MARZ_RE = re.compile(r"Արագածոտն|Արարատ|Արմավիր|Գեղարքունիք|Լոռի|Կոտայք|Շիրակ|Սյունիք|Վայոց\s*ձոր|Տավուշ")

_LETTERS_RE = re.compile(r"[^ա-և]")
_HYPHEN_RE = re.compile(r"(?<=[ա-և])-\s+(?=[ա-և])")
_AREA = r"(?:ցանքային\s+)?տարածություն[ա-և]*|ցանքատարածություն[ա-և]*"
_HARVEST = r"համախառն\s+բերք[ա-և]*"
_YIELD = r"(?:միջին\s+)?բերքատվություն[ա-և]*"
_MEASURE_RE = re.compile(rf"(?P<area>{_AREA})|(?P<harvest>{_HARVEST})|(?P<yield>{_YIELD})", re.I)
# what follows the first measure of a heading that names several ("ցանքատարածությունները, միջին …")
_MORE_RE = re.compile(rf"\s*\*?\s*(?:\([^)]*\)\s*)?(?:,|և)\s*(?:{_HARVEST}|{_YIELD}|միջին|համախառն)", re.I)


def _plain(text: str | None) -> str:
    """One line, words hyphenated at a line end joined."""
    return _HYPHEN_RE.sub("", " ".join((text or "").split()))


def letters(text: str) -> str:
    return _LETTERS_RE.sub("", text.lower())


def by_marz(row_labels: str | None) -> bool:
    """The rows of a table are the marzes, or a part of them at least."""
    return len(set(MARZ_RE.findall(row_labels or ""))) >= 3


def _measures(text: str, m: re.Match) -> str:
    return "all" if _MORE_RE.match(text, m.end()) else str(m.lastgroup)


@dataclass(frozen=True)
class Subject:
    """What a table is about: the crop and "area", "harvest", "yield", "all" (several of them) or
    "" (a subheading that names the crop only). Another table by marz has a topic ("cattle",
    "wages") in place of the crop: an issue may have several tables of one topic."""

    crop: str
    measures: str
    title: str  # the heading, without its number
    topic: bool = False

    @property
    def key(self) -> str:
        return f"{self.crop}|{self.measures}"


class FspHeadings:
    """Headings of ``fsp``: "Աղյուսակ 3.4. Կարտոֆիլի ցանքատարածություններ, միջին բերքատվություն և
    համախառն բերք, ըստ մարզերի". The grain and the leguminous crops are one table, named "Հացահատիկի",
    "Հացահատիկային մշակաբույսերի" before 2007. The other tables by marz (livestock, wages, poverty,
    …) have a topic: their rows and columns are alike too, and a Word issue keeps only the last line
    of a heading, often the English one."""

    start = re.compile(r"[Աա]?ղյուսակ\s*\d+\s*\.\s*\d+\s*\.?")
    in_cell = re.compile(r"^\s*(?:\d+\s+)?Աղյուսակ\s*\d+\s*\.\s*\d+")
    number_alone = re.compile(r"(?:\d+\s+)?Աղյուսակ\s*\d+\s*\.\s*\d+\s*\.?")
    _CROPS = (("grain", r"Հացահատիկ[ա-և]*(?:\s+և\s+հատիկաընդեղենային)?"), ("wheat", r"Ցորենի"),
              ("potatoes", r"Կարտոֆիլի"), ("vegetables", r"Բանջարանոցային|Բանջարեղենի"), ("melons", r"Բոստանային"),
              ("fruit", r"Պտղի\s+և\s+հատապտղի"), ("grapes", r"Խաղողի"))
    _CROP_RE = re.compile("(?:" + "|".join(f"(?P<{code}>{rx})" for code, rx in _CROPS) + r")(?:\s+մշակաբույսերի)?\s+"
                          rf"(?={_AREA}|{_HARVEST}|{_YIELD})")

    _TOPICS = (("cattle", r"Խոշոր\s+եղջ[ա-և]+\s+անասունների\s+գլխաքանակ|Number of cattles?"),
               ("cows", r"Կովերի\s+գլխաքանակ|Number of cows"),
               ("pigs", r"Խոզերի\s+գլխաքանակ|Number of pigs"),
               ("sheep", r"Ոչխարների\s+և\s+այծերի\s+գլխաքանակ|Number of sheep"),
               ("poultry", r"Թռչ[ա-և]+\s+գլխաքանակ|Number of poultry"),
               ("livestock_products", r"Կենդանական\s+ծագման\s+գյուղատնտեսական\s+մթերքի\s+արտադրություն"
                                      r"|Livestock production by"),
               ("wages", r"(?:Միջին\s+(?:ամսական\s+)?)?անվանական\s+աշխատավարձ|nominal wages"),
               ("registered_unemployment", r"Պաշտոնապես\s+գրանցված\s+գործազրկության\s+մակարդակ"
                                           r"|Officially registered unemployment rate"),
               ("unemployment", r"Գործազրկության\s+մակարդակ|Unemployment rate"),
               ("participation", r"մասնակցության\s+մակարդակ|Participation rates? of population"),
               ("population", r"Բնակչության\s+թվաքանակ|սեռատարիքային\s+կազմի|Number of population|sex and age composition"),
               ("poverty", r"Աղքատության\s+(?:և\s+չքավորության\s+)?մակարդակ|Poverty incidence"),
               ("food_spending", r"Սննդամթերքի\s+(?:\([^)]*\)\s+)?վրա\s+կատարված\s+ծախսեր|expenditures of the household on food"),
               ("consumer_spending", r"Սպառողական\s+ծախսեր|Per capita consumer expenditures"),
               ("dietary_energy", r"Սպառված\s+սննդամթերքի\s+էներգետիկ|Consumed food dietary energy"),
               ("locusts", r"Մորեխների\s+առկայություն|Availability of locusts"),
               ("rodents", r"Մկնանման\s+կրծողների\s+բների\s+քանակ|Number of rodents"),
               ("infected_areas", r"Մորեխներ(?:ի|ով)\s+և\s+մկնանման\s+կրծողներ(?:ի|ով)|Mass reproduction and occurrence"))
    STOCKS = frozenset(("cattle", "cows", "pigs", "sheep", "poultry"))  # as of 1 January
    _TOPIC_RE = re.compile("|".join(f"(?P<{code}>{rx})" for code, rx in _TOPICS), re.I)
    # all that is left of the heading of the consumer expenditures; that of the food names it
    _CUT_RE = re.compile(r"(?P<consumer_spending>types of settlement and vulnerable groups \(monthly average\))", re.I)
    # the year of the data stays in the title: "…, 2008թ."
    _TOPIC_END_RE = re.compile(r"\*|[A-Za-z]{2}|\d{4}(?!\d|\s*[-–թ])|\d{5}")
    _CONTINUED_RE = re.compile(r"ղյուսակ\s*(\d+)\s*\.\s*(\d+)[\s.–-]*ի?\s*շարունակություն|Table\s*(\d+)\s*\.\s*(\d+)[\s.]*continuation", re.I)
    _NUMBERED_RE = re.compile(r"ղյուսակ\s*(\d+)\s*\.\s*(\d+)\s*\.?\s*(?:Table\s*\d+\s*\.\s*\d+\s*\.?\s*)?(?=[Ա-Ֆ][ա-և])")
    # the table of the livestock production has a block of marzes for every product, under a row such
    # as "Կաթ (հազ. տոննա)"; it goes on to the next page in the middle of any of them
    _PRODUCT_RE = re.compile(r"\s*(?:(?P<livestock_sold>Իրացվել\s+է\s)|(?P<milk>Կաթ\s*\()|(?P<eggs>Ձու\s*\()|(?P<wool>Բուրդ\s*\())")

    @classmethod
    def continued(cls, text: str | None) -> str | None:
        """The number of the table that goes on here: "Աղյուսակ 3.9.-ի շարունակություն" -> "3.9"."""
        m = cls._CONTINUED_RE.search(_plain(text))
        return ".".join(x for x in m.groups() if x) if m else None

    @classmethod
    def numbered(cls, text: str) -> dict[str, str]:
        """The headings of the tables in a text by their numbers; a reference to a table ("(Աղյուսակ 3.9):
        …") is not one."""
        out: dict[str, str] = {}
        text = _plain(text)
        for m in cls._NUMBERED_RE.finditer(text):
            rest = re.split(r"[Աա]?ղյուսակ\s*\d", text[m.end():m.end() + 300])[0]
            end = cls._TOPIC_END_RE.search(rest)
            out.setdefault(f"{m.group(1)}.{m.group(2)}", rest[:end.start() if end else None].strip(" ,"))
        return out

    @classmethod
    def topic_of(cls, heading: str) -> Subject:
        """The topic of a heading without its number: one of those above or the words themselves."""
        m = cls._TOPIC_RE.match(heading)
        return cls._topic(heading, m) if m else Subject(letters(heading)[:80], "", heading, topic=True)

    @classmethod
    def product(cls, text: str | None) -> Subject | None:
        m = cls._PRODUCT_RE.match(text or "")
        return Subject(str(m.lastgroup), "", _plain(text), topic=True) if m else None

    @classmethod
    def subject(cls, text: str | None) -> Subject | None:
        """The subject of the first heading of a crop table in ``text``, or the last topic there (a
        caption may begin with the notes of the table before)."""
        text = _plain(text)
        crop = cls._CROP_RE.search(text)
        if crop is None:
            topics = list(cls._TOPIC_RE.finditer(text)) or list(cls._CUT_RE.finditer(text))
            return cls._topic(text, topics[-1]) if topics else None
        m = _MEASURE_RE.match(text, crop.end())
        end = re.compile(r"[*\d(]|[A-Za-z]{2}|Ցանքատարած|Տարածություն").search(text, m.end())
        return Subject(str(crop.lastgroup), _measures(text, m),
                       text[crop.start():end.start() if end else None].strip(" ,"))

    @classmethod
    def of_section(cls, text: str) -> Subject | None:
        """The subject of a part of a page or of a row of a grid, which begins with its heading: a topic
        named further down is the one of the comment."""
        flat = _plain(text)
        topic = cls._TOPIC_RE.match(flat, cls._heading_start(flat))
        return cls._topic(flat, topic) if topic else (s if (s := cls.subject(flat)) and not s.topic else None)

    @classmethod
    def _heading_start(cls, text: str) -> int:
        """Where the words of the heading begin: after its Armenian and English numbers."""
        m = re.match(r"(?:\d+\s+)?[Աա]?ղյուսակ\s*\d+\s*\.\s*\d+\s*\.?\s*(?:Table\s*\d+\s*\.\s*\d+\s*\.?\s*)?", text)
        return m.end() if m else 0

    @classmethod
    def _topic(cls, text: str, m: re.Match) -> Subject:
        end = cls._TOPIC_END_RE.search(text, m.end())
        title = text[m.start():end.start() if end else None].strip(" ,")
        return Subject(str(m.lastgroup), "", title, topic=True)

    @staticmethod
    def without_heading(t: dict) -> bool:
        """The table has the rows and columns of the crop tables."""
        return bool(re.search(r"բերքատվ", t["header_text"] or "", re.I) and MARZ_RE.search(t["row_labels"] or ""))


class CropHarvestHeadings:
    """Headings of ``crop_harvest``: numbered, "5. Կարտոֆիլի ցանքային տարածությունները, համախառն բերքը և
    միջին բերքատվությունը, …" with the subheadings "3.2.1 Աշնանացան ցորեն", "6.7 Գազար". Numbers change
    between issues (3.3.3 is oats in 2016, spring rye in 2017), the words do not, but for a few
    (:attr:`_SAME`)."""

    # a heading begins with a capital, or names a part of the one before ("6.1.1 որից՝ ծաղկակաղամբ")
    _NUMBER = (r"(?:\d{1,2}(?:\s?\.\s?\d{1,2})+[ \t]*\.?|\d{1,2}[ \t]*\.)[ \t]*"
               r"(?=[Ա-Ֆ]|այդ\s+թվում|որից)")
    start = re.compile(r"(?m)^[ \t]*" + _NUMBER)
    in_cell = re.compile(r"^\s*" + _NUMBER)
    number_alone = re.compile(r"(?!)")  # always with the words
    _INLINE_RE = re.compile(r"(?<![\d.,])" + _NUMBER)
    _END_RE = re.compile(r"\n\s*\n|Մարզեր|[A-Za-z]{2}|\d|,?\s*ընդամենը|,?\s*ըստ\s+մարզ")
    _SAME = tuple((letters(a), letters(b)) for a, b in (
        ("Կաղամբ բոլոր տեսակի", "Կաղամբ"),
        ("Սեղանի գազար", "Գազար"),
        ("Գլուխ սոխ", "Սոխ"),
        ("Լոբի հատիկի համար", "Լոբի"),
        ("Եգիպտացորեն լրիվ հասունացման հատիկի համար", "Եգիպտացորեն լրիվ հասունացած հատիկի համար"),
        ("Միամյա և երկամյա բանջարանոցային մշակաբույսերի սերմադաշտեր", "Սերմադաշտեր"),
        ("Բազմամյա անծածկույթ խոտերի ընթացիկ տարվա ցանք", "Բազմամյա խոտերի ընթացիկ տարվա ցանք"),
        ("Պտղատու այգիների, հատապտղանոցների և խաղողանոցների", "Պտղատու այգիների, հատապտղանոցների և խաղողի այգիների"),
        ("Կատարվել է ենթացանք, որից բազմամյա խոտերի", "Բացի այդ բազմամյա խոտերի ենթացանք"),
    ))

    @classmethod
    def subject(cls, text: str | None) -> Subject | None:
        """The subject of the last numbered heading of ``text`` (a caption may begin with the
        footnotes of the table before)."""
        starts = list(cls._INLINE_RE.finditer(text or ""))
        return cls.named((text or "")[starts[-1].end():]) if starts else None

    @classmethod
    def of_section(cls, text: str) -> Subject | None:
        """The subject of a part of a page or of a row of a grid, which begins with its heading."""
        m = cls.in_cell.match(text)
        return cls.named(text[m.end():]) if m else None

    @classmethod
    def named(cls, text: str) -> Subject | None:
        """The subject named by a heading without its number."""
        text = _HYPHEN_RE.sub("", re.sub(r"\([^)]*\)|\*", " ", text))
        m = _MEASURE_RE.search(text)
        end = cls._END_RE.search(text)
        if m and (end is None or m.start() < end.start()):
            words, measures = text[:m.start()], _measures(text, m)
        else:
            words, measures = text[:end.start()] if end else text, ""
        # "Գազար" or "Կաղամբ բոլոր տեսակի" and below it the column "Ցանքային տարածությունը"
        if measures and (not words.rstrip(" ,\n").endswith("ի") or text[m.start()].isupper()):
            words, measures = words.rstrip(), ""
        crop = letters(re.sub(r"^\s*(?:այդ\s+թվում|որից)", "", words))
        if not crop:
            return None
        title = words if not measures else re.split(r"[A-Za-z]{2}|\d|Մարզեր", text)[0]
        return Subject(dict(cls._SAME).get(crop, crop), measures, " ".join(title.split()).strip(" ,"))

    @staticmethod
    def without_heading(t: dict) -> bool:
        return bool(MARZ_RE.search(t["row_labels"] or ""))


# ------------------------------------------------------------------ the page of a PDF

def numbers_of(texts) -> Counter:
    """The numbers of two digits and more among the words of ``texts``."""
    return Counter(w for x in texts for w in (x or "").split() if sum(ch.isdigit() for ch in w) >= 2)


def page_sections(text: str, headings) -> list[tuple[str | None, Counter]]:
    """(text from the heading on, numbers) of the parts of a page: what stands before the first
    heading (without a text of its own: the end of the table of the page before) and each heading
    with what follows it."""
    cuts = [m.start() for m in headings.start.finditer(text)] + [len(text)]
    parts: list[tuple[str | None, Counter]] = [(None, numbers_of([text[:cuts[0]]]))]
    for a, b in pairwise(cuts):
        parts.append((text[a:b], numbers_of([text[a:b]])))
    return parts


def find_section(numbers: Counter, parts: list[tuple[str | None, Counter]]) -> int | None:
    """Index of the part of a page that holds the numbers of a table: at least four fifths of them,
    and clearly more than any other part. ``None``: the page does not tell."""
    n = sum(numbers.values())
    if n < 2:
        return None
    shares = sorted(((sum((numbers & part).values()) / n, -i) for i, (_, part) in enumerate(parts)), reverse=True)
    best, i = shares[0]
    if best < 0.8 or (len(shares) > 1 and shares[1][0] > best - 0.2):
        return None
    return -i


def under_two_headings(numbers: Counter, parts: list[tuple[str | None, Counter]]) -> bool:
    """The numbers of a grid come from two parts of the page: it holds two tables."""
    n = sum(numbers.values())
    if n < 20:
        return False
    counts = sorted((part for _, part in parts), key=lambda part: -sum((numbers & part).values()))[:2]
    own = [sum((numbers & a - b).values()) / n for a, b in (counts, counts[::-1])] if len(counts) == 2 else [0.0]
    return min(own) >= 0.2 and sum(own) >= 0.8


# ------------------------------------------------------------------ headings inside a grid

def heading_rows(cells: list[dict], headings) -> list[tuple[int, int, str]]:
    """(first row, last row, heading) of the table headings among the rows of a grid. A heading is
    alone in its row, or beside the page number; its number may stand apart from the words:
    "26 | Աղյուսակ | 3.5" and "Բոստանային մշակաբույսերի ցանքատարածությունները, …" in the next row."""
    rows: dict[int, list[dict]] = {}
    for c in sorted(cells, key=lambda c: c["col"]):
        if (c["text"] or "").strip():
            rows.setdefault(c["row"], []).append(c)
    out = []
    for r in sorted(rows):
        number = " ".join(c["text"].strip() for c in rows[r])
        words = rows.get(r + 1, [])
        if headings.number_alone.fullmatch(number) and len(words) == 1 and words[0]["number"] is None:
            out.append((r, r + 1, f"{number} {words[0]['text']}"))
            continue
        texts = [c for c in rows[r] if c["number"] is None]
        if len(texts) == 1 and len(rows[r]) <= 2 and headings.in_cell.match(texts[0]["text"]):
            out.append((r, r, texts[0]["text"]))
    return out


_YEAR = r"(?:19|20)\d\d"
_YEAR_NOTE_RE = re.compile(rf"({_YEAR})\d")  # a year with the number of a footnote: "20061"
_TWO_YEARS_RE = re.compile(rf"{_YEAR}(?:\s+{_YEAR})+")  # the last two columns in one cell


def _is_numbering(row: list[Cell]) -> bool:
    """The row of column numbers ("1 | 2 | 3 | 4 | 6": a number may be missing)."""
    numbers = [c.number for c in sorted(row, key=lambda c: c.col) if c.number is not None]
    return (len(numbers) >= 2 and numbers[0] == 1 and all(b - a in (1, 2) for a, b in pairwise(numbers))
            and not any(len(c.text.strip()) > 1 for c in row if c.number is None))


def _repair_years(row: list[Cell]) -> set[int]:
    """Reads the one cell of a row of years that is not a year; the columns of two years in one
    cell: their values are two numbers run together."""
    numbers = [c for c in row if c.number is not None]
    odd = [c for c in numbers if not is_year_like(c.number)]
    if len(odd) != 1 or len(numbers) < 3:
        return set()
    text = odd[0].text.strip()
    if m := _YEAR_NOTE_RE.fullmatch(text):
        odd[0].text, odd[0].number = m.group(1), float(m.group(1))
    elif _TWO_YEARS_RE.fullmatch(text):
        odd[0].number = None
        return {odd[0].col}
    return set()


def block(source: str, cells: list[dict], first: int, last: int) -> Normalised:
    """The rows ``first``..``last`` - 1 of a grid read as a table of its own; the observations
    keep their rows in the grid. The row of column numbers and the columns of two years are left out."""
    rows: dict[int, list[Cell]] = {}
    for c in cells:
        if first <= c["row"] < last:
            rows.setdefault(c["row"] - first, []).append(Cell(
                row=c["row"] - first, col=c["col"], text=c["text"] or "", number=c["number"],
                row_span=min(c["row_span"] or 1, last - c["row"]), col_span=c["col_span"] or 1,
                is_piece=c.get("is_piece", False)))
    grid = Grid(source=source)
    glued: set[int] = set()
    for row in rows.values():
        if not _is_numbering(row):
            glued |= _repair_years(row)
            grid.cells += row
    n = normalise(grid)
    n.observations = [{**o, "row": o["row"] + first} for o in n.observations if o["col"] not in glued]
    return n


def complete_measures(labels: dict[int, str | None]) -> dict[int, str]:
    """Labels of the columns that lack the measure, or a part of its name.

    The years repeat under "area", "yield" and "harvest"; the frame of a PDF may put the name of the
    measure above some of its years only ("2000 | Բերքատվությունը, 2001 | … | 2004") or cut it into
    words ("Համախառն | բերքը | (ց)"). The columns of one run of years have one measure."""
    runs: list[list[tuple[int, int, str]]] = []  # (column, year, label without the year)
    for col in sorted(labels):
        m = re.search(rf"(?:^|\|)\s*({_YEAR})\D*$", labels[col] or "")
        if m is None:
            return {}
        year, words = int(m.group(1)), labels[col][:m.start()].strip(" |")
        if not runs or year <= runs[-1][-1][1]:
            runs.append([])
        runs[-1].append((col, year, words))
    out = {}
    for run in runs if len(runs) > 1 else []:
        parts = list(dict.fromkeys(words for *_, words in run if words))
        name = " ".join(parts)
        if (len(parts) > 1 or any(not words for *_, words in run)) and len(_MEASURE_RE.findall(name)) == 1:
            out |= {col: f"{name} | {year}" for col, year, _ in run}
    return out
