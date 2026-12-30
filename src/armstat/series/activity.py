"""Series databases by type of economic activity (NACE Rev. 2 sections).

Three annual collections give enterprises and labour by section; every builder here reads selected
tables of one of them into the dimension ``nace`` (a section letter, ``S95`` / ``S96`` or ``total``):

* :class:`SBSBuilder` (``sbs``) - structural business statistics: enterprises, labour, purchases,
  stocks, turnover and value added, investments;
* :class:`SMEBuilder` (``sme``) - small and medium entrepreneurship: enterprises, turnover,
  employees, wages and value added by size class, business demography, assessed taxes;
* :class:`LabourMarketBuilder` (``labour_market``) - labour market handbook: employed persons and
  weekly hours of the labour force survey, labour cost, vocational training, working conditions; and
  the employed in tourism, a grouping of NACE classes with a dimension of its own (``tourism``).

How a table is read:

* a table is recognised by the labels of its rows and columns and by the subject of its caption,
  never by its number: numbers change between issues, and in the Word files captions slip to the
  next table (:meth:`SMEBuilder.assign_captions`);
* cells come from the anchor cells of the staging layer, so a merged cell gives one value;
* in Word tables the k-th value of a row belongs to the k-th column of the header (grid columns
  shift by a merged cell from row to row), in Excel sheets the position decides;
* the year is the one of the heading or of the column, never the year of publication: a table
  without a year is skipped and counted;
* the same table is published in Armenian and in English, and since 2024 as Word and as Excel: the
  best source gives the value (Excel before Word, Armenian before English), the others are compared
  with it and disagreements are counted (``conflicts.*``).

``-`` in the publications means that the phenomenon is absent: it is stored as 0 for counts and
amounts (``value_text`` keeps the dash) and skipped for averages. ``...`` and ``X`` are skipped.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date

from ..extract.numbers import holds_several_numbers
from .build import Context, Dimension, Indicator, Obs, SeriesBuilder

log = logging.getLogger(__name__)

# ----------------------------------------------------------------------------- economic activities

#: code: (English, Armenian, Russian name, pattern of the label without its letter)
SECTIONS: dict[str, tuple[str, str, str, str]] = {
    "A": ("Agriculture, forestry and fishing", "Գյուղատնտեսություն, անտառային տնտեսություն և ձկնորսություն",
          "Сельское, лесное и рыбное хозяйство", r"agricult|գյուղատնտես"),
    "B": ("Mining and quarrying", "Հանքագործական արդյունաբերություն և բացահանքերի շահագործում",
          "Добыча полезных ископаемых и разработка карьеров", r"mining|հանքագործ"),
    "C": ("Manufacturing", "Մշակող արդյունաբերություն", "Обрабатывающая промышленность", r"manufactur|մշակող"),
    "D": ("Electricity, gas, steam and air conditioning supply",
          "Էլեկտրականության, գազի, գոլորշու և լավորակ օդի մատակարարում",
          "Снабжение электроэнергией, газом, паром и кондиционированным воздухом", r"electric|էլեկտրական"),
    "E": ("Water supply; sewerage, waste management and remediation activities",
          "Ջրամատակարարում, կոյուղի, թափոնների կառավարում և վերամշակում",
          "Водоснабжение, канализация, управление отходами", r"water supply|ջրամատակարար"),
    "F": ("Construction", "Շինարարություն", "Строительство", r"construction|շինարար"),
    "G": ("Wholesale and retail trade; repair of motor vehicles and motorcycles",
          "Մեծածախ և մանրածախ առևտուր. ավտոմեքենաների և մոտոցիկլների նորոգում",
          "Оптовая и розничная торговля; ремонт автомобилей и мотоциклов", r"wholesale|մեծածախ"),
    "H": ("Transportation and storage", "Փոխադրումներ և պահեստային տնտեսություն",
          "Транспорт и складское хозяйство", r"transport|փոխադրում"),
    "I": ("Accommodation and food service activities", "Կացության և հանրային սննդի կազմակերպում",
          "Размещение и общественное питание", r"accommodation|կացության"),
    "J": ("Information and communication", "Տեղեկատվություն և կապ", "Информация и связь",
          r"information and|տեղեկատվ"),
    "K": ("Financial and insurance activities", "Ֆինանսական և ապահովագրական գործունեություն",
          "Финансовая и страховая деятельность", r"financial and|ֆինանսական"),
    "L": ("Real estate activities", "Անշարժ գույքի հետ կապված գործունեություն",
          "Операции с недвижимым имуществом", r"real estate|անշարժ"),
    "M": ("Professional, scientific and technical activities",
          "Մասնագիտական, գիտական և տեխնիկական գործունեություն",
          "Профессиональная, научная и техническая деятельность", r"professional,? scientific|մասնագիտական,? ?գիտ"),
    "N": ("Administrative and support service activities", "Վարչարարական և օժանդակ գործունեություն",
          "Административная и вспомогательная деятельность", r"administrative and|վարչարարական"),
    "O": ("Public administration and defence; compulsory social security",
          "Պետական կառավարում և պաշտպանություն. պարտադիր սոցիալական ապահովություն",
          "Государственное управление и оборона; обязательное социальное обеспечение",
          r"public administration|պետական կառավարում"),
    "P": ("Education", "Կրթություն", "Образование", r"education|կրթություն"),
    "Q": ("Human health and social work activities", "Առողջապահություն և բնակչության սոցիալական սպասարկում",
          "Здравоохранение и социальное обслуживание населения", r"human health|առողջապահ"),
    "R": ("Arts, entertainment and recreation", "Մշակույթ, զվարճություններ և հանգիստ",
          "Искусство, развлечения и отдых", r"arts,? entertain|մշակույթ,? ?զվարճ"),
    "S": ("Other service activities", "Սպասարկման այլ ծառայություններ", "Прочие виды услуг",
          r"other service|սպասարկման այլ"),
    "T": ("Activities of households as employers", "Տնային տնտեսությունների գործունեություն՝ որպես գործատու",
          "Деятельность домашних хозяйств как работодателей",
          r"activities of households|տնային տնտեսությունների|տտ գործունեություն"),
    "U": ("Activities of extraterritorial organisations and bodies",
          "Արտատարածքային կազմակերպությունների և մարմինների գործունեություն",
          "Деятельность экстерриториальных организаций",
          r"activities of extraterritorial|օտարերկրյա կազմակերպ|արտատարածքային"),
}
SUBSECTIONS: dict[str, tuple[str, str, str]] = {
    "S95": ("Repair of computers and personal and household goods",
            "Համակարգիչների, անձնական օգտագործման և կենցաղային արտադրատեսակների նորոգում",
            "Ремонт компьютеров, предметов личного пользования и бытовых товаров"),
    "S96": ("Other personal service activities", "Այլ անհատական ծառայությունների մատուցում",
            "Прочие индивидуальные услуги"),
}
#: groups of sections used by the survey of training: code -> (parent sections, English, Armenian, Russian)
GROUPS: dict[str, tuple[str, str, str]] = {
    "B-E": ("Industry (B-E)", "Արդյունաբերություն (B-E)", "Промышленность (B–E)"),
    "HJ": ("Transportation and storage, information and communication (H, J)",
           "Փոխադրումներ և պահեստային տնտեսություն, տեղեկատվություն և կապ (H, J)",
           "Транспорт и складское хозяйство, информация и связь (H, J)"),
    "K-N": ("Financial, real estate, professional and administrative activities (K-N)",
            "Ֆինանսական, անշարժ գույքի, մասնագիտական և վարչարարական գործունեություն (K-N)",
            "Финансы, недвижимость, профессиональная и административная деятельность (K–N)"),
    "O-Q": ("Public administration, education, health (O-Q)",
            "Պետական կառավարում, կրթություն, առողջապահություն (O-Q)",
            "Государственное управление, образование, здравоохранение (O–Q)"),
    "AGIRS": ("Other sections (A, G, I, R, S)", "Այլ բաժիններ (A, G, I, R, S)", "Прочие секции (A, G, I, R, S)"),
}
#: parts of sections that the statistics of working conditions covers: code -> (section, names, pattern
#: of the row label: in one sheet the code of O stands at a row of J)
PARTS: dict[str, tuple[str, str, str, str, str]] = {
    "J58_59_61": ("J", "Publishing, film, television and sound recording, telecommunications (58, 59, 61)",
                  "Հրատարակչական գործ, կինո- և տեսաֆիլմերի արտադրություն, հեռահաղորդակցություն (58, 59, 61)",
                  "Издательское дело, производство фильмов, телекоммуникации (58, 59, 61)",
                  r"information and|հրատարակչական գործ,"),
    "O84.24_84.25": ("O", "Public order and safety, fire service activities (84.24, 84.25)",
                  "Հասարակական կարգի և անվտանգության ապահովում, արտակարգ իրավիճակներ (84.24, 84.25)",
                  "Охрана общественного порядка, деятельность в чрезвычайных ситуациях (84.24, 84.25)",
                  r"public administration|հասարակական կարգի"),
    "R91": ("R", "Libraries, archives, museums and other cultural activities (91)",
            "Գրադարանների, արխիվների, թանգարանների և այլ մշակութային գործունեություն (91)",
            "Библиотеки, архивы, музеи и прочая деятельность в области культуры (91)",
            r"arts|գրադարան|մշակույթ"),
}
_SECTION_RE = {code: re.compile(rf"^(?:{names[3]})", re.I) for code, names in SECTIONS.items()}
_TOTAL_RE = re.compile(r"^(?:total|ընդամենը|միջին ժամեր|average hours|mean hours)(?![a-zա-և])", re.I)
_LETTER_RE = re.compile(r"^([A-U])(?=$|[\s.,(\[\-–])")
_ALL_RE = re.compile(r"^A\s*[-–]\s*[SU]$")
_DIVISION_RE = re.compile(r"\bS[\s.\-–]*(9[56])(?!\d)")
#: "B - E", "H , J", "A,G,I,R,S": several sections in one row
_GROUP_RE = re.compile(r"^[A-U]\s*[-–,]\s*[A-U](?![a-z])")

NACE_DIM = Dimension("nace", "Economic activity (NACE Rev. 2 section)",
                     "Տնտեսական գործունեության տեսակ (ՏԳՏԴ 2-րդ խմբ.)", "Вид экономической деятельности (ВЭД, ред. 2)")


def norm(text: str | None) -> str:
    """One line of text with the words that a narrow column has hyphenated joined again
    ("պաշտպանու- թյանն", "expendi- tures")."""
    t = unicodedata.normalize("NFC", text or "").replace("\xad", "-")
    t = re.sub(r"(?<=[Ա-Ֆա-և])-\s*(?=[ա-և])", "", " ".join(t.split()))
    return re.sub(r"(?<=[a-z])-\s+(?=[a-z])", "", t)


def section_of(cells: Iterable[str]) -> str | None:
    """NACE section of a row from its label cells (code column, Armenian and English names):
    a section letter, ``S95`` / ``S96``, ``total`` or None."""
    texts = [t for t in (norm(c) for c in cells) if t]
    for t in texts:  # "S. Other service activities, division S96" and "S95- Repair of computers"
        m = _DIVISION_RE.search(t)
        if m:
            return f"S{m.group(1)}"
    for t in texts:
        if _ALL_RE.match(t) or _TOTAL_RE.match(t):
            return "total"
        if _GROUP_RE.match(t):
            return None
        m = _LETTER_RE.match(t)
        if m:
            return m.group(1)
        for code, rx in _SECTION_RE.items():
            if rx.match(t):
                return code
    return None


# ------------------------------------------------------------------------------------------ cells

VALUE, NIL, NA = "value", "nil", "na"
_MARKS = str.maketrans("", "", "\uf0b1\uf0b2\uf0b3\uf031\uf032¹²³⁴⁵⁶⁷⁸⁹*◊")
_NUMBER_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


def parse_value(text: str | None) -> tuple[str, float | None] | None:
    """(kind, number) of a value cell, None for text. Footnote marks (also as private-use glyphs of
    a symbol font, ``305 195.9\\uf0b2``) and blanks inside the number are dropped; ``-`` is NIL (the
    phenomenon is absent), ``...`` and ``X`` are NA."""
    t = "".join((text or "").translate(_MARKS).split())
    if not t:
        return None
    if re.fullmatch(r"[-–—_]+", t):
        return NIL, None
    if re.fullmatch(r"[.…]+|[xXхХ]", t):
        return NA, None
    t = t.replace("–", "-")
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", t) and " " not in (text or "").strip():
        t = t.replace(",", "")  # "1,049" persons; a decimal comma has one or two digits after it
    else:
        t = t.replace(",", ".", 1)
    return (VALUE, float(t)) if _NUMBER_RE.match(t) else None


@dataclass(frozen=True)
class Cell:
    row: int
    col: int
    text: str
    number: float | None = None
    row_span: int = 1
    col_span: int = 1

    @property
    def last_col(self) -> int:
        return self.col + self.col_span - 1

    def value(self, excel: bool) -> tuple[str, float | None] | None:
        if excel and self.number is not None:
            return VALUE, round(self.number, 9)  # stored as a number: no text to parse
        return parse_value(self.text)


@dataclass
class Row:
    """A row of a table split into its label cells (before and after the values) and its values."""

    row: int
    labels: list[Cell] = field(default_factory=list)
    values: list[Cell] = field(default_factory=list)


class Grid:
    """Anchor cells of a table (or of a range of its columns)."""

    def __init__(self, cells: Iterable[Cell], excel: bool = False) -> None:
        self.excel = excel
        self.rows: dict[int, list[Cell]] = defaultdict(list)
        for c in sorted(cells, key=lambda c: (c.row, c.col)):
            if (c.text or "").strip() or c.number is not None:
                self.rows[c.row].append(c)

    @classmethod
    def from_staging(cls, cells: Iterable[dict], excel: bool = False) -> Grid:
        return cls((Cell(c["row"], c["col"], c["text"] or "", c["number"], c["row_span"] or 1, c["col_span"] or 1)
                    for c in cells), excel)

    @property
    def width(self) -> int:
        cells = [c for row in self.rows.values() for c in row]
        return 1 + max(c.last_col for c in cells) - min(c.col for c in cells) if cells else 0

    def columns(self, first: int, last: int) -> Grid:
        return Grid((c for cells in self.rows.values() for c in cells if first <= c.col <= last), self.excel)

    def blocks(self) -> list[tuple[int, int]]:
        """Ranges of columns separated by empty columns (blocks side by side on an Excel sheet)."""
        used: set[int] = set()
        for cells in self.rows.values():
            for c in cells:
                used.update(range(c.col, c.last_col + 1) if c.col_span <= 12 and not self._is_note(c) else ())
        out: list[tuple[int, int]] = []
        for col in sorted(used):
            if out and col == out[-1][1] + 1:
                out[-1] = (out[-1][0], col)
            else:
                out.append((col, col))
        return out

    @staticmethod
    def _is_note(c: Cell) -> bool:
        return c.col_span > 1 and len(c.text) > 60

    def row(self, r: int) -> Row:
        """Label cells, then values up to the next text (the English label on the right)."""
        out = Row(r)
        for c in self.rows.get(r, ()):
            if c.value(self.excel) is not None and (out.labels or c.col > 0) and not self._trailing(out):
                out.values.append(c)
            else:
                out.labels.append(c)
        return out

    def value_rows(self) -> list[int]:
        """Rows with values; the years of a header ("2021 | 2022 | 2021 | 2022") are not values."""
        out = []
        for r in sorted(self.rows):
            values = self.row(r).values
            if values and not all(re.fullmatch(r"20[0-4]\d", c.text.strip()) for c in values):
                out.append(r)
        return out

    @staticmethod
    def _trailing(row: Row) -> bool:
        return bool(row.values) and any(c.col > row.values[-1].col for c in row.labels)

    def data_rows(self) -> Iterator[tuple[Row, str]]:
        """Rows with values and a NACE section (or total)."""
        for r in sorted(self.rows):
            row = self.row(r)
            if row.values:
                code = section_of(c.text for c in row.labels)
                if code:
                    yield row, code


@dataclass(frozen=True)
class Leaf:
    """A column of the header: the grid columns it covers and the texts above the values."""

    first: int
    last: int
    path: tuple[str, ...]

    @property
    def text(self) -> str:
        return " | ".join(self.path)


_CAPTION_CELL_RE = re.compile(r"^(?:table|աղյուսակ|figure|գծապատկեր)\s*\d|^\d+(?:\.\d+)*\.\s*\D", re.I)


def header_leaves(cells: Iterable[Cell], grid_width: int) -> tuple[list[Leaf], list[str]]:
    """Columns of a header from its (merged) cells, and the texts that cover the whole table (unit,
    year, caption). Neighbouring grid columns under the same cells are one column."""
    common: list[str] = []
    cover: dict[int, list[Cell]] = defaultdict(list)
    for c in cells:
        text = norm(c.text)
        if not text:
            continue
        if c.col_span >= max(3, grid_width - 3) or _CAPTION_CELL_RE.match(text):
            common.append(text)
            continue
        for col in range(c.col, c.last_col + 1):
            cover[col].append(c)
    leaves: list[Leaf] = []
    prev: list[Cell] | None = None
    for col in sorted(cover):
        cs = sorted(cover[col], key=lambda c: c.row)
        if prev == cs and leaves[-1].last == col - 1:
            leaves[-1] = Leaf(leaves[-1].first, col, leaves[-1].path)
        else:
            leaves.append(Leaf(col, col, tuple(norm(c.text) for c in cs)))
        prev = cs
    return leaves, common


def align(row: Row, columns: list[tuple[Leaf, object]], excel: bool) -> list[tuple[Cell, object]] | None:
    """Values of a row with the meaning of their columns. Word: the k-th value belongs to the k-th
    column, provided the numbers of both agree (else by position); Excel: by position. None when the
    row does not fit the header."""
    if not excel and len(row.values) == len(columns):
        return [(c, key) for c, (_leaf, key) in zip(row.values, columns, strict=True)]
    out = []
    for c in row.values:
        hit = [key for leaf, key in columns if leaf.first <= c.col <= leaf.last]
        if not hit:
            if excel:
                continue  # a column of another block
            return None
        out.append((c, hit[0]))
    keys = [k for _c, k in out]
    return out if len(set(map(repr, keys))) == len(keys) else None


_YEAR_RE = re.compile(r"(?<!\d)(20[0-4]\d)(?!\d)")


def years_in(text: str) -> list[int]:
    return [int(y) for y in _YEAR_RE.findall(text)]


# ---------------------------------------------------------------------------------------- builder

@dataclass
class Candidate:
    indicator: str
    dims: dict[str, str]
    period: tuple[str, date, date]
    value: float
    table: dict
    cell: Cell
    rank: tuple

    @property
    def key(self) -> tuple:
        return self.indicator, tuple(sorted(self.dims.items())), self.period, self.table["pub_id"]


def year_period(y: int) -> tuple[str, date, date]:
    return "year", date(y, 1, 1), date(y, 12, 31)


def year_end(y: int) -> tuple[str, date, date]:
    return "date", date(y, 12, 31), date(y, 12, 31)


def _tolerance(text: str) -> float:
    """Half a unit of the last published digit: Excel cells keep more digits than Word shows."""
    m = re.search(r"[.,](\d+)\s*$", (text or "").translate(_MARKS))
    return 0.5000001 * 10 ** -(min(len(m.group(1)), 6) if m else 0)


SCRIPT_RANK = {"hy": 0, "mixed": 0, "en": 1}


class ActivityBuilder(SeriesBuilder):
    """Common part: reading grids, choosing among the editions of a table, counting."""

    #: indicators where a dash is not a zero (averages)
    averages: frozenset[str] = frozenset()

    def __init__(self) -> None:
        super().__init__()
        self.conflicts: list[tuple[Candidate, Candidate]] = []
        for code, (en, hy, ru, _rx) in SECTIONS.items():
            self.add_dim_value("nace", code, name_en=en, name_hy=hy, name_ru=ru, parent_code="total", level=1)

    def add_subsections(self, *codes: str) -> None:
        self.add_dim_value("nace", "S", note=f"No values of its own: parent of {' and '.join(codes)}.")
        for code in codes:
            en, hy, ru = SUBSECTIONS[code]
            self.add_dim_value("nace", code, name_en=en, name_hy=hy, name_ru=ru, parent_code="S", level=2)

    def add_total(self, note: str) -> None:
        self.add_dim_value("nace", "total", name_en="Total", name_hy="Ընդամենը", name_ru="Всего", note=note)
        self.dim_values["nace"]["total"].level = 0

    def drop_unused(self, dim: str, used: set[str]) -> None:
        for code in set(self.dim_values[dim]) - used:
            del self.dim_values[dim][code]

    # -- reading
    def load(self, ctx: Context) -> list[tuple[dict, Grid]]:
        """Word and Excel tables of the series with their cells, by file in the order of the file.
        PDF editions repeat the Word files and their tables are not recognised well enough."""
        tables = [t for t in ctx.tables("d.format IN ('docx', 'doc', 'xlsx', 'xls')")]
        by_table: dict[int, list[dict]] = defaultdict(list)
        for c in ctx.staging_cells(tables):
            by_table[c["table_id"]].append(c)
        out = []
        for t in sorted(tables, key=lambda t: (t["pub_id"], t["sha256"], t["table_no"])):
            t["excel"] = t["format"] in ("xlsx", "xls")
            out.append((t, Grid.from_staging(by_table[t["table_id"]], t["excel"])))
        self.count("tables_read", len(out))
        return out

    def rank(self, t: dict, priority: int = 0) -> tuple:
        return (priority, 0 if t["excel"] else 1, SCRIPT_RANK.get(t["text_script"], 2), t["sha256"], t["table_no"])

    def candidate(self, indicator: str, dims: dict[str, str], period: tuple[str, date, date], t: dict, cell: Cell,
                  priority: int = 0) -> Candidate | None:
        parsed = cell.value(t["excel"])
        if parsed is None:
            return None
        kind, value = parsed
        if kind == NA or (kind == NIL and indicator in self.averages):
            self.count("cells_not_available" if kind == NA else "cells_dash_in_averages")
            return None
        if kind == NIL:
            self.count("cells_dash_as_zero")
        return Candidate(indicator, dims, period, 0.0 if value is None else value, t, cell, self.rank(t, priority))

    def choose(self, candidates: Iterable[Candidate | None]) -> Iterator[Obs]:
        """One value per series, period and issue; the other editions of the table are compared."""
        groups: dict[tuple, list[Candidate]] = defaultdict(list)
        for c in candidates:
            if c is not None:
                groups[c.key].append(c)
        used: dict[str, set[str]] = defaultdict(set)
        for key in sorted(groups, key=repr):
            best, *others = sorted(groups[key], key=lambda c: (*c.rank, c.cell.row, c.cell.col))
            for o in others:
                self.count("values_compared")
                if abs(o.value - best.value) > max(_tolerance(o.cell.text), _tolerance(best.cell.text)):
                    self.count(f"conflicts.{best.indicator}")
                    self.conflicts.append((best, o))
            for dim, value in best.dims.items():
                used[dim].add(value)
            ptype, start, end = best.period
            t = best.table
            yield Obs(best.indicator, best.dims, ptype, start, end, best.value, t["pub_id"], t["sha256"],
                      t["sheet_name"] or str(t["table_no"]), best.cell.row, best.cell.col, best.cell.text)
        for dim, values in used.items():
            parents = {self.dim_values[dim][v].parent_code for v in values if v in self.dim_values[dim]}
            self.drop_unused(dim, values | {p for p in parents if p})
        for best, o in self.conflicts:
            log.info("%s: %s %s %s pub %s: %s (%s) <> %s (%s)", self.code, best.indicator, best.dims, best.period[2],
                     best.table["pub_id"], best.cell.text, best.table["file_name"], o.cell.text, o.table["file_name"])

    def columns(self, grid: Grid, header_rows: Iterable[int], classify: Callable[[Leaf], object],
                repair: Callable[[list[tuple[Leaf, object]]], list[tuple[Leaf, object]]] | None = None
                ) -> tuple[list[tuple[Leaf, object]], list[str]] | None:
        """Header columns with their meaning. Columns without a meaning are allowed only at the edges
        (row labels); None when one stands between the values: the table is about something else.
        ``repair`` corrects the meaning of columns from their neighbours."""
        leaves, common = header_leaves((c for r in header_rows for c in grid.rows.get(r, ())), grid.width)
        cols = [(leaf, classify(leaf)) for leaf in leaves]
        while cols and cols[0][1] is None:
            cols.pop(0)
        while cols and cols[-1][1] is None:
            cols.pop()
        cols = repair(cols) if repair else cols
        if not cols or any(key is None for _leaf, key in cols):
            return None
        if len({repr(key) for _leaf, key in cols}) != len(cols):
            return None
        return cols, common

    def section_rows(self, grid: Grid, rows: Iterable[tuple[Row, str]], columns: list[tuple[Leaf, object]]
                     ) -> Iterator[tuple[str, Cell, object]]:
        """(section, cell, meaning of the column) for the first row of every section."""
        seen: dict[str, list[str]] = {}
        for row, code in rows:
            texts = [c.text for c in row.values]
            if code in seen:
                self.count("rows_repeated" if seen[code] == texts else "rows_repeated_with_other_values")
                continue
            cells = align(row, columns, grid.excel)
            if cells is None:
                self.count("rows_not_aligned")
                continue
            seen[code] = texts
            for cell, key in cells:
                yield code, cell, key


# ---------------------------------------------------------------- structural business statistics

def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


@dataclass(frozen=True)
class Column:
    """An indicator read from the columns whose header matches ``pattern``."""

    code: str
    pattern: re.Pattern
    name_en: str
    name_hy: str
    name_ru: str
    unit: str
    description_en: str | None = None


SBS_COLUMNS = (
    Column("enterprises", _rx(r"number of economic entities"), "Number of economic entities",
           "Տնտեսավարող սուբյեկտների քանակ", "Число хозяйствующих субъектов", "units"),
    Column("employees", _rx(r"of which number of employees"), "Number of employees", "Աշխատողների թվաքանակ",
           "Число наёмных работников", "persons"),
    Column("persons_employed", _rx(r"employees and self-?\s?employed"), "Number of employees and self-employed persons",
           "Աշխատողների և ինքնազբաղվածների թվաքանակ", "Число занятых: наёмные работники и самозанятые", "persons"),
    Column("employees_fte", _rx(r"full-?\s?time equivalent"), "Number of employees in full-time equivalent units",
           "Նորմալ տևողությամբ աշխատողների թվաքանակ", "Число наёмных работников в эквиваленте полной занятости",
           "persons"),
    Column("hours_worked", _rx(r"hours worked"), "Hours worked by employees", "Աշխատողների աշխատած ժամերը",
           "Отработанные наёмными работниками часы", "hours"),
    Column("personnel_costs", _rx(r"վարձատրությանը և սոցիալական պաշտպանությանն"),
           "Wages, salaries and social security costs, total",
           "Աշխատողների վարձատրությանը և սոցիալական պաշտպանությանն ուղղված ծախսեր, ընդամենը",
           "Расходы на оплату труда и социальную защиту работников, всего", "th_amd"),
    Column("wages", _rx(r"աշխատավարձ և դրան հավասարեցված"), "Wages and salaries",
           "Աշխատավարձ և դրան հավասարեցված վճարներ", "Заработная плата и приравненные к ней выплаты", "th_amd"),
    Column("social_costs", _rx(r"social security costs"), "Social security costs of employees",
           "Աշխատողների սոցիալական պաշտպանությանն ուղղված ծախսեր", "Расходы на социальную защиту работников", "th_amd"),
    Column("purchases_resale", _rx(r"purchases of goods and services for resale"),
           "Purchases of goods and services for resale",
           "Վերավաճառքի համար ապրանքների և ծառայությունների ձեռքբերման ծախսեր",
           "Закупки товаров и услуг для перепродажи", "mln_amd"),
    Column("purchases", _rx(r"total purchases of goods"), "Total purchases of goods and services",
           "Ապրանքների և ծառայությունների ձեռքբերման ծախսեր", "Закупки товаров и услуг, всего", "mln_amd"),
    Column("purchases_rent", _rx(r"long-?\s?term rental"), "Expenses of long-term rental and operating leases",
           "Երկարաժամկետ և գործառնական վարձակալության ծախսեր", "Расходы на долгосрочную и операционную аренду",
           "mln_amd"),
    Column("purchases_energy", _rx(r"purchases of energy"), "Purchases of energy products",
           "Էներգակիրների ձեռքբերման ծախսեր", "Закупки энергоносителей", "mln_amd"),
    Column("payments_subcontractors", _rx(r"subcontractors"), "Payments to subcontractors",
           "Վճարումներ ենթակապալառուներին", "Платежи субподрядчикам", "mln_amd"),
    Column("stock_change_resale", _rx(r"change in stock of goods for resale"), "Change in stock of goods for resale",
           "Վերավաճառքի համար նախատեսված ապրանքների պաշարների փոփոխություն",
           "Изменение запасов товаров для перепродажи", "mln_amd"),
    Column("stock_change_finished", _rx(r"change in stock of finished goods"),
           "Change in stock of finished goods and work in progress",
           "Պատրաստի արտադրանքի և անավարտ արտադրության պաշարների փոփոխություն",
           "Изменение запасов готовой продукции и незавершённого производства", "mln_amd"),
    Column("stock_change", _rx(r"change in stock of goods"), "Change in stock of goods",
           "Ապրանքային պաշարների փոփոխություն", "Изменение товарных запасов", "mln_amd"),
    Column("turnover", _rx(r"turnover excluding vat"), "Turnover excluding VAT and other indirect taxes",
           "Հասույթ՝ առանց ավելացված արժեքի և այլ անուղղակի հարկերի", "Выручка без НДС и других косвенных налогов",
           "mln_amd"),
    Column("gross_margin_resale", _rx(r"gross margin on goods"), "Gross margin on goods for resale",
           "Ապրանքների վերավաճառքի համախառն հավելագին", "Валовая наценка при перепродаже товаров", "mln_amd"),
    Column("output", _rx(r"value of output"), "Value of output", "Արտադրանքի թողարկում", "Выпуск продукции", "mln_amd"),
    Column("value_added", _rx(r"value added"), "Value added", "Ավելացված արժեք", "Добавленная стоимость", "mln_amd"),
    Column("investment_intangible", _rx(r"investment in intangible"),
           "Gross investment in intangible non-current assets other than goodwill",
           "Համախառն ներդրումներ ոչ նյութական ոչ ընթացիկ ակտիվներում, բացի գուդվիլից",
           "Валовые инвестиции в нематериальные внеоборотные активы, кроме гудвила", "mln_amd"),
    Column("investment_software", _rx(r"purchased software"), "Investment in purchased software",
           "Ներդրումներ ձեռք բերված ծրագրային ապահովման համար", "Инвестиции в приобретённое программное обеспечение",
           "mln_amd"),
    Column("investment_land", _rx(r"investment in land"), "Gross investment in land", "Համախառն ներդրումներ հողի վրա",
           "Валовые инвестиции в землю", "mln_amd"),
    Column("investment_buildings", _rx(r"acquisition of existing buildings"),
           "Gross investment in the acquisition of existing buildings",
           "Համախառն ներդրումներ առկա շենքերի ձեռքբերման համար", "Валовые инвестиции в покупку существующих зданий",
           "mln_amd"),
    Column("investment_machinery", _rx(r"machinery and equipment"), "Gross investment in machinery and equipment",
           "Համախառն ներդրումներ մեքենաների և սարքավորումների վրա", "Валовые инвестиции в машины и оборудование",
           "mln_amd"),
    Column("tangible_assets_sales", _rx(r"sales proceeds of tangible"), "Sales proceeds of tangible investments",
           "Նյութական կապիտալ ակտիվների վաճառքից ստացված եկամուտներ",
           "Выручка от продажи материальных капитальных активов", "mln_amd"),
    Column("investment_tangible", _rx(r"investment in tangible"), "Gross investment in tangible non-current assets",
           "Համախառն ներդրումներ նյութական ոչ ընթացիկ ակտիվներում",
           "Валовые инвестиции в материальные внеоборотные активы", "mln_amd"),
)


class SBSBuilder(ActivityBuilder):
    """Structural business statistics (issues since 2025, data since 2023): six tables of sections
    B-N, P-R, S95 and S96. Every indicator is a column recognised by its header."""

    code = "sbs"
    dimensions = (NACE_DIM,)
    indicators = tuple(
        Indicator(c.code, c.name_en, c.name_hy, c.name_ru, unit=c.unit, measure="level", frequency="annual",
                  dimensions=("nace",), description_en=c.description_en) for c in SBS_COLUMNS)

    def __init__(self) -> None:
        super().__init__()
        self.add_total("Sections B-N, P, Q, R, S95 and S96: without agriculture (A), public administration (O) and S94.")
        self.add_subsections("S95", "S96")

    @staticmethod
    def classify(leaf: Leaf) -> str | None:
        return next((c.code for c in SBS_COLUMNS if c.pattern.search(leaf.text)), None)

    def collect(self, ctx: Context) -> Iterator[Obs]:
        yield from self.choose(self.candidates(self.load(ctx)))

    def candidates(self, tables: list[tuple[dict, Grid]]) -> Iterator[Candidate | None]:
        for t, grid in tables:
            rows = list(grid.data_rows())
            if len({code for _row, code in rows}) < 10:
                self.count("tables_not_by_activity")
                continue
            first = rows[0][0].row
            head = self.columns(grid, (r for r in grid.rows if r < first), self.classify)
            title = f"{t['title'] or ''} {t['caption'] or ''}"
            years = years_in(title)
            if head is None or not years:
                self.count("tables_without_columns" if head is None else "tables_without_year")
                continue
            self.count("tables_used")
            for code, cell, indicator in self.section_rows(grid, rows, head[0]):
                yield self.candidate(indicator, {"nace": code}, year_period(years[-1]), t, cell)


# -------------------------------------------------------------- small and medium entrepreneurship

SIZES: dict[str, tuple[str, str, str]] = {
    "total": ("All sizes", "Ընդամենը", "Все размеры"),
    "sme": ("SMEs: micro, small and medium", "ՓՄՁ՝ գերփոքր, փոքր և միջին", "МСП: микро, малые и средние"),
    "micro": ("Micro (0-9 wage-earners)", "Գերփոքր (0-9 վարձու աշխատող)", "Микро (0–9 наёмных работников)"),
    "micro_small": ("Micro and small (0-49 wage-earners)", "Գերփոքր և փոքր (0-49 վարձու աշխատող)",
                    "Микро и малые (0–49 наёмных работников)"),
    "small": ("Small (10-49 wage-earners)", "Փոքր (10-49 վարձու աշխատող)", "Малые (10–49 наёмных работников)"),
    "medium": ("Medium-sized (50-249 wage-earners)", "Միջին (50-249 վարձու աշխատող)",
               "Средние (50–249 наёмных работников)"),
    "large": ("Large (250 and more wage-earners)", "Խոշոր (250 և ավելի վարձու աշխատող)",
              "Крупные (250 и более наёмных работников)"),
    "emp_0": ("Without wage-earners", "Վարձու աշխատող չունեցողներ", "Без наёмных работников"),
    "emp_1_4": ("1-4 wage-earners", "1-4 վարձու աշխատող", "1–4 наёмных работника"),
    "emp_5_9": ("5-9 wage-earners", "5-9 վարձու աշխատող", "5–9 наёмных работников"),
    "emp_10_19": ("10-19 wage-earners", "10-19 վարձու աշխատող", "10–19 наёмных работников"),
    "emp_20plus": ("20 and more wage-earners", "20 և ավելի վարձու աշխատող", "20 и более наёмных работников"),
}
_SIZE_PARENTS = {"sme": "total", "micro": "sme", "small": "sme", "medium": "sme", "large": "total",
                 "micro_small": "sme", "emp_0": "micro", "emp_1_4": "micro", "emp_5_9": "micro",
                 "emp_10_19": "total", "emp_20plus": "total"}
_SIZE_RX: tuple[tuple[str, re.Pattern], ...] = (
    ("emp_20plus", _rx(r"(?<!\d)20\D+(?:more|ավելի)")),
    ("emp_10_19", _rx(r"(?<!\d)10\s*[-–]\s*19")),
    ("emp_5_9", _rx(r"(?<!\d)5\s*[-–]\s*9(?!\d)")),
    ("emp_1_4", _rx(r"(?<!\d)1\s*[-–]\s*4(?!\d)")),
    ("emp_0", _rx(r"with ?0|չունեցող")),
    ("micro_small", _rx(r"micro and small|գերփոքր և փոքր")),
    ("sme", _rx(r"\bsme|փմձ")),
    ("micro", _rx(r"^micro|^գերփոքր")),
    ("medium", _rx(r"^medium|^միջին")),
    ("large", _rx(r"^large|^խոշոր")),
    ("small", _rx(r"^small|^փոքր")),
)
_TOTAL_COL_RE = _rx(r"^(?:total|ընդամենը)")


def size_class(path: Iterable[str]) -> str | None:
    """Size class of a column from its header levels: "Including | Micro | Total" -> ``micro``."""
    levels = [p for p in path if parse_value(p) is None]
    if not levels:
        return None
    for code, rx in _SIZE_RX:
        if rx.search(levels[-1]):
            return code
    if not _TOTAL_COL_RE.search(levels[-1]):
        return None
    for level in reversed(levels[:-1]):
        for code in ("micro", "sme"):
            if dict(_SIZE_RX)[code].search(level):
                return code
        if _rx(r"^including|^այդ թվում").search(level):
            return None  # "including: total" of an unnamed group
    return "total"


_SIZE_SUMS = (("total", ("sme", "large")), ("total", ("micro", "small", "medium", "large")),
              ("total", ("micro_small", "medium", "large")), ("sme", ("micro", "small", "medium")),
              ("total", ("micro", "emp_10_19", "emp_20plus")), ("micro", ("emp_0", "emp_1_4", "emp_5_9")))


def size_defects(values: dict[tuple[str, str], float], averages_of_year: bool = False) -> int:
    """Number of sums that do not match in a table of (activity, size): sizes in every row, activities
    in every column. Rounding of the terms is allowed for (one decimal; whole persons for the average
    number of employees of a year)."""
    unit = 0.25 if averages_of_year else 0.06
    sizes = {size for _nace, size in values}
    sections = {nace for nace, _size in values} - {"total"}
    checks = [((nace, whole), [(nace, p) for p in parts]) for whole, parts in _SIZE_SUMS
              if {whole, *parts} <= sizes for nace in (*sections, "total")]
    checks += [(("total", size), [(nace, size) for nace in sections]) for size in sizes]
    return sum(1 for whole, parts in checks if whole in values and all(p in values for p in parts)
               and abs(values[whole] - sum(values[p] for p in parts)) > unit * (len(parts) + 1) + (1 if averages_of_year else 0))


@dataclass(frozen=True)
class Subject:
    """An indicator of the SME handbook: ``pattern`` is searched in the caption, ``unit_rx`` in the
    header or the caption (tables without it are counted)."""

    code: str
    pattern: re.Pattern
    name_en: str
    name_hy: str
    name_ru: str
    unit: str
    unit_rx: re.Pattern | None = None
    description_en: str | None = None


_MLN = _rx(r"million amd|մլն")
_TAX_NOTE = ("Taxes assessed as payable to the state budget by the economic entities that carried out "
             "economic activities in the year")
_DEMOGRAPHY = "Business demography: classes by the number of wage-earners (0, 1-4, 5-9, 10-19, 20 and more)"
SME_SUBJECTS = (
    # derived tables first: structures, shares in GDP and large groups of activities
    Subject("", _rx(r"(?:structure|share) of (?:sme|gross value)|համախառն ավելացված արժեքի (?:կառուցվածք|մասնաբաժ)|"
                    r"large(?:r)? (?:groups|sections)|խոշորացված|խոշոր (?:խմբ|բաժ)|% (?:of|to)|%-ով"), "", "", "", ""),
    Subject("tax_turnover", _rx(r"turnover tax|շրջանառության հարկ"), "Turnover tax assessed", "Շրջանառության հարկ",
            "Начисленный налог с оборота", "mln_amd", _MLN, _TAX_NOTE),
    Subject("tax_vat", _rx(r"value added tax|ավելացված արժեքի հարկ"), "Value added tax assessed",
            "Ավելացված արժեքի հարկ", "Начисленный налог на добавленную стоимость", "mln_amd", _MLN, _TAX_NOTE),
    Subject("tax_profit", _rx(r"profit tax|շահութահարկ"), "Profit tax assessed", "Շահութահարկ",
            "Начисленный налог на прибыль", "mln_amd", _MLN, _TAX_NOTE),
    Subject("tax_excise", _rx(r"excise tax|ակցիզային հարկ"), "Excise tax assessed", "Ակցիզային հարկ",
            "Начисленный акцизный налог", "mln_amd", _MLN, _TAX_NOTE),
    Subject("tax_income", _rx(r"income tax|եկամտային հարկ"), "Income tax payable as an employer",
            "Եկամտային հարկ (գործատուի կողմից վճարման ենթակա)", "Подоходный налог, уплачиваемый как работодатель",
            "mln_amd", _MLN, _TAX_NOTE),
    Subject("survived_1y", _rx(r"survived for (?:1|one) year|մեկ տարի գոյատև"), "Economic entities that survived 1 year",
            "Մեկ տարի գոյատևած տնտեսավարողների քանակ", "Хозяйствующие субъекты, прожившие один год", "units",
            None, _DEMOGRAPHY),
    Subject("survived_2y", _rx(r"survived for (?:2|two) years|երկու տարի գոյատև"),
            "Economic entities that survived 2 years", "Երկու տարի գոյատևած տնտեսավարողների քանակ",
            "Хозяйствующие субъекты, прожившие два года", "units", None, _DEMOGRAPHY),
    Subject("survived_3y", _rx(r"survived for (?:3|three) years|երեք տարի գոյատև"),
            "Economic entities that survived 3 years", "Երեք տարի գոյատևած տնտեսավարողների քանակ",
            "Хозяйствующие субъекты, прожившие три года", "units", None, _DEMOGRAPHY),
    Subject("enterprises_new", _rx(r"newly established|նոր ստեղծված"), "Newly established economic entities",
            "Նոր ստեղծված տնտեսավարողների քանակ", "Вновь созданные хозяйствующие субъекты", "units", None, _DEMOGRAPHY),
    Subject("enterprises_closed", _rx(r"terminated|liquidated|\bdead\b|դադարեցրած|լուծարված"),
            "Economic entities that terminated their activities or were liquidated",
            "Գործունեությունը դադարեցրած կամ լուծարված տնտեսավարողների քանակ",
            "Хозяйствующие субъекты, прекратившие деятельность или ликвидированные", "units", None, _DEMOGRAPHY),
    Subject("wage_average", _rx(r"average monthly nominal wages|միջին ամսական (?:անվանական )?աշխատավարձ"),
            "Average monthly nominal wages / salaries", "Միջին ամսական անվանական աշխատավարձ",
            "Средняя месячная номинальная заработная плата", "amd", _rx(r"\bamd\b|դրամ")),
    Subject("value_added", _rx(r"gross value added|համախառն ավելացված արժեք"), "Gross value added at basic prices",
            "Համախառն ավելացված արժեք՝ հիմնական գներով", "Валовая добавленная стоимость в основных ценах", "mln_amd",
            _MLN),
    Subject("employees", _rx(r"number of wage-earners|վարձու աշխատողների (?:թվաքանակ|քանակ)"),
            "Number of wage-earners (employees)", "Վարձու աշխատողների թվաքանակ", "Число наёмных работников", "persons"),
    Subject("turnover", _rx(r"turnover|շրջանառ"), "Volume (turnover) of goods produced and services delivered",
            "Արտադրված ապրանքների և մատուցված ծառայությունների ծավալ (շրջանառություն)",
            "Объём (оборот) произведённых товаров и оказанных услуг", "mln_amd", _MLN),
    Subject("enterprises", _rx(r"number of economic entities|տնտեսավարողների (?:քանակ|թիվ|թվաքանակ)"),
            "Number of economic entities", "Տնտեսավարողների քանակ", "Число хозяйствующих субъектов", "units"),
)


@dataclass(frozen=True)
class TableCaption:
    subject: Subject | None
    rows: str | None  # "nace", "marz" or None
    year: int | None


_CAPTION_RE = _rx(r"(?:table|աղյուսակ)\s*(\d+)\s*\.\s*(\d+)(.*?)(?=(?:table|աղյուսակ|figure|գծապատկեր)\s*\d|$)")
_NACE_RE = _rx(r"nace|տգտդ")
_MARZ_RE = _rx(r"marz|\bregion|մարզ")


def captions_of(title: str, headings: dict[str, int]) -> list[TableCaption]:
    """Captions ("Table 8.1. Newly established ...") in the text before a table: subject, breakdown of
    the rows, year. A caption without a year takes that of its chapter heading ("8. Business
    demographic overview ... in 2019"), kept in ``headings`` for the later tables of the file."""
    text = norm(title)
    out = []
    for m in _CAPTION_RE.finditer(text):
        chapter, body = m.group(1), m.group(3)
        heads = [h for h in re.finditer(rf"(?<![\d.]){chapter}\.\s*(?=\D)", text[:m.start()])]
        if heads:
            ys = years_in(text[heads[-1].end():m.start()])
            if ys:
                headings[chapter] = ys[-1]
        ys = years_in(body)
        subject = next((s for s in SME_SUBJECTS if s.pattern.search(body)), None)
        rows = "nace" if _NACE_RE.search(body) else "marz" if _MARZ_RE.search(body) else None
        out.append(TableCaption(subject, rows, ys[-1] if ys else headings.get(chapter)))
    return out


class SMEBuilder(ActivityBuilder):
    """Small and medium entrepreneurship: tables by NACE sections B-J, L-N, S95 and size of the
    economic entity (issues 2018-2025, data 2017-2024). The tables by marz and the derived tables
    (structures, shares in GDP, large groups of activities) are left out."""

    code = "sme"
    dimensions = (NACE_DIM, Dimension("size", "Size class of the economic entity (wage-earners)",
                                      "Տնտեսավարողի չափը (վարձու աշխատողներ)",
                                      "Размер хозяйствующего субъекта (наёмные работники)"))
    indicators = tuple(
        Indicator(s.code, s.name_en, s.name_hy, s.name_ru, unit=s.unit, measure="level", frequency="annual",
                  dimensions=("nace", "size"), description_en=s.description_en)
        for s in reversed(SME_SUBJECTS) if s.code)
    averages = frozenset({"wage_average"})

    def __init__(self) -> None:
        super().__init__()
        self.add_total("Sections B-J, L, M, N and S95: without agriculture (A), finance (K), public administration (O), "
                       "education (P), health (Q), arts (R), S94 and S96.")
        self.add_subsections("S95")
        for code, (en, hy, ru) in SIZES.items():
            self.add_dim_value("size", code, name_en=en, name_hy=hy, name_ru=ru, parent_code=_SIZE_PARENTS.get(code))

    def collect(self, ctx: Context) -> Iterator[Obs]:
        yield from self.choose(self.rank_by_sums(self.candidates(self.load(ctx))))

    def single_numbers(self, obs: Iterable[Obs]) -> list[Obs]:
        """A cell whose digits stand in wrong groups ("1 376 82.5") keeps its value when the size
        classes of its row add up with it: then it is one number with a space out of place."""
        obs = list(obs)
        rows: dict[tuple, dict[str, Obs]] = defaultdict(dict)
        for o in obs:
            rows[o.indicator, o.dims["nace"], o.period_end][o.dims["size"]] = o
        whole: set[int] = set()
        for (indicator, _nace, _end), by_size in rows.items():
            odd = [size for size, o in by_size.items() if holds_several_numbers(o.value_text)]
            if len(odd) != 1 or indicator in self.averages:
                continue
            values = {("", size): o.value for size, o in by_size.items()}
            told = any(odd[0] in (total, *parts) and {total, *parts} <= set(by_size) for total, parts in _SIZE_SUMS)
            if told and not size_defects(values, indicator == "employees"):
                whole.add(id(by_size[odd[0]]))
        self.count("cells_confirmed_by_the_total", len(whole))
        kept = {id(o) for o in super().single_numbers(o for o in obs if id(o) not in whole)} | whole
        return [o for o in obs if id(o) in kept]

    def rank_by_sums(self, candidates: Iterable[Candidate | None]) -> list[Candidate]:
        """Editions of one table differ by misprints and shifted columns, and the one whose totals add
        up is right: its values go first (in table 8.3 of the 2025 issue the Excel file has a column
        shifted by a row, the Word files do not)."""
        found = [c for c in candidates if c is not None]
        tables: dict[int, list[Candidate]] = defaultdict(list)
        for c in found:
            tables[c.table["table_id"]].append(c)
        for cs in tables.values():
            values = {(c.dims["nace"], c.dims["size"]): c.value for c in cs}
            defects = 0 if cs[0].indicator in self.averages else size_defects(values, cs[0].indicator == "employees")
            if defects:
                self.count("tables_sums_do_not_match")
                t = cs[0].table
                log.info("sme: %s %s, %s: %d sums do not match", cs[0].indicator, cs[0].period[2].year, t["file_name"],
                         defects)
            for c in cs:
                c.rank = (defects, *c.rank)
        return found

    def assign_captions(self, tables: list[tuple[dict, Grid]]) -> dict[int, TableCaption]:
        """{table_id: caption} for the tables by activity of one file.

        The text before a table is its caption, but in several issues the caption of a table stands
        after it in the file (the table floats in front of its caption): table 4.1 then has none and
        the next table, by marz, carries both 4.1 and 4.2. So a table by activity takes the caption
        by activity from its own text, or else that of the next table if the next table is not by
        activity itself."""
        headings: dict[str, int] = {}
        found = [captions_of(t["title"] or t["caption"] or "", headings) for t, _grid in tables]
        by_nace = [len({code for _r, code in grid.data_rows()} - {"total"}) >= 8 for _t, grid in tables]
        stated = Counter(c.year for cs in found for c in cs if c.year)
        file_year = stated.most_common(1)[0][0] if stated else None
        out = {}
        for i, (t, _grid) in enumerate(tables):
            if not by_nace[i]:
                continue
            own = [c for c in found[i] if c.rows == "nace"]
            if not own and i + 1 < len(tables) and not by_nace[i + 1]:
                own = [c for c in found[i + 1] if c.rows == "nace"]
                if own:
                    self.count("captions_taken_from_next_table")
            if len(own) == 1:
                caption = own[0]
                if caption.year is None and file_year:
                    self.count("captions_with_year_of_the_file")
                    caption = replace(caption, year=file_year)
                out[t["table_id"]] = caption
            else:
                self.count("tables_several_captions" if own else "tables_without_caption")
        return out

    def candidates(self, tables: list[tuple[dict, Grid]]) -> Iterator[Candidate | None]:
        files: dict[tuple, list[tuple[dict, Grid]]] = defaultdict(list)
        for t, grid in tables:
            files[t["pub_id"], t["sha256"]].append((t, grid))
        for file_tables in files.values():
            captions = self.assign_captions(file_tables)
            for t, grid in file_tables:
                caption = captions.get(t["table_id"])
                if caption is None:
                    continue
                if caption.subject is None or not caption.subject.code:
                    self.count("tables_derived" if caption.subject else "tables_subject_unknown")
                    continue
                yield from self._table(t, grid, caption.subject, caption.year)

    @staticmethod
    def _repair_sizes(cols: list[tuple[Leaf, object]]) -> list[tuple[Leaf, object]]:
        """Two defects of the headers: "Total" of the micro entities that has lost its group ("Total |
        Total | Micro: with 0 wage-earners ..."), and a piece of a merged cell without a column of its
        own ("Micro" alone after "Micro: total, without wage-earners")."""
        out = []
        for i, (leaf, key) in enumerate(cols):
            if key == "total" and i and i + 1 < len(cols) and any(size_class([p]) == "micro" for p in cols[i + 1][0].path):
                key = "micro"
            elif i and key in [k for _leaf, k in out] and cols[i - 1][0].path[:len(leaf.path)] == leaf.path:
                continue
            out.append((leaf, key))
        return out

    def _table(self, t: dict, grid: Grid, subject: Subject, year: int | None) -> Iterator[Candidate | None]:
        rows = list(grid.data_rows())
        first = rows[0][0].row
        head = self.columns(grid, (r for r in grid.rows if r < first), lambda leaf: size_class(leaf.path),
                            self._repair_sizes)
        if head is None or year is None:
            self.count("tables_without_columns" if head is None else "tables_without_year")
            log.warning("sme: table %s of %s (%s) skipped: %s", t["table_no"], t["file_name"], subject.code,
                        "columns" if head is None else "year")
            return
        columns, common = head
        if subject.unit_rx and not any(subject.unit_rx.search(s) for s in
                                       (*common, *(leaf.text for leaf, _k in columns), t["title"] or "", t["unit"] or "")):
            self.count("tables_unit_not_stated")
        self.count("tables_used")
        for code, cell, size in self.section_rows(grid, rows, columns):
            yield self.candidate(subject.code, {"nace": code, "size": size}, year_period(year), t, cell)


# ------------------------------------------------------------------------------- labour market

_SEX_AREA = (
    ("sex", "male", _rx(r"տղամարդ|\bmen\b")), ("sex", "female", _rx(r"\bկին|կանանց|\bwomen\b")),
    ("area", "urban", _rx(r"քաղաք|\burban\b")), ("area", "rural", _rx(r"գյուղ|\brural\b")),
)
_COMPONENTS: tuple[tuple[str, re.Pattern, str, str, str], ...] = (
    ("not_worked", _rx(r"not worked|չաշխատած|չներառվող"), "Remuneration for time not worked",
     "Վարձատրություն չաշխատած ժամանակահատվածի համար", "Оплата за неотработанное время"),
    ("direct", _rx(r"(?:time|period) worked|direct wages|աշխատած ժամանակահատված|remuneration for\W*$"),
     "Remuneration for time worked (direct wages)", "Վարձատրություն աշխատած ժամանակահատվածի համար",
     "Оплата за отработанное время"),
    ("bonuses", _rx(r"one-?\s?time|միանվագ"), "One-time bonuses and gratuities",
     "Միանվագ տրվող խրախուսական և այլ վճարներ", "Единовременные поощрительные и прочие выплаты"),
    ("in_kind", _rx(r"\bfood\b|սննդի"), "Payments for food, housing and fuel",
     "Սննդի, բնակարանի, վառելիքի համար տրվող վճարներ", "Оплата питания, жилья, топлива"),
    ("housing", _rx(r"housing|բնակարանով"), "Costs of housing the employees", "Բնակարանով ապահովման ծախսեր",
     "Расходы на обеспечение жильём"),
    ("social", _rx(r"սոցիալական պա|social (?:protection|contribution|security)"),
     "Employer's costs of social protection of the employees",
     "Աշխատողների սոցիալական պաշտպանությանն ուղղված գործատուի ծախսեր",
     "Расходы работодателя на социальную защиту работников"),
    ("training", _rx(r"training|ուսուցման"), "Costs of vocational training", "Մասնագիտական ուսուցման ծախսեր",
     "Расходы на профессиональное обучение"),
    ("welfare", _rx(r"cultural|welfare|մշակութակենցաղային|մշակութա"), "Costs of cultural and social services",
     "Մշակութակենցաղային սպասարկման ծախսեր", "Расходы на культурно-бытовое обслуживание"),
    ("other", _rx(r"not elsewhere|^այլ ծախս"), "Other labour costs", "Այլ ծախսեր", "Прочие расходы"),
    ("total", _rx(r"^ընդամեն(?:ը)? ծախս|total (?:labour|expen)"), "Total labour cost", "Ընդամենը ծախսեր",
     "Всего расходов"),
    ("wages", _rx(r"^աշխատավարձ և դրան|wages/salar"), "Wages, salaries and payments equal to them",
     "Աշխատավարձ և դրան հավասարեցված վճարներ", "Заработная плата и приравненные к ней выплаты"),
)
_THOUSAND_PERSONS_RE = _rx(r"1\s?000\s*(?:մարդ|persons)|հազ\.?\s*մարդ")
_PERCENT_RE = re.compile(r"%")
_HOURS_RE = _rx(r"\bhours?\b|(?<![ա-և])ժամ")
_USUAL_RE = _rx(r"usually|սովորաբար")
_ACTUAL_RE = _rx(r"actually|փաստացի")
_EMPLOYED_RE = _rx(r"employed persons by types? of economic activit|զբաղվածներն? ըստ տնտեսական գործունեության")
_SECTOR_RE = {"non_public": _rx(r"^(?:non-?(?:public|state)|ոչպետական)(?:sector)?(?:,|\(|$)"),
              "public": _rx(r"^(?:public|state|պետական)(?:sector)?(?:,|\(|$)")}
_HARMFUL_RE = _rx(r"harmful|վնասակար")
_HEAVY_RE = _rx(r"heavy|hard physical|ծանր ֆիզիկական")
_INCLUDING_RE = _rx(r"^(?:այդ թվում|including)\W*$")
_TRAINING = (
    ("training_cost", _rx(r"annual cost|գործատուի")), ("internships", _rx(r"apprenticeship|internship|ստաժավորում")),
    ("trainings", _rx(r"trainings|^ուսուցումներ|ուսուցումների քանակ")), ("trained", _rx(r"taught|trained|ուսուցանվել")),
)
_NACE_GROUP_CODES = {"B-E": "B-E", "F": "F", "H,J": "HJ", "K-N": "K-N", "O-Q": "O-Q", "A,G,I,R,S": "AGIRS"}


def sex_area(text: str) -> tuple[str, str] | None:
    """(sex, area) of a column header, None when it names neither them nor a total."""
    hits = {(dim, code) for dim, code, rx in _SEX_AREA if rx.search(text)}
    if len(hits) > 1:
        return None
    if hits:
        dim, code = hits.pop()
        return (code, "total") if dim == "sex" else ("total", code)
    return ("total", "total") if _rx(r"(?<![a-zա-և])(?:total|ընդամենը)(?![a-zա-և])").search(text) else None


def _single_letter(cell: Cell) -> str | None:
    """Section letter when the cell of the code column has nothing else."""
    return cell.text.strip() if cell.col == 0 and re.fullmatch(r"\s*[A-U]\s*", cell.text) else None


def sector_of(text: str) -> str | None:
    """Sector named by a banner or a total row: "P U B L I C %", "NON-PUBLIC sector, total",
    "non-state (total)"."""
    t = re.sub(r"[\s%]+", "", norm(text))
    return next((code for code, rx in _SECTOR_RE.items() if rx.match(t)), None)


#: Activities that make up the employment in tourism (method of UN Tourism): code, the first NACE class of
#: the group, which names it in both languages of the handbook, and the names.
TOURISM_ACTIVITIES = (
    ("transport", "4911", "Passenger transport, rental of transport equipment (4911, 4930, 5011, 5021, 5110, 7710)",
     "Ուղևորափոխադրումներ, տրանսպորտային սարքավորումների վարձույթ (4911, 4930, 5011, 5021, 5110, 7710)",
     "Пассажирский транспорт, прокат транспортных средств (4911, 4930, 5011, 5021, 5110, 7710)"),
    ("catering", "5610", "Food and beverage service activities (5610, 5629, 5630)",
     "Սննդի և խմիչքի մատուցման գործունեություն (5610, 5629, 5630)",
     "Общественное питание (5610, 5629, 5630)"),
    ("culture", "9000", "Cultural activities, sports and recreation services (9000, 9102, 9103, 7721, 9200, 9311, "
     "9319, 9321, 9329)",
     "Մշակութային գործունեություն, սպորտային և հանգստի ծառայություններ (9000, 9102, 9103, 7721, 9200, 9311, "
     "9319, 9321, 9329)",
     "Культура, спорт и отдых (9000, 9102, 9103, 7721, 9200, 9311, 9319, 9321, 9329)"),
    ("accommodation", "5510", "Accommodation for visitors, with real estate activities (5510, 5520, 5590, 6810, 6820)",
     "Կացարան այցելուների համար, ներառյալ անշարժ գույքի հետ կապված գործունեությունը (5510, 5520, 5590, 6810, 6820)",
     "Размещение посетителей, включая операции с недвижимостью (5510, 5520, 5590, 6810, 6820)"),
    ("travel", "7911", "Travel agencies and similar services (7911, 7912, 7990)",
     "Տուրիստական գործակալություններ և նմանատիպ ծառայություններ (7911, 7912, 7990)",
     "Турагентства и похожие услуги (7911, 7912, 7990)"),
)
_TOURISM_RE = _rx(r"employed (?:persons )?in the tourism sector|զբոսաշրջության ոլորտում")
_TOURISM_CODE_RE = re.compile(r"^\s*(\d{4})\s*[,.]\s*\d{4}")
_TOURISM_REGION_RE = {"yerevan": _rx(r"yerevan|երևան"), "marzes": _rx(r"^(?:marzes|մարզեր)"),
                      "total": _rx(r"^(?:total|ընդամենը)")}
_TOURISM_RATE_RE = _rx(r"^% of total employment|^% նույն խմբի")
_NET_WAGE_RE = _rx(r"^average monthly net wage|^միջին ամսական զուտ աշխատավարձ")
#: rows of the profile of the employed in tourism that are kept: code, names, pattern of the label
TOURISM_TRAITS = (
    *((f"age_{a}_{b}", f"Aged {a}-{b}", f"{a}-{b} տարեկան", f"{a}–{b} лет", _rx(rf"^{a}\s*-\s*{b}$"))
      for a, b in ((15, 24), (25, 34), (35, 44), (45, 54), (55, 64))),
    ("age_65", "Aged 65 and over", "65 և բարձր տարեկան", "65 лет и старше", _rx(r"^65\s*>$")),
    ("education_low", "Basic education or lower", "Հիմնական ընդհանուր և ցածր կրթություն", "Основное общее образование и ниже",
     _rx(r"^low \(general|^ցածր \(հիմնական")),
    ("education_medium", "Secondary or vocational education", "Միջնակարգ կամ մասնագիտական կրթություն",
     "Среднее или профессиональное образование", _rx(r"^medium \(secondary|^միջին \(միջնակարգ")),
    ("education_high", "Tertiary or postgraduate education", "Բարձրագույն կամ հետբուհական կրթություն",
     "Высшее или послевузовское образование", _rx(r"^high \(tertiary|^բարձր \(բարձրագույն")),
    ("formal", "Formal employment (domestic)", "Ֆորմալ զբաղվածություն (ներքին)", "Формальная занятость (внутренняя)",
     _rx(r"^formal employment|^ֆորմալ զբաղված")),
    ("informal", "Informal employment (domestic)", "Ոչ ֆորմալ զբաղվածություն (ներքին)",
     "Неформальная занятость (внутренняя)", _rx(r"^informal employment|^ոչ ֆորմալ զբաղված")),
)


class LabourMarketBuilder(ActivityBuilder):
    """Labour market handbook: the tables by NACE section.

    The issues of 2016-2023 are Word files where the header of a table (sex or residence by years) is
    a table of its own before the values, or the last rows of the previous table: the header rows
    met since the last row of values are carried to the next table. Since 2024 the handbook is a set
    of Excel sheets with several blocks of columns and many breakdowns in the rows."""

    code = "labour_market"
    dimensions = (
        NACE_DIM,
        Dimension("sex", "Sex", "Սեռ", "Пол"),
        Dimension("area", "Urban / rural residence", "Բնակության վայր (քաղաք / գյուղ)", "Место жительства (город / село)"),
        Dimension("sector", "Public / non-public sector", "Պետական / ոչ պետական հատված",
                  "Государственный / негосударственный сектор"),
        Dimension("component", "Component of labour cost", "Աշխատուժի ծախսերի բաղադրիչ", "Составляющая расходов на труд"),
        Dimension("conditions", "Working conditions of the employees", "Աշխատողների աշխատանքի պայմանները",
                  "Условия труда работников"),
        Dimension("tourism", "Group of activities of the tourism sector", "Զբոսաշրջության ոլորտի գործունեության խումբ",
                  "Группа видов деятельности сферы туризма"),
        Dimension("region", "Yerevan / the ten marzes together", "Երևան / տասը մարզը միասին",
                  "Ереван / десять марзов вместе"),
        Dimension("trait", "Characteristic of the employed person or of the job",
                  "Զբաղվածի կամ աշխատատեղի բնութագրիչ", "Признак занятого или рабочего места"),
    )
    _LFS = ("Labour force survey (sample survey of households), main job; method revised in 2018; population aged "
            "15-75 until 2017, 15-74 and later 15 and over since then")
    _ORG = "Organisations with 10 and more employees"
    _TOURISM = ("Labour force survey, main job, population aged 15 and over: all persons employed in a group of NACE "
                "classes chosen by the method of UN Tourism, whoever their customers are - the whole passenger "
                "transport, catering, culture and sport")
    indicators = (
        Indicator("employed", "Employed persons, thousand", "Զբաղվածներ, հազ. մարդ", "Занятые, тыс. человек",
                  unit="th_persons", measure="level", frequency="annual", dimensions=("nace", "sex", "area"),
                  description_en=_LFS),
        Indicator("hours_usual", "Mean weekly hours usually worked", "Սովորաբար աշխատած միջին շաբաթական ժամեր",
                  "Средняя обычная продолжительность рабочей недели, часов", unit="hours", measure="average",
                  frequency="annual", dimensions=("nace", "sex", "area"), description_en=_LFS),
        Indicator("hours_actual", "Mean weekly hours actually worked", "Փաստացի աշխատած միջին շաբաթական ժամեր",
                  "Средняя фактическая продолжительность рабочей недели, часов", unit="hours", measure="average",
                  frequency="annual", dimensions=("nace", "sex", "area"), description_en=_LFS),
        Indicator("labour_cost", "Average monthly labour cost per employee, AMD",
                  "Մեկ աշխատողի վրա կատարված միջին ամսական ծախսեր, դրամ",
                  "Средние месячные расходы на одного работника, драмов", unit="amd", measure="average",
                  frequency="annual", dimensions=("nace", "component"),
                  description_en="Sections A-S; until 2012 with the employer's social contributions"),
        Indicator("trained", "Employees who received vocational training", "Մասնագիտական ուսուցում անցած աշխատողներ",
                  "Работники, прошедшие профессиональное обучение", unit="persons", measure="level", frequency="annual",
                  dimensions=("nace", "sex", "sector"), description_en=_ORG),
        Indicator("internships", "Employees who completed an internship", "Ստաժավորում անցած աշխատողներ",
                  "Работники, прошедшие стажировку", unit="persons", measure="level", frequency="annual",
                  dimensions=("nace", "sex", "sector"), description_en=_ORG),
        Indicator("trainings", "Trainings received by employees (one employee may have several)",
                  "Աշխատողների ուսուցումների քանակ", "Число обучений работников (у одного их может быть несколько)",
                  unit="units", measure="level", frequency="annual", dimensions=("nace", "sex", "sector"),
                  description_en=_ORG),
        Indicator("training_cost", "Annual cost of vocational training incurred by the employer, thousand AMD",
                  "Գործատուի մասնագիտական ուսուցման տարեկան ծախսը, հազ. դրամ",
                  "Годовые расходы работодателя на профессиональное обучение, тыс. драмов", unit="th_amd",
                  measure="level", frequency="annual", dimensions=("nace", "sector"), description_en=_ORG),
        Indicator("conditions_structure", "Employees by economic activity, % of all employees with the same conditions",
                  "Աշխատողների կառուցվածքն ըստ տնտեսական գործունեության, %",
                  "Работники по видам деятельности, % от всех работников с теми же условиями труда", unit="percent",
                  measure="share", frequency="annual", dimensions=("nace", "sex", "sector", "conditions"),
                  description_en=_ORG + " of the activities where such conditions occur, end of year"),
        Indicator("conditions_employees", "Employees covered by the survey of working conditions",
                  "Աշխատանքի պայմանների հետազոտությամբ ընդգրկված աշխատողներ",
                  "Работники, охваченные обследованием условий труда", unit="persons", measure="level",
                  frequency="annual", dimensions=("nace", "sex", "conditions"),
                  description_en=_ORG + " of the activities where such conditions occur, end of year"),
        Indicator("tourism_employed", "Employed in the tourism sector, thousand", "Զբոսաշրջության ոլորտում զբաղվածներ, հազ. մարդ",
                  "Занятые в сфере туризма, тыс. человек", unit="th_persons", measure="level", frequency="annual",
                  dimensions=("tourism", "region", "sex", "area"), description_en=_TOURISM),
        Indicator("tourism_employment_rate", "Employed in the tourism sector, % of all the employed of the region",
                  "Զբոսաշրջության ոլորտում զբաղվածներ, % տարածքի բոլոր զբաղվածների նկատմամբ",
                  "Занятые в сфере туризма, % от всех занятых территории", unit="percent", measure="share",
                  frequency="annual", dimensions=("region",), description_en=_TOURISM),
        Indicator("tourism_employed_by_trait", "Employed in the tourism sector by age, education and formality, thousand",
                  "Զբոսաշրջության ոլորտում զբաղվածներն ըստ տարիքի, կրթության և ֆորմալության, հազ. մարդ",
                  "Занятые в сфере туризма по возрасту, образованию и формальности занятости, тыс. человек",
                  unit="th_persons", measure="level", frequency="annual", dimensions=("trait", "sex", "area"),
                  description_en=_TOURISM + ". Formal and informal jobs cover the domestic employment only: without "
                                            "short-term labour migrants"),
        Indicator("tourism_net_wage", "Average monthly net wage of the employees of the tourism sector, AMD",
                  "Զբոսաշրջության ոլորտի վարձու աշխատողների միջին ամսական զուտ աշխատավարձ, դրամ",
                  "Средняя месячная чистая зарплата наёмных работников сферы туризма, драмов", unit="amd",
                  measure="average", frequency="annual", dimensions=("sex", "area"), description_en=_TOURISM),
    )
    averages = frozenset({"hours_usual", "hours_actual", "tourism_net_wage", "tourism_employment_rate"})

    def __init__(self) -> None:
        super().__init__()
        self.add_total("All activities covered by the table: A-U for the employed and their hours, A-S for the labour "
                       "cost; the training and working conditions statistics covers fewer activities.")
        for code, (en, hy, ru) in GROUPS.items():
            self.add_dim_value("nace", code, name_en=en, name_hy=hy, name_ru=ru, parent_code="total", level=1,
                               note="group of sections")
        for code, (parent, en, hy, ru, _pattern) in PARTS.items():
            self.add_dim_value("nace", code, name_en=en, name_hy=hy, name_ru=ru, parent_code=parent, level=2)
        for dim, values in {
            "sex": (("total", "Both sexes", "Ընդամենը", "Оба пола"), ("male", "Male", "Տղամարդ", "Мужчины"),
                    ("female", "Female", "Կին", "Женщины")),
            "area": (("total", "Total", "Ընդամենը", "Всего"), ("urban", "Urban", "Քաղաք", "Город"),
                     ("rural", "Rural", "Գյուղ", "Село")),
            "sector": (("total", "Total", "Ընդամենը", "Всего"), ("public", "Public", "Պետական", "Государственный"),
                       ("non_public", "Non-public", "Ոչ պետական", "Негосударственный")),
            "conditions": (("all", "All employees", "Բոլոր աշխատողները", "Все работники"),
                           ("harmful", "Working in hazardous and harmful conditions",
                            "Աշխատանքի վնասակար և վտանգավոր պայմաններում աշխատողներ",
                            "Работающие во вредных и опасных условиях"),
                           ("heavy", "Doing hard physical work", "Ծանր ֆիզիկական աշխատանք կատարողներ",
                            "Занятые тяжёлым физическим трудом")),
            "component": tuple((code, en, hy, ru) for code, _rx_, en, hy, ru in _COMPONENTS),
            "tourism": (("total", "Tourism sector, total", "Զբոսաշրջության ոլորտ, ընդամենը", "Сфера туризма, всего"),
                        *((code, en, hy, ru) for code, _nace, en, hy, ru in TOURISM_ACTIVITIES)),
            "region": (("total", "Armenia", "Հայաստան", "Армения"), ("yerevan", "Yerevan", "Երևան", "Ереван"),
                       ("marzes", "The ten marzes", "Տասը մարզը", "Десять марзов")),
            "trait": tuple((code, en, hy, ru) for code, en, hy, ru, _rx_ in TOURISM_TRAITS),
        }.items():
            for code, en, hy, ru in values:
                self.add_dim_value(dim, code, name_en=en, name_hy=hy, name_ru=ru)
        self.dim_values["component"]["direct"].parent_code = "wages"

    def collect(self, ctx: Context) -> Iterator[Obs]:
        yield from self.choose(self.candidates(self.load(ctx)))

    def candidates(self, tables: list[tuple[dict, Grid]]) -> Iterator[Candidate | None]:
        files: dict[tuple, list[tuple[dict, Grid]]] = defaultdict(list)
        for t, grid in tables:
            files[t["pub_id"], t["sha256"]].append((t, grid))
        for file_tables in files.values():
            if file_tables[0][0]["excel"]:
                for t, grid in file_tables:
                    yield from self._sheet(t, grid)
            else:
                yield from self._word_file(file_tables)

    # -- Word
    def _word_file(self, tables: list[tuple[dict, Grid]]) -> Iterator[Candidate | None]:
        pending: tuple[Grid, list[int]] | None = None  # header rows met since the last row of values
        text = ""  # the captions since then
        actual: dict[int, str] = {}  # "actually worked" hours of section C in the previous hours table
        for t, grid in tables:
            title = norm(t["title"] or t["caption"] or "")
            text = f"{text} {title}".strip()
            last_row = max(grid.value_rows(), default=None)
            if last_row is None:
                pending = (grid, sorted(grid.rows))
                continue
            rows = list(grid.data_rows())
            if len({code for _row, code in rows} - {"total"}) >= 17:
                first = rows[0][0].row
                heads = [(grid, [r for r in grid.rows if r < first]), *([pending] if pending else [])]
                yield from self._word_table(t, grid, rows, heads, title, text, actual)
            trailing = [r for r in grid.rows if r > last_row and len(grid.rows[r]) > 1]
            pending = (grid, trailing) if trailing else None
            text = ""

    @staticmethod
    def _employed_column(leaf: Leaf) -> tuple | None:
        """(sex, area, year or None) of a column of employed persons or hours."""
        years = {y for p in leaf.path for y in years_in(p)}
        names = [p for p in leaf.path if not years_in(p)]
        if len(years) > 1 or _NACE_RE.search(leaf.text):
            return None
        year = years.pop() if years else None
        if not names:
            return ("total", "total", year) if year else None
        found = sex_area(" ".join(names))
        return (*found, year) if found else None

    @staticmethod
    def _hours_column(leaf: Leaf) -> tuple | None:
        """(indicator, year) of "Hours usually worked | 2021"."""
        years = years_in(leaf.text)
        usual, actual = bool(_USUAL_RE.search(leaf.text)), bool(_ACTUAL_RE.search(leaf.text))
        if len(years) != 1 or usual == actual:
            return None
        return "hours_usual" if usual else "hours_actual", years[0]

    @staticmethod
    def _component(leaf: Leaf) -> str | None:
        """Component of the labour cost; "Wages ... | TOTAL" is the wages."""
        levels = [p for p in leaf.path if not _INCLUDING_RE.match(p)]
        if len(levels) > 1 and _TOTAL_COL_RE.search(levels[-1]) and len(levels[-1]) < 12:
            levels.pop()
        if not levels:
            return None
        return next((code for code, rx, *_ in _COMPONENTS if rx.search(levels[-1])), None)

    def _word_table(self, t: dict, grid: Grid, rows: list[tuple[Row, str]], heads: list[tuple[Grid, list[int]]],
                    title: str, text: str, actual: dict[int, str]) -> Iterator[Candidate | None]:
        def head_of(classify: Callable[[Leaf], object], enough: Callable[[set], bool]
                    ) -> tuple[list[tuple[Leaf, object]], str] | None:
            for head_grid, head_rows in heads:
                head = self.columns(head_grid, head_rows, classify)
                if head and enough({key for _leaf, key in head[0]}):
                    return head[0], " ".join(norm(c.text) for r in head_rows for c in head_grid.rows[r])
            return None

        # labour cost per employee
        head = head_of(self._component, lambda keys: {"wages", "total", "social"} <= keys)
        if head:
            years = set(years_in(head[1])) or set(years_in(title)[-1:])
            if len(years) != 1:
                self.count("tables_without_year")
                return
            self.count("tables_used")
            period = year_period(years.pop())
            for code, cell, component in self.section_rows(grid, rows, head[0]):
                yield self.candidate("labour_cost", {"nace": code, "component": component}, period, t, cell)
            return
        # hours usually and actually worked
        head = head_of(self._hours_column, lambda keys: len(keys) > 1)
        if head:
            self.count("tables_used")
            actual.clear()
            for code, cell, (indicator, year) in self.section_rows(grid, rows, head[0]):
                if indicator == "hours_actual" and code == "C":
                    actual[year] = cell.text
                yield self.candidate(indicator, {"nace": code, "sex": "total", "area": "total"}, year_period(year), t,
                                     cell, priority=1)
            return
        head = head_of(self._employed_column, lambda keys: bool(keys))
        if not head:
            return
        years = {key[2] for _leaf, key in head[0]}
        default = next(iter(years_in(title)[-1:]), None)
        if None in years and (default is None or len(years) > 1):
            self.count("tables_without_year")
            return
        if _PERCENT_RE.search(f"{title} {head[1]}"):
            self.count("tables_shares")
            return
        cells = list(self.section_rows(grid, rows, head[0]))
        total = next((cell.value(False)[1] for code, cell, key in cells if code == "total"), None)
        if total is None:
            self.count("tables_other_subject")
            return
        if total < 100 and actual:
            # "Mean weekly hours by sex": the Armenian title says "actually worked", the English one
            # "usually and actually", and an issue heads them "1000 persons"; the values decide
            if not any(code == "C" and key[:2] == ("total", "total") and actual.get(key[2] or default) == cell.text
                       for code, cell, key in cells):
                self.count("tables_other_subject")
                return
            indicator = "hours_actual"
        elif total > 500 and (_THOUSAND_PERSONS_RE.search(f"{text} {head[1]}") or _EMPLOYED_RE.search(title)):
            indicator = "employed"
        else:
            self.count("tables_other_subject")
            return
        self.count("tables_used")
        for code, cell, (sex, area, year) in cells:
            yield self.candidate(indicator, {"nace": code, "sex": sex, "area": area}, year_period(year or default), t,
                                 cell)

    # -- Excel
    def _sheet(self, t: dict, grid: Grid) -> Iterator[Candidate | None]:
        title = norm(" ".join([t["title"] or "", *(c.text for r in sorted(grid.rows)[:2] for c in grid.rows[r])]))
        if _TOURISM_RE.search(title):  # before the profile of all the employed: the titles share its words
            yield from self._tourism_years(t, grid)
            yield from self._tourism_profile(t, grid, title)
        elif _rx(r"profile of employed persons|զբաղվածներն ըստ սոցիալ").search(title):
            yield from self._profile(t, grid, title, "employed", _THOUSAND_PERSONS_RE)
        elif _rx(r"working hours|աշխատաժամերն").search(title):
            yield from self._profile(t, grid, title, "hours_usual", _HOURS_RE, _USUAL_RE)
        elif _rx(r"monthly (?:expenses|labour cost)|միջին ամսական ծախս").search(title):
            yield from self._labour_cost_sheet(t, grid)
        elif _rx(r"vocational training|մասնագիտական ուսուցում").search(title):
            yield from self._training(t, grid, title)
        elif _rx(r"harmful|վնասակար").search(title):
            yield from self._conditions(t, grid, title)
            yield from self._conditions_totals(t, grid)

    @staticmethod
    def _tourism_code(text: str) -> str | None:
        m = _TOURISM_CODE_RE.match(text)
        return next((code for code, first, *_names in TOURISM_ACTIVITIES if m and m.group(1) == first), None)

    def _tourism_years(self, t: dict, grid: Grid) -> Iterator[Candidate | None]:
        """Employed in tourism by year, for the country, Yerevan and the marzes. The columns are known by the
        NACE classes above them. Only the block in thousand persons is read: in the Armenian book the heads
        of the block in per cent stand in another order than its values."""
        head = next((r for r in sorted(grid.rows) if sum(1 for c in grid.rows[r] if self._tourism_code(c.text)) >= 5), None)
        unit = next((c for r in sorted(grid.rows) for c in grid.rows[r]
                     if c.col_span > 5 and _THOUSAND_PERSONS_RE.search(norm(c.text))), None)
        if head is None or unit is None:
            return
        columns: dict[int, str] = {}
        for c in grid.rows[head]:
            if unit.col <= c.col <= unit.last_col and (code := self._tourism_code(c.text)):
                columns[c.col] = code
        total = min(columns, default=0) - 1
        if len(columns) != 5 or not any(c.col == total and _TOTAL_COL_RE.match(norm(c.text)) for c in grid.rows[head]):
            self.count("tables_without_columns")
            return
        columns[total] = "total"
        rate = next((c.col for c in grid.rows[head] if _TOURISM_RATE_RE.match(norm(c.text))), None)
        self.count("tables_used")
        year = None
        for r in sorted(r for r in grid.rows if r > unit.row):
            cells = grid.rows[r]
            year = next((y for c in cells if c.col < 2 and len(c.text.strip()) == 4 for y in years_in(c.text)), year)
            label = next((norm(c.text) for c in cells if c.col == 2), "")
            region = next((code for code, rx in _TOURISM_REGION_RE.items() if rx.search(label)), None)
            if year is None or region is None:
                continue
            for c in cells:
                if c.col in columns:
                    yield self.candidate("tourism_employed", {"tourism": columns[c.col], "region": region, "sex": "total",
                                                              "area": "total"}, year_period(year), t, c)
                elif c.col == rate:
                    yield self.candidate("tourism_employment_rate", {"region": region}, year_period(year), t, c)

    def _tourism_profile(self, t: dict, grid: Grid, title: str) -> Iterator[Candidate | None]:
        """Employed in tourism by sex and residence: the second block in thousand persons (the first has all
        the employed), one row per characteristic. Its values are printed with more digits than in the
        table by year, which has the priority."""
        units = [c for r in sorted(grid.rows) for c in grid.rows[r]
                 if c.col_span == 5 and _THOUSAND_PERSONS_RE.search(norm(c.text))]
        years = years_in(title)
        if len(units) != 2 or not years:
            return
        unit, period = units[1], year_period(years[0])
        block = grid.columns(unit.col, unit.last_col)
        head = self.columns(block, [r for r in block.rows if 0 < r < unit.row], lambda leaf: sex_area(leaf.path[-1]))
        if not head or len(head[0]) != 5:
            self.count("tables_without_columns")
            return
        self.count("tables_used")
        seen: set[str] = set()
        for r in sorted(r for r in grid.rows if r > unit.row):
            values = [c for c in grid.rows[r] if unit.col <= c.col <= unit.last_col]
            labels = [norm(c.text) for c in grid.rows[r] if c.col < 2]
            if not values or not labels:
                continue
            activity = next((code for x in labels if (code := self._tourism_code(x))), None)
            region = next((code for code, rx in _TOURISM_REGION_RE.items() if rx.search(labels[-1])), None)
            trait = next((code for code, *_names, rx in TOURISM_TRAITS if rx.search(labels[-1])), None)
            if activity or region:
                key, indicator = f"{activity} {region}", "tourism_employed"
                dims = {"tourism": activity or "total", "region": region or "total"}
            elif trait:
                key, indicator, dims = trait, "tourism_employed_by_trait", {"trait": trait}
            elif _NET_WAGE_RE.search(labels[-1]):
                key, indicator, dims = "wage", "tourism_net_wage", {}
            else:
                continue
            if key in seen:  # Yerevan stands among the types of residence and again before the marzes
                continue
            seen.add(key)
            for c, (sex, area) in align(Row(r, [], values), head[0], True) or ():
                yield self.candidate(indicator, dims | {"sex": sex, "area": area}, period, t, c, priority=1)

    def _profile(self, t: dict, grid: Grid, title: str, indicator: str, unit_rx: re.Pattern,
                 total_rx: re.Pattern = _TOTAL_COL_RE) -> Iterator[Candidate | None]:
        """Employed persons or hours by sex and residence with one row per characteristic: the first row
        with values is the total, then the first run of rows A ... U is the breakdown by section (the
        later runs, by large sectors, repeat some letters for other groups)."""
        value_rows = grid.value_rows()
        run: list[tuple[int, str]] = []
        for r in value_rows[1:]:
            letter = _single_letter(grid.rows[r][0])
            if letter and (not run or (letter > run[-1][1] and r == run[-1][0] + 1)):
                run.append((r, letter))
            elif run:
                break
        years = years_in(title)
        if len(run) < 17 or run[0][1] != "A" or not years:
            return
        total = grid.row(value_rows[0])
        if not any(total_rx.search(norm(c.text)) for c in total.labels):
            return
        rows = [(total, "total"), *((grid.row(r), letter) for r, letter in run)]
        for first, last in grid.blocks():
            block = grid.columns(first, last)
            head = self.columns(block, [r for r in block.rows if r < value_rows[0]], lambda leaf: sex_area(leaf.text))
            if not head or ("total", "total") not in {key for _leaf, key in head[0]}:
                continue
            units = " ".join((*head[1], *(leaf.text for leaf, _key in head[0])))
            if not unit_rx.search(units) or _PERCENT_RE.search(units):
                continue
            self.count("tables_used")
            for code, cell, (sex, area) in self.section_rows(grid, rows, head[0]):
                yield self.candidate(indicator, {"nace": code, "sex": sex, "area": area}, year_period(years[0]), t, cell)

    def _labour_cost_sheet(self, t: dict, grid: Grid) -> Iterator[Candidate | None]:
        """Labour cost of the previous and of the current year side by side, under the current one its
        change in %. The caption of the current year has no year: the header of the change names it
        ("%, 2024/2023")."""
        for first, last in grid.blocks():
            block = grid.columns(first, last)
            rows = list(block.data_rows())
            if len({code for _row, code in rows}) < 17:
                continue
            start = rows[0][0].row
            head = self.columns(block, [r for r in block.rows if r < start], self._component)
            if not head or not {"wages", "total", "social"} <= {key for _leaf, key in head[0]}:
                continue
            years = [y for text in head[1] for y in years_in(text)][-1:]
            if not years:
                years = [years_in(c.text)[0] for r in block.rows if r > start for c in block.rows[r]
                         if _rx(r"^%\s*,?\s*20\d\d\s*/\s*20\d\d").search(norm(c.text))][:1]
            if not years:
                self.count("tables_without_year")
                continue
            end = min((r for r in block.rows if r > start and not block.row(r).values), default=max(block.rows) + 1)
            self.count("tables_used")
            for code, cell, component in self.section_rows(block, ((r, c) for r, c in rows if r.row < end), head[0]):
                yield self.candidate("labour_cost", {"nace": code, "component": component}, year_period(years[0]), t,
                                     cell)

    def _by_sector(self, grid: Grid, first: int, code_of: Callable[[Row], str | None]
                   ) -> Iterator[tuple[str, str, Row]]:
        """(sector, activity, row) of a sheet with parts for all, public and non-public organisations. A
        part starts with its total: the first row of values after the banner, or the row that names
        the sector."""
        sector, total_seen = "total", False
        for r in sorted(r for r in grid.rows if r >= first):
            row = grid.row(r)
            named = next((s for c in row.labels if (s := sector_of(c.text))), None)
            if named and named != sector:
                sector, total_seen = named, False
            if not row.values:
                continue
            if not total_seen:
                total_seen = True
                yield sector, "total", row
                continue
            code = code_of(row)
            if code:
                yield sector, code, row

    def _training(self, t: dict, grid: Grid, title: str) -> Iterator[Candidate | None]:
        """Trained employees, internships and trainings by sex, cost of training, by groups of sections."""
        def group(row: Row) -> str | None:
            return _NACE_GROUP_CODES.get(re.sub(r"\s+", "", row.labels[0].text)) if row.labels else None

        years = years_in(title)
        first = min(grid.value_rows(), default=None)
        if first is None or not years or sum(1 for r in grid.rows if group(grid.row(r))) < 6:
            return
        leaves, _common = header_leaves((c for r in grid.rows if r < first for c in grid.rows[r]), grid.width)
        columns: list[tuple[Leaf, object]] = []
        subject = None
        for leaf in reversed(leaves):  # "Total | Trained: men, women": the total stands before its group
            subject = next((code for code, rx in _TRAINING if rx.search(leaf.text)), subject)
            if leaf.first < 2 or subject is None:
                continue
            found = ("total", "total") if subject == "training_cost" else sex_area(leaf.text)
            if found:
                columns.insert(0, (leaf, (subject, found[0])))
        if len(columns) != 10 or len({key for _leaf, key in columns}) != 10:
            self.count("tables_without_columns")
            return
        self.count("tables_used")
        for sector, code, row in self._by_sector(grid, first, group):
            for cell, (indicator, sex) in align(row, columns, True) or ():
                dims = {"nace": code, "sector": sector} | ({} if indicator == "training_cost" else {"sex": sex})
                yield self.candidate(indicator, dims, year_period(years[-1]), t, cell)

    def _conditions(self, t: dict, grid: Grid, title: str) -> Iterator[Candidate | None]:
        """Composition of the employees by activity, in %: all, in harmful conditions, in heavy work."""
        def activity(row: Row) -> str | None:
            if len(row.labels) < 2:
                return None
            code, name = norm(row.labels[0].text), norm(row.labels[1].text)
            numbers = re.findall(r"\d+(?:\.\d+)?", code)
            if not numbers:
                return code if _single_letter(row.labels[0]) else None
            part = f"{code[0]}{'_'.join(numbers)}"
            return part if part in PARTS and re.match(PARTS[part][4], name, re.I) else None

        years = years_in(title)
        first = min(grid.value_rows(), default=None)
        if first is None or not years or sum(1 for r in grid.rows if activity(grid.row(r))) < 11:
            return
        head = self.columns(grid, [r for r in grid.rows if r < first], self._conditions_column)
        if not head or len(head[0]) != 9:
            self.count("tables_without_columns")
            return
        self.count("tables_used")
        for sector, code, row in self._by_sector(grid, first, activity):
            for cell, (conditions, sex) in align(row, head[0], True) or ():
                yield self.candidate("conditions_structure", {"nace": code, "sex": sex, "sector": sector,
                                                              "conditions": conditions}, year_end(years[-1]), t, cell)

    @staticmethod
    def _conditions_column(leaf: Leaf) -> tuple[str, str] | None:
        found = sex_area(leaf.path[-1])
        if found is None or found[1] != "total" or len(leaf.path) < 2:
            return None
        group = " ".join(leaf.path[:-1])
        return "heavy" if _HEAVY_RE.search(group) else "harmful" if _HARMFUL_RE.search(group) else "all", found[0]

    def _conditions_totals(self, t: dict, grid: Grid) -> Iterator[Candidate | None]:
        """Numbers of employees behind the composition: part 1 of the sheet has all employees and those in
        harmful conditions, part 2 those who do heavy work."""
        year, part, seen = None, None, False
        columns: list[tuple[Leaf, object]] | None = None
        for r in sorted(grid.rows):
            row = grid.row(r)
            label = norm(" ".join(c.text for c in row.labels if len(c.text) > 3))
            heading = next((m for c in row.labels if (m := re.match(r"^([123])\. \D", norm(c.text)))), None)
            if heading and not row.values:
                part, seen, columns = heading.group(1), False, None
                year = next(iter(years_in(label)[-1:]), None)
                if part == "2" and not _HEAVY_RE.search(label):
                    return
                continue
            if part not in ("1", "2") or year is None:
                continue
            if not row.values:
                cells = [(Leaf(c.col, c.last_col, (norm(c.text),)), sex_area(norm(c.text))) for c in row.labels]
                found = [(leaf, key[0]) for leaf, key in cells if key and key[1] == "total"][:3]
                if [sex for _leaf, sex in found] == ["total", "male", "female"]:
                    columns = found
                continue
            if columns is None:
                continue
            kind = None
            if not seen:
                kind, seen = ("all" if part == "1" else "heavy"), True
            elif part == "1" and _rx(r"worked under the hazardous and harmful|պայմաններում աշխատողներ(?!ի)").search(label):
                kind = "harmful"
            if kind:
                for cell, sex in align(row, columns, True) or ():
                    yield self.candidate("conditions_employees", {"nace": "total", "sex": sex, "conditions": kind},
                                         year_end(year), t, cell)

ACTIVITY_BUILDERS = (SBSBuilder, SMEBuilder, LabourMarketBuilder)
