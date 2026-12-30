"""Series databases of territorial tables, with territory codes as a dimension.

Unlike the generic bulletin builder (one series per row label), these builders read selected
tables whose rows are territories and resolve every row to a code of ``series/territories.toml``
(:mod:`armstat.territories`), so that the values of a city or a community share one code with the
other databases:

* :class:`PopulationCensusBuilder` (``population_census``) - tables 1.1.1 (present population) and
  1.1.2 (permanent population) of the 2022 census: population by sex for the country, the
  marzes, Yerevan and its districts, the 70 communities with their cities and rural settlements,
  as of the census dates of 2001, 2011 and 2022 (2001 and 2011 recomputed for the boundaries of
  2022); and the permanent population by ethnicity (``population_by_ethnicity``): the country by
  sex and urban / rural part from table 5.1 of the census volumes (2011, 2022), Yerevan and the
  marzes from the tables of other series that distribute the census population by ethnicity and
  marz (2001: annex 2 of the 2004 monthly bulletin; 2022: table 8.8 of the 2024 demographic
  handbook);
* :class:`AgriCensusBuilder` (``agri_census_2024``) - table 11 of the 2024 agricultural census:
  holdings engaged in non-agricultural activities (processing, trade, agritourism) for the country,
  the marzes, the 70 communities, Yerevan and its districts;
* :class:`MarzesBuilder` (``marzes_in_figures``) and :class:`HousingBuilder` (``housing``) - rule
  driven: a :class:`Measure` names an indicator, the tables (title) and the columns it is read from.

Dimensions: ``territory`` (a code of the reference), ``area`` (total / urban / rural) and, in the
census, ``sex`` and ``ethnicity``. Values are converted to the unit of the indicator (thousand
persons -> persons); the published text stays in ``value_text``.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

from ..territories import AREA_NAMES, TerritoryIndex, area_of, parse_label
from .build import Context, Dimension, Indicator, Obs, SeriesBuilder
from .bulletin import repair_armscii, split_bilingual

log = logging.getLogger(__name__)

_YEAR_RE = re.compile(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)")
_MONTH_RE = re.compile(r"հունվար|փետրվար|մարտ\b|ապրիլ|մայիս|հունիս|հուլիս|օգոստոս|սեպտեմբեր|հոկտեմբեր|"
                       r"նոյեմբեր|դեկտեմբեր|եռամսյակ|կիսամյակ|\bq[1-4]\b|quarter|january|february|march|"
                       r"april|may\b|june|july|august|september|october|november|december", re.I)
_JAN1_RE = re.compile(r"հունվարի\s*1|january\s*1\b|1\s*января|տարեսկզբ|beginning of the year", re.I)
_YEAR_END_RE = re.compile(r"տարեվերջ|end of (?:the )?year|на конец года", re.I)
_BEGIN_RE = re.compile(r"տարեսկզբ|beginning of (?:the )?year|на начало года", re.I)
_THOUSAND_RE = re.compile(r"(?<!\d)1\s?000(?!\s?\d)|հազ|\bths\b|thousand|тыс", re.I)
_PART_RE = re.compile(r"^\s*([աբգդեզէըթ])\)\s*")
_FIRST_PART_RE = re.compile(r"\s+ա\)\s*")
_HINTS = (
    (re.compile(r"վարչական\s+շրջան|administrative\s+district", re.I), "yerevan_district"),
    (re.compile(r"տարածաշրջան", re.I), "region"),
    (re.compile(r"քաղաքներ|քաղաքային\s+(?:բնակավայր|համայնք)|cities|towns|city/town", re.I), "city"),
)
FORMAT_RANK = {"xlsx": 0, "xls": 0, "docx": 1, "doc": 1}

TERRITORY_DIMS = (
    Dimension("territory", "Territory (code of series/territories.toml)", "Տարածք", "Территория"),
    Dimension("area", "Urban / rural part of the territory", "Քաղաքային / գյուղական մաս", "Городская / сельская часть"),
)


def norm_col(label: str | None) -> str:
    """A column header as one line: words hyphenated over lines joined ("տարե- | վերջին")."""
    t = unicodedata.normalize("NFC", label or "").replace("­", "-")
    t = re.sub(r"(?<=[Ա-Ֆա-և])-\s*(?:\|\s*)?(?=[Ա-Ֆա-և])", "", t)
    return " ".join(t.replace("|", " ").split())


def table_hint(title: str) -> str | None:
    for rx, hint in _HINTS:
        if rx.search(title):
            return hint
    return None


class TerritorialBuilder(SeriesBuilder):
    """Common parts: territory and area dimensions, names from the reference."""

    dimensions = TERRITORY_DIMS

    def __init__(self) -> None:
        super().__init__()
        self.idx = TerritoryIndex()
        for code, (en, hy, ru) in AREA_NAMES.items():
            self.add_dim_value("area", code, name_en=en, name_hy=hy, name_ru=ru)

    def territory_value(self, code: str) -> None:
        t = self.idx.get(code)
        parent = t.parent if t.type != "country" else None
        self.add_dim_value("territory", code, name_hy=t.name_hy, name_ru=t.name_ru, name_en=t.name_en,
                           parent_code=parent, note=t.type)

    def walk_rows(self, rows: list[tuple[int, str]], hint: str | None) -> Iterator[tuple[int, str, str, bool]]:
        """(row, territory code, area, rural note) of the rows of one table.

        A marz row sets the marz in which the next rows are looked up; an area row ("գյուղեր",
        "քաղաք", "rural settlements") is the urban / rural part of the last marz, community or
        country above it."""
        within: str | None = None
        parent: str | None = None
        for r, label in rows:
            area = area_of(label)
            if area in ("urban", "rural"):
                if parent:
                    yield r, parent, area, False
                else:
                    self.count("rows_area_without_parent")
                continue
            code = self.idx.resolve(label, hint, within)
            if code is None:
                self.count("rows_not_territory")
                continue
            t = self.idx.get(code)
            if t.type in ("marz", "capital"):
                within = parent = code
            elif t.type == "country":
                within, parent = None, code
            elif t.type == "community":
                parent = code
            yield r, code, "total", parse_label(label).rural


# --------------------------------------------------------------------------- census

CENSUS_DATES = {2001: date(2001, 10, 10), 2011: date(2011, 10, 12), 2022: date(2022, 10, 13)}
_CENSUS_TABLE_RE = re.compile(r"Աղյուսակ\s*1\s*[.․]\s*1\s*[.․]\s*([12])\b")
_SEX = (
    (re.compile(r"տղամարդ|\bman\b|\bmale|мужчин", re.I), "male"),
    (re.compile(r"\bկին\b|կանայք|woman|female|женщин", re.I), "female"),
    (re.compile(r"ընդամենը|total|всего", re.I), "total"),
)

# Ethnicity as published in the census tables (code, names en / hy / ru, pattern). The patterns
# match a label in lower case with words hyphenated over lines joined ("ասորի- ներ"), whole or
# one script of a trilingual label ("Եզդի Yezidi Eзиды"). "Other" is what the table does not list:
# 2001 counts Indians, Persians and Georgians there.
ETHNICITIES = (
    ("armenian", "Armenians", "Հայեր", "Армяне", r"հայ(?:եր)?|armenians?|армяне"),
    ("yezidi", "Yezidis", "Եզդիներ", "Езиды", r"եզդի(?:ներ)?|yezidis?|yazidis?|езиды"),
    ("russian", "Russians", "Ռուսներ", "Русские", r"ռուս(?:ներ)?|russians?|русские"),
    ("assyrian", "Assyrians", "Ասորիներ", "Ассирийцы", r"ասորի(?:ներ)?|assyrians?|асс?ирийцы"),
    ("kurdish", "Kurds", "Քրդեր", "Курды", r"քուրդ|քրդեր|kurds?|курды"),
    ("ukrainian", "Ukrainians", "Ուկրաինացիներ", "Украинцы", r"ուկրաինացի(?:ներ)?|ukrainians?|украинцы"),
    ("greek", "Greeks", "Հույներ", "Греки", r"հույն|հույներ|greeks?|греки"),
    ("georgian", "Georgians", "Վրացիներ", "Грузины", r"վրացի(?:ներ)?|georgians?|грузины"),
    ("persian", "Persians", "Պարսիկներ", "Персы", r"պարսիկ(?:ներ)?|persians?|персы"),
    ("indian", "Indians", "Հնդիկներ", "Индийцы", r"հնդիկ(?:ներ)?|indians?|индийцы"),
    ("other", "Other ethnicities", "Այլ", "Другие",
     r"այլ(?:ք|եր)?(?: ազգություն(?:ներ)?)?|others?(?: ethnicit(?:y|ies)| nationalit(?:y|ies))?|"
     r"другие(?: национальности)?|другое"),
    ("refused", "Refused to answer", "Հրաժարվել են պատասխանել", "Отказались отвечать",
     r"հրաժարվել են պատասխանել|refused to answer|отказались (?:отвечать|ответить)"),
)
_ETHNICITY_RES = tuple((code, re.compile(p)) for code, _en, _hy, _ru, p in ETHNICITIES)
# a row heading the rows below it: "Տղամարդ Men Мужчины", "Ք ա ղ ա ք" (letters spaced out)
_ETHNICITY_GROUPS = (
    (re.compile(r"տղամարդ|\bmen\b|\bmales?\b|мужчин"), "sex", "male"),
    (re.compile(r"\bկին\b|կանայք|\bwomen\b|\bfemales?\b|женщин"), "sex", "female"),
    (re.compile(r"^քաղաք(?:ային|ներ)?\b|^urban\b|^город"), "area", "urban"),  # "Քաղաքային / Urban / Городское"
    (re.compile(r"^գյուղ(?:ական|եր)?\b|^rural\b|^сел[оь]"), "area", "rural"),
)
_ETH_TOTAL_RE = re.compile(r"ընդամենը|\btotal\b|всего")
_AGE_FROM_ZERO_RE = re.compile(r"(?<![\d-])0\s*-\s*[49](?!\d)")  # an age group "0 - 9": the whole population
_LETTER_HYPHEN_RE = re.compile(r"(?<=[^\W\d_])[-\u00ad]\s*(?=[^\W\d_])")
_LABEL_TAIL_RE = re.compile(r"[\s\d*.,:;()\[\]/]+$")
# series whose tables are searched for the population by ethnicity (population_census_marz: the
# volumes of the marzes and Yerevan from the census section of the site); the SQL filter keeps the
# tables with a Yezidi row or column, or with rows "Հայ" and "Ռուս" (the marzes of 2011 where only
# Armenians, Russians and others are listed)
ETHNICITY_SERIES = ("population_census", "population_census_marz", "demographic_handbook", "sv")
_ETH_TEXT = "lower(coalesce(t.title, '') || ' ' || coalesce(t.header_text, '') || ' ' || coalesce(t.row_labels, ''))"
_ETHNICITY_SQL = (
    f"t.n_numbers > 0 AND (regexp_matches({_ETH_TEXT}, 'եզդի|yezid|(^|[^а-яёa-z])[еe]зид')"  # not "президент"
    f" OR (regexp_matches({_ETH_TEXT}, '(^|[^ա-և])հայ(եր)?([^ա-և]|$)|\\barmenians?\\b|армяне')"
    f" AND regexp_matches({_ETH_TEXT}, '(^|[^ա-և])ռուս(ներ)?([^ա-և]|$)|\\brussians?\\b|русские')))")


def _script(ch: str) -> str | None:
    o = ord(ch)
    if 0x531 <= o <= 0x58F:
        return "hy"
    if 0x400 <= o <= 0x4FF:
        return "ru"
    if ch.isascii() and ch.isalpha():
        return "en"
    return None


def _unspace(text: str) -> str:
    """Join letters spaced out in a heading: "Ք ա ղ ա ք U r b a n Город" -> "Քաղաք Urban Город"."""
    out: list[str] = []
    run: list[str] = []

    def flush() -> None:
        out.extend(["".join(run)] if len(run) >= 3 else run)
        run.clear()

    for tok in text.split():
        s = _script(tok[0]) if len(tok) <= 2 and tok.isalpha() else None
        if s and run and _script(run[0][0]) != s:
            flush()
        if s:
            run.append(tok)
        else:
            flush()
            out.append(tok)
    flush()
    return " ".join(out)


def eth_norm(label: str | None) -> str:
    """A label of an ethnicity table in lower case, hyphenated words and spaced letters joined."""
    t = unicodedata.normalize("NFC", label or "").lower()
    t = _LETTER_HYPHEN_RE.sub("", t)
    t = re.sub(r"e(?=[а-яё])", "е", _unspace(t))  # "Eзиды": a Latin E
    return _LABEL_TAIL_RE.sub("", " ".join(t.split()))


def ethnicity_of(label: str | None) -> str | None:
    """Code of an ethnicity row or column label ("եզդի- ներ", "Եզդի Yezidi Eзиды"), or None."""
    t = eth_norm(label)
    if not t:
        return None
    parts: dict[str, list[str]] = {}
    for tok in t.split():
        s = next((_script(c) for c in tok if _script(c)), None)
        if s:
            parts.setdefault(s, []).append(tok)
    for cand in (t, *(" ".join(v) for v in parts.values())):
        for code, rx in _ETHNICITY_RES:
            if rx.fullmatch(cand):
                return code
    return None


def ethnicity_group(label: str | None) -> tuple[str, str] | None:
    """("sex", "male") / ("area", "urban") ... for a row heading a group of ethnicity rows."""
    t = eth_norm(label)
    for rx, dim, value in _ETHNICITY_GROUPS:
        if rx.search(t):
            return dim, value
    return None


def parse_count(cell: dict) -> float | None:
    """A count of persons from a cell: its number when whole and not negative. The extraction reads
    "2 932 731" and the comma thousand separators of "3,018,854" and "387,501" (2011 volume)."""
    v = cell.get("number")
    return v if v is not None and float(v).is_integer() and v >= 0 else None


class PopulationCensusBuilder(TerritorialBuilder):
    """Population by sex and communities: tables 1.1.1 / 1.1.2 of the 2022 census; the population
    by ethnicity of the country, Yerevan and the marzes."""

    code = "population_census"
    DIMS = ("territory", "area", "sex")
    dimensions = TERRITORY_DIMS + (Dimension("sex", "Sex", "Սեռ", "Пол"),
                                   Dimension("ethnicity", "Ethnicity (nationality) declared at the census",
                                             "Ազգություն", "Национальность"))
    indicators = (
        Indicator("population_permanent", "Permanent (de jure) population, persons", "Մշտական բնակչության թվաքանակ",
                  "Численность постоянного населения", unit="persons", measure="level", frequency="irregular",
                  dimensions=DIMS, description_en="Census table 1.1.2; as of the census date (period_end)."),
        Indicator("population_present", "Present (de facto) population, persons", "Առկա բնակչության թվաքանակ",
                  "Численность наличного населения", unit="persons", measure="level", frequency="irregular",
                  dimensions=DIMS, description_en="Census table 1.1.1; as of the census date (period_end)."),
        Indicator("population_by_ethnicity", "Permanent (de jure) population by ethnicity, persons",
                  "Մշտական բնակչությունն ըստ ազգության", "Постоянное население по национальности",
                  unit="persons", measure="level", frequency="irregular", dimensions=(*DIMS, "ethnicity"),
                  description_en="Census results as of the census date (period_end): the country by sex and "
                                 "urban / rural part (table 5.1 of the census volumes), Yerevan and the marzes "
                                 "(tables of the bulletin and the demographic handbook). ethnicity = total is the "
                                 "population of the table; 'other' covers what the table does not list."),
    )
    TABLES = {"1": "population_present", "2": "population_permanent"}

    def __init__(self) -> None:
        super().__init__()
        for code, en, hy, ru in (("total", "Both sexes", "Ընդամենը", "Оба пола"), ("male", "Male", "Տղամարդ", "Мужчины"),
                                 ("female", "Female", "Կին", "Женщины")):
            self.add_dim_value("sex", code, name_en=en, name_hy=hy, name_ru=ru)
        self.add_dim_value("ethnicity", "total", name_en="All ethnicities", name_hy="Ընդամենը",
                           name_ru="Все национальности")
        for code, en, hy, ru, _p in ETHNICITIES:
            self.add_dim_value("ethnicity", code, name_en=en, name_hy=hy, name_ru=ru)

    def collect(self, ctx: Context) -> Iterator[Obs]:
        tables = []
        for t in ctx.tables("d.text_script = 'hy' AND d.format <> 'pdf' AND t.n_numbers > 0"):
            m = _CENSUS_TABLE_RE.search(t["title"] or "")
            if m:
                t["indicator"] = self.TABLES[m.group(1)]
                tables.append(t)
        self.count("tables", len(tables))
        cells: dict[int, list[dict]] = defaultdict(list)
        for o in ctx.staging_observations(tables) if tables else []:
            cells[o["table_id"]].append(o)
        for t in tables:
            yield from self._table(t, cells.get(t["table_id"], []))
        yield from self._ethnicity(ctx)

    # ---------------------------------------------------------------- population by ethnicity
    def _ethnicity(self, ctx: Context) -> Iterator[Obs]:
        """The tables with a Yezidi row or column in :data:`ETHNICITY_SERIES`, read from their cells
        (the census volume of 2011 writes "3,018,854", which the observations miss)."""
        tables = [t for s in ETHNICITY_SERIES for t in ctx.tables(_ETHNICITY_SQL, series_code=s)]
        cells: dict[int, list[dict]] = defaultdict(list)
        for c in ctx.staging_cells(tables) if tables else []:
            cells[c["table_id"]].append(c)
        # a group (territory x area x sex of one file) is kept when its ethnicities add up to its
        # total: a page lost, a row not recognised or a header lost by the extraction drops it
        groups: dict[tuple, dict[str, tuple[tuple, Obs]]] = defaultdict(dict)
        state: dict = {}
        prev: tuple | None = None
        for t in sorted(tables, key=lambda x: (x["sha256"], x["table_no"])):
            if prev != (t["sha256"], t["table_no"] - 1):
                state = {}  # groups ("Տղամարդ" / "Քաղաք") continue on the next page of the same file only
            prev = (t["sha256"], t["table_no"])
            obs = list(self._ethnicity_table(t, cells.get(t["table_id"], []), state))
            if obs:
                self.count("ethnicity_tables")
            rank = (t["format"] == "pdf", t["text_script"] not in ("hy", "mixed"))
            for ob in obs:
                g = (t["sha256"], ob.pub_id, ob.period_end, ob.dims["territory"], ob.dims["area"], ob.dims["sex"])
                groups[g].setdefault(ob.dims["ethnicity"], (rank, ob))
        # one value per release: Word / Excel before PDF, the Armenian file before a translation
        best: dict[tuple, tuple[tuple, Obs]] = {}
        for members in groups.values():
            total = members.get("total")
            parts = sum(ob.value for e, (_r, ob) in members.items() if e != "total")
            if total is None or abs(total[1].value - parts) > 2:
                self.count("ethnicity_groups_not_adding_up")
                continue
            for rank, ob in members.values():
                key = (tuple(sorted(ob.dims.items())), ob.period_end, ob.pub_id)
                if key not in best or rank < best[key][0]:
                    best[key] = (rank, ob)
        for code in {ob.dims["territory"] for _r, ob in best.values()}:
            self.territory_value(code)
        self.count("obs_population_by_ethnicity", len(best))
        yield from (ob for _r, ob in best.values())

    def _census_date(self, t: dict) -> date | None:
        """The census of a table: a census year in its title or the title of its publication,
        otherwise the last census before the publication (a handbook table without the year)."""
        for text in (t["title"], t.get("pub_title_hy"), t.get("pub_title_en")):
            for y in _YEAR_RE.findall(text or ""):
                if int(y) in CENSUS_DATES:
                    return CENSUS_DATES[int(y)]
        published = t.get("published_date")
        before = [y for y in CENSUS_DATES if published and y < published.year]
        return CENSUS_DATES[max(before)] if before else None

    def _volume_territory(self, t: dict) -> str:
        """The territory of a census volume: a marz or Yerevan named in the publication title
        (the volumes of the marzes), otherwise the country."""
        titles = " ".join(x for x in (t.get("pub_title_hy"), t.get("pub_title_en")) if x).lower()
        found = {m.code for m in self.idx.territories if m.type in ("marz", "capital")
                 if any(n and n.lower() in titles for n in (m.name_hy, m.name_en, m.name_ru))}
        return found.pop() if len(found) == 1 else "AM"

    @staticmethod
    def _first_col_is_sum(grid: dict, data_cols: list[int], first: int) -> bool:
        """True when, in the rows with a value in every data column, the first column is the sum of
        the others (the total of a table whose header went into its title)."""
        if len(data_cols) < 3:
            return False
        checked = 0
        for r in sorted({r for r, _c in grid if r >= first}):
            vals = [parse_count(grid[(r, c)]) if (r, c) in grid else None for c in data_cols]
            if any(v is None for v in vals):
                continue
            if abs(vals[0] - sum(vals[1:])) > 1:
                return False
            checked += 1
        return checked >= 2

    def _ethnicity_table(self, t: dict, cells: list[dict], state: dict) -> Iterator[Obs]:
        """Observations of one table: ethnicities in the rows and territories (or the total of a
        census volume) in the columns, or ethnicities in the columns and territories in the rows."""
        if not cells:
            return
        grid = {(c["row"], c["col"]): c for c in cells}
        numeric_rows = Counter(r for (r, col), c in grid.items() if col > 0 and parse_count(c) is not None)
        data_rows = [r for r, n in numeric_rows.items() if n >= 2]
        if not data_rows:
            return
        first = min(data_rows)
        # the lowest header cell above each column ("ք. Երևան c.Yerevan" under "of which by marzes")
        header: dict[int, tuple[int, str, int, int]] = {}
        for (r, col), c in grid.items():
            if r >= first or not (c.get("text") or "").strip():
                continue
            span = max(c.get("col_span") or 1, 1)
            for cc in range(col, col + span):
                if cc not in header or r > header[cc][0]:
                    header[cc] = (r, c["text"], col, span)
        data_cols = sorted({col for (r, col), c in grid.items() if r >= first and col > 0
                            and parse_count(c) is not None})
        # a lowest header spanning several columns names the first one only ("Հայեր" over the
        # columns of all ethnicities when the extraction lost the other headers)
        col_label = {col: h[1] if h[3] == 1 or h[2] == col else ""
                     for col in data_cols for h in [header.get(col, (0, "", col, 1))]}
        row_label: dict[int, str] = {}
        carry = ""
        for r in range(first, max(r for r, _c in grid) + 1):
            if (r, 0) not in grid:
                continue
            lbl = f"{carry} {grid[(r, 0)].get('text') or ''}".strip()
            carry = ""
            if (not numeric_rows.get(r) and lbl and not ethnicity_of(lbl) and not ethnicity_group(lbl)
                    and not _ETH_TOTAL_RE.search(eth_norm(lbl))):
                carry = lbl  # "Հրաժարվել են" | "պատասխանել": a label wrapped over two rows
                continue
            row_label[r] = lbl
        eth_rows = {r: e for r, lbl in row_label.items() if (e := ethnicity_of(lbl))}
        eth_cols = {col: e for col, lbl in col_label.items() if (e := ethnicity_of(lbl))}
        d = self._census_date(t)
        if d is None:
            self.count("ethnicity_tables_without_census")
            return
        src = (t["pub_id"], t["sha256"], t["sheet_name"] or str(t["table_no"]))

        def obs(r: int, col: int, dims: dict) -> Obs | None:
            c = grid.get((r, col))
            v = parse_count(c) if c else None
            if v is None:
                return None
            return Obs("population_by_ethnicity", dims, "date", d, d, v, src[0], src[1], src[2], r, col, c.get("text"))

        if len(eth_rows) >= 4 and len(eth_cols) < 2:
            terr_cols = {}
            for col, lbl in col_label.items():
                code = self.idx.resolve(norm_col(lbl))
                if code and self.idx.get(code).type in ("country", "marz", "capital"):
                    terr_cols[col] = code
            volume = self._volume_territory(t)
            if len(terr_cols) < 3:
                totals = [col for col, lbl in col_label.items() if _ETH_TOTAL_RE.search(eth_norm(lbl))]
                # a page whose header went into the title ("Տ ա ր ի ք ը ... Ընդամենը ... 0 - 9 ...") or
                # lost "Ընդամենը": the first column is the total when it is the sum of the age groups
                heads = [h[1] for h in header.values()] + [t["title"] or ""]
                whole = any(_AGE_FROM_ZERO_RE.search(lbl) for lbl in heads)
                if not totals and whole and self._first_col_is_sum(grid, data_cols, first):
                    totals = data_cols[:1]
                    self.count("ethnicity_total_column_by_sum")
                if not (totals and whole):
                    self.count("ethnicity_tables_not_whole_population")  # aged 6+, 15+ ...
                    return
                terr_cols = {totals[0]: volume}
            for r, lbl in sorted(row_label.items()):
                if r in eth_rows:
                    eth = eth_rows[r]
                elif grp := ethnicity_group(lbl):
                    if grp[0] == "area":
                        state.update(area=grp[1], sex="total")
                    else:
                        state["sex"] = grp[1]
                    eth = "total"
                elif _ETH_TOTAL_RE.search(eth_norm(lbl)) or self.idx.resolve(norm_col(lbl)) in ("AM", volume):
                    state.update(area="total", sex="total")
                    eth = "total"
                else:
                    self.count("ethnicity_rows_unknown")
                    continue
                for col, code in terr_cols.items():
                    ob = obs(r, col, {"territory": code, "area": state.get("area", "total"),
                                      "sex": state.get("sex", "total"), "ethnicity": eth})
                    if ob:
                        yield ob
        elif len(eth_cols) >= 4 and len(eth_rows) < 2:
            for col, lbl in col_label.items():
                if col not in eth_cols and _ETH_TOTAL_RE.search(eth_norm(lbl)):
                    eth_cols[col] = "total"
            before = self.stats.get("rows_not_territory", 0)
            rows = list(self.walk_rows([(r, norm_col(lbl)) for r, lbl in sorted(row_label.items())], None))
            # rows of the tables by ethnicity (years of births, deaths ...) apart from the census tables
            self.count("ethnicity_rows_not_territory", self.stats.get("rows_not_territory", 0) - before)
            self.stats["rows_not_territory"] = before
            if len(rows) < 3:
                self.count("ethnicity_tables_without_territories")
                return
            for r, code, area, _rural in rows:
                for col, eth in eth_cols.items():
                    ob = obs(r, col, {"territory": code, "area": area, "sex": "total", "ethnicity": eth})
                    if ob:
                        yield ob
        else:
            self.count("ethnicity_tables_unclear")

    def _table(self, t: dict, obs: list[dict]) -> Iterator[Obs]:
        cols: dict[int, tuple[str, date]] = {}
        for o in obs:
            if o["col"] in cols:
                continue
            label = o["col_label"] or ""
            years = [int(y) for y in _YEAR_RE.findall(label)]
            sex = next((s for rx, s in _SEX if rx.search(label)), None)
            if len(years) == 1 and years[0] in CENSUS_DATES and sex:
                cols[o["col"]] = (sex, CENSUS_DATES[years[0]])
        labels = {}
        for o in obs:
            labels.setdefault(o["row"], o["row_label"] or "")
        by_row: dict[int, list[dict]] = defaultdict(list)
        for o in obs:
            by_row[o["row"]].append(o)
        villages: dict[str, list[int]] = defaultdict(list)  # "գ. Ոսկեհատ": the rural part of its community
        community = None
        out_rows = []
        for r, code, area, rural in self.walk_rows(sorted(labels.items()), None):
            out_rows.append((r, code, area))
            if rural:
                out_rows.append((r, code, "rural"))  # "Ալագյազի համայնք (գյուղական բնակավայրեր)"
        resolved = {r for r, *_ in out_rows}
        for r, label in sorted(labels.items()):  # villages listed one by one under a community
            if r in resolved:
                if any(c for rr, c, _a in out_rows if rr == r and self.idx.get(c).type == "community"):
                    community = next(c for rr, c, _a in out_rows if rr == r)
                continue
            if parse_label(label).kind == "village" and community:
                villages[community].append(r)
        for comm, rows in villages.items():
            if len(rows) == 1:
                out_rows.append((rows[0], comm, "rural"))
            else:
                self.count("communities_with_several_village_rows")
        for r, code, area in out_rows:
            self.territory_value(code)
            for o in by_row[r]:
                if o["col"] not in cols or o["value"] is None:
                    continue
                sex, d = cols[o["col"]]
                self.count("obs")
                yield Obs(t["indicator"], {"territory": code, "area": area, "sex": sex}, "date", d, d,
                          float(o["value"]), t["pub_id"], t["sha256"], t["sheet_name"] or str(t["table_no"]),
                          o["row"], o["col"], o["value_text"])


# --------------------------------------------------------------------------- rule-driven handbooks

@dataclass(frozen=True)
class Measure:
    """An indicator read from the tables whose (inherited) title matches ``title``.

    ``subject`` must match the column header or, when no measure matches the header, the title;
    ``column`` (optional) must match the header and ``exclude`` must not. ``period``: ``year``
    (annual flow or average), ``year_end`` (stock at the end of the year), ``jan1`` (stock as of
    1 January); a stock column saying "as of January 1" / "at the end of the year" wins."""

    code: str
    name_en: str
    name_hy: str
    name_ru: str
    unit: str
    title: re.Pattern
    subject: re.Pattern
    period: str = "year"
    column: re.Pattern | None = None
    exclude: re.Pattern | None = None
    thousands: re.Pattern | None = None  # values in thousands (by the header) are multiplied by 1000

    def indicator(self, frequency: str = "annual") -> Indicator:
        return Indicator(self.code, self.name_en, self.name_hy, self.name_ru, unit=self.unit, measure="level",
                         frequency=frequency, dimensions=("territory", "area"))


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_TH_M2 = _rx(r"հազ\.?\s*(?:քառ|մ2|մ²)|thousand\s+(?:sq|square|m2)|ths\.?\s*m2|тыс\.?\s*кв")


_GAS_TITLE = _rx(r"գազաֆիկացված|գազի\s+փողոցային|gas\s+network|gasified")
_PRICE_TITLE = _rx(r"բնակարանների.{0,80}շուկայական\s+միջին\s+գներ|market\s+prices\s+of\s+(?:the\s+)?"
                   r"(?:multiple\s+dwelling.s\s+)?apartments")
_PRICE_SUBJECT = _rx(r"(?:1|մեկ)\s*(?:մ2|մ²|քառ\.?\s*մ)|per\s+1\s*m|1\s*m2|շուկայական\s+միջին\s+գներ|market\s+prices")
_NETWORK = _rx(r"միագիծ\s+երկարություն|single\s+length|length\s+of\s+the\s+street")
_GASIFIED = _rx(r"գազաֆիկացված\s+բնակարան|gasified\s+apartments")
_NEW = _rx(r"գործարկվել|is\s+gasified\s+in|put\s+into")
_END = _rx(r"տարեվերջ|end\s+of\s+(?:the\s+)?year")

GAS_MEASURES = (
    Measure("gas_network_km", "Length of the street gas network at the end of the year, km",
            "Գազի փողոցային ցանցի միագիծ երկարությունը տարեվերջին, կմ",
            "Одиночная протяжённость уличной газовой сети на конец года, км", "km",
            _GAS_TITLE, _NETWORK, "year_end", column=_END),
    Measure("gas_network_new_km", "Street gas network put into operation during the year, km",
            "Գործարկված գազի փողոցային ցանց, կմ", "Введено уличной газовой сети за год, км", "km",
            _GAS_TITLE, _NETWORK, "year", column=_NEW),
    Measure("gasified_dwellings", "Gasified apartments and dwelling houses at the end of the year",
            "Գազաֆիկացված բնակարանների և բնակելի տների քանակը տարեվերջին",
            "Газифицированные квартиры и жилые дома на конец года", "units",
            _GAS_TITLE, _GASIFIED, "year_end", column=_END),
    Measure("gasified_dwellings_new", "Apartments and dwelling houses gasified during the year",
            "Տարվա ընթացքում գազաֆիկացված բնակարաններ և բնակելի տներ",
            "Газифицировано квартир и жилых домов за год", "units",
            _GAS_TITLE, _GASIFIED, "year", column=_NEW),
)
PRICE_MEASURE = Measure(
    "apartment_price_m2", "Average market price of 1 m² of apartments in multi-apartment buildings, drams",
    "Բազմաբնակարան շենքերի բնակարանների 1 քառ. մ մակերեսի շուկայական միջին գինը, դրամ",
    "Средняя рыночная цена 1 кв. м квартир в многоквартирных домах, драмов", "amd",
    _PRICE_TITLE, _PRICE_SUBJECT, "year", exclude=_rx(r"հող|land|տների|houses"),
    thousands=_rx(r"հազ\.?\s*դրամ|thousand\s+drams?|тыс\.?\s*драм"))
POPULATION_MEASURE = Measure(
    "population_permanent", "Permanent (de jure) population, persons", "Մշտական բնակչության թվաքանակ",
    "Численность постоянного населения", "persons",
    _rx(r"."), _rx(r"մշտական\s+բնակչ|de\s?jure\s*population|permanent\s+population"), "jan1",
    exclude=_rx(r"խտություն|density|%|տեսակարար|աճ|բնական|ծն|մահ|միգր|per\s|հաշվով|growth|share|միջին|average|"
                r"տղամարդ|\bկին|կանայք|\bmale|female|\bmen\b|women|տարիք|տարեկան|\bage|խմբավոր|grouping"),
    thousands=_THOUSAND_RE)


class RuleBuilder(TerritorialBuilder):
    """Indicators of a handbook read by :class:`Measure` rules."""

    measures: tuple[Measure, ...] = ()
    frequency = "annual"

    def __init__(self) -> None:
        super().__init__()
        seen: dict[str, Indicator] = {}
        for m in self.measures:
            seen.setdefault(m.code, m.indicator(self.frequency))
        self.indicators = tuple(seen.values())

    # ---------------------------------------------------------------- tables
    def _titles(self, tables: list[dict]) -> None:
        """Armenian titles; parts "բ) քաղաքներ" of a table split in parts get the title of part ա)."""
        group: dict[str, str | None] = {}
        for t in sorted(tables, key=lambda x: (x["sha256"], x["table_no"])):
            title = repair_armscii(t["title"] or t["caption"] or "") or ""
            if t["text_script"] == "mixed":
                title = split_bilingual(title)[0] or title
            title = " ".join(title.split())
            base = group.get(t["sha256"])
            m = _PART_RE.match(title)
            if m and m.group(1) != "ա" and base:
                t["eff_title"] = f"{base} {title}"
                t["part"] = title
            else:
                first = _FIRST_PART_RE.search(title)
                group[t["sha256"]] = title[:first.start()] if first else None
                t["eff_title"] = title
                t["part"] = title[first.end():] if first else None

    def collect(self, ctx: Context) -> Iterator[Obs]:
        tables = [t for t in ctx.tables("d.text_script IN ('hy', 'mixed') AND t.n_numbers > 0")
                  if t["format"] in FORMAT_RANK]
        self._titles(tables)
        chosen = [t for t in tables if any(m.title.search(t["eff_title"]) for m in self.measures)]
        self.count("tables_read", len(chosen))
        best: dict[tuple, tuple[tuple, Obs]] = {}
        for i in range(0, len(chosen), 300):
            batch = chosen[i:i + 300]
            cells: dict[int, list[dict]] = defaultdict(list)
            for o in ctx.staging_observations(batch):
                cells[o["table_id"]].append(o)
            for t in batch:
                for ob, scaled in self._table(t, cells.get(t["table_id"], [])):
                    # one value per release: exact values (persons) before thousands, Excel before Word
                    rank = (scaled, FORMAT_RANK[t["format"]])
                    key = (ob.indicator, ob.dims["territory"], ob.dims["area"], ob.period_start, ob.period_end,
                           ob.pub_id)
                    if key not in best or rank < best[key][0]:
                        best[key] = (rank, ob)
        for code in {ob.dims["territory"] for _r, ob in best.values()}:
            self.territory_value(code)
        counts = Counter(ob.indicator for _r, ob in best.values())
        for k, v in counts.items():
            self.count(f"obs_{k}", v)
        yield from (ob for _r, ob in best.values())

    # ---------------------------------------------------------------- one table
    def _columns(self, t: dict, obs: list[dict]) -> dict[int, list[tuple[Measure, str, tuple]]]:
        title = t["eff_title"]
        measures = [m for m in self.measures if m.title.search(title)]
        part_area = area_of(t.get("part")) if t.get("part") else None
        pub_year = (t["period_end"] or t["published_date"]).year if (t["period_end"] or t["published_date"]) else None
        labels: dict[int, str] = {}
        fractional: set[int] = set()
        for o in obs:
            if o["col"] not in labels or not labels[o["col"]]:
                labels[o["col"]] = o["col_label"] or ""
            if o["value"] is not None and not float(o["value"]).is_integer():
                fractional.add(o["col"])
        out: dict[int, list] = {}
        # two subjects named in the title only ("gas network ... and gasified apartments"): the columns
        # come in blocks, each starting with "at the beginning of the year", in the order of the title
        title_subjects = sorted({m.subject.pattern: m.subject.search(title).start()
                                 for m in measures if m.subject.search(title)}.items(), key=lambda x: x[1])
        block, in_block = 0, False
        col_subject: dict[int, str | None] = {}
        for col in sorted(labels):
            label = norm_col(labels[col])
            if any(m.subject.search(label) for m in measures):
                continue
            if _BEGIN_RE.search(label) and in_block:
                block += 1
            in_block = True
            col_subject[col] = title_subjects[block][0] if block < len(title_subjects) else None
        for col, raw in sorted(labels.items()):
            label = norm_col(raw)
            if _MONTH_RE.search(label):
                self.count("columns_month_or_quarter")
                continue
            own = [m for m in measures if m.subject.search(label)]
            ms = own or [m for m in measures if m.subject.search(title)]
            if not own and len(title_subjects) > 1:
                ms = [m for m in ms if m.subject.pattern == col_subject.get(col)]
                self.count("columns_subject_by_block")
            ms = [m for m in ms if not (m.exclude and (m.exclude.search(label) or m.exclude.search(title)))]
            if any(m.column and m.column.search(label) for m in ms):
                ms = [m for m in ms if m.column is None or m.column.search(label)]
            else:  # "... ըստ քաղաքների տարեվերջին, 2017-2021թթ." with years in the columns
                ms = [m for m in ms if m.column is None or m.column.search(title)]
            if not ms:
                continue
            years = [int(y) for y in _YEAR_RE.findall(label)]
            if len(years) > 1:
                self.count("columns_several_years")
                continue
            if not years:
                years = [int(y) for y in _YEAR_RE.findall(title)][-1:] or ([pub_year] if pub_year else [])
            if not years:
                continue
            y = years[0]
            last_level = norm_col(raw.split("|")[-1]) if "|" in raw else label
            area = area_of(last_level) or part_area or "total"
            entries = []
            for m in ms:
                kind = m.period
                if m.period in ("jan1", "year_end"):
                    if _JAN1_RE.search(label) or (not _YEAR_END_RE.search(label) and _JAN1_RE.search(title)):
                        kind = "jan1"
                    elif _YEAR_END_RE.search(label) or _YEAR_END_RE.search(title):
                        kind = "year_end"
                if kind == "jan1":
                    period = ("date", date(y, 1, 1), date(y, 1, 1))
                elif kind == "year_end":
                    period = ("date", date(y, 12, 31), date(y, 12, 31))
                else:
                    period = ("year", date(y, 1, 1), date(y, 12, 31))
                scale = 1000.0 if m.thousands and (m.thousands.search(label) or m.thousands.search(t["unit"] or "")
                                                   or m.thousands.search(title)) else 1.0
                if scale == 1.0 and m.unit == "persons" and col in fractional:
                    scale = 1000.0  # "44.9" persons: thousands without a unit
                    self.count("population_thousands_inferred")
                entries.append((m, area, period, scale))
            out[col] = entries
        return out

    def _table(self, t: dict, obs: list[dict]) -> Iterator[tuple[Obs, bool]]:
        """(observation, published in thousands) of one table."""
        if not obs:
            return
        if t.get("part") and _PART_RE.match(t["part"]) and area_of(t["part"]) is None:
            self.count("tables_part_not_area")
            return
        cols = self._columns(t, obs)
        if not cols:
            self.count("tables_without_columns")
            return
        labels: dict[int, str] = {}
        for o in obs:
            if o["row"] not in labels:
                labels[o["row"]] = repair_armscii(o["row_label"] or o.get("row_label_alt") or "") or ""
        by_row: dict[int, list[dict]] = defaultdict(list)
        for o in obs:
            by_row[o["row"]].append(o)
        hint = table_hint(t["eff_title"])
        rows = list(self.walk_rows(sorted(labels.items()), hint))
        named = sum(1 for lbl in labels.values() if lbl.strip())
        if named and len({r for r, *_ in rows}) < 0.5 * named:
            # several tables in one sheet ("Appendix 5": cities with their consumers by kind) or a
            # breakdown that is not territorial: the title does not describe the rows
            self.count("tables_mostly_not_territories")
            return
        for r, code, row_area, _rural in rows:
            city_like = self.idx.get(code).type in ("city", "capital", "yerevan_district")
            for o in by_row[r]:
                if o["col"] not in cols or o["value"] is None:
                    continue
                for m, col_area, (ptype, start, end), scale in cols[o["col"]]:
                    if row_area != "total" and col_area != "total":
                        continue  # "rural" row x "urban" column
                    area = row_area if row_area != "total" else col_area
                    if city_like and area != "total":
                        continue  # the urban part of a city is the city
                    v = float(o["value"])
                    yield Obs(m.code, {"territory": code, "area": area}, ptype, start, end, round(v * scale, 6),
                              t["pub_id"],
                              t["sha256"], t["sheet_name"] or str(t["table_no"]), o["row"], o["col"],
                              o["value_text"]), scale != 1.0


class MarzesBuilder(RuleBuilder):
    """Marzes of Armenia and Yerevan city in figures: city tables (population, apartment prices,
    gasification)."""

    code = "marzes_in_figures"
    measures = (POPULATION_MEASURE, PRICE_MEASURE, *GAS_MEASURES)


HOUSING_MEASURES = (
    Measure("housing_stock_m2", "Housing stock (total floor area) at the end of the year, m²",
            "Բնակարանային ֆոնդի ընդհանուր մակերեսը տարեվերջին, քառ. մ",
            "Жилищный фонд (общая площадь) на конец года, кв. м", "m2",
            _rx(r"^բնակարանային\s+ֆոնդն?\s+ըստ"), _rx(r"."), "year_end", thousands=_TH_M2),
    Measure("multiapartment_dwellings", "Apartments in multi-apartment buildings at the end of the year",
            "Բազմաբնակարան շենքերի բնակարանների քանակը տարեվերջին",
            "Квартиры в многоквартирных домах на конец года", "units",
            _rx(r"բազմաբնակարան\s+շենքերի\s+բնակարանների\s+քանակն?\s+(?:և|ու)\s+ընդհանուր\s+մակերես"),
            _rx(r"բնակարանների\s+քանակ"), "year_end"),
    Measure("multiapartment_area_m2", "Total area of apartments in multi-apartment buildings at the end of the year, m²",
            "Բազմաբնակարան շենքերի բնակարանների ընդհանուր մակերեսը տարեվերջին, քառ. մ",
            "Общая площадь квартир в многоквартирных домах на конец года, кв. м", "m2",
            _rx(r"բազմաբնակարան\s+շենքերի\s+բնակարանների\s+քանակն?\s+(?:և|ու)\s+ընդհանուր\s+մակերես"),
            _rx(r"ընդհանուր\s+մակերես"), "year_end", thousands=_TH_M2),
    Measure("houses", "Dwelling houses (detached) at the end of the year", "Բնակելի տների քանակը տարեվերջին",
            "Жилые дома (особняки) на конец года", "units",
            _rx(r"^բնակելի\s+տների\s+քանակն?\s+(?:և|ու)\s+ընդհանուր\s+մակերես"), _rx(r"քանակ"), "year_end"),
    Measure("houses_area_m2", "Total area of dwelling houses (detached) at the end of the year, m²",
            "Բնակելի տների ընդհանուր մակերեսը տարեվերջին, քառ. մ",
            "Общая площадь жилых домов (особняков) на конец года, кв. м", "m2",
            _rx(r"^բնակելի\s+տների\s+քանակն?\s+(?:և|ու)\s+ընդհանուր\s+մակերես"), _rx(r"մակերես"), "year_end", thousands=_TH_M2),
    PRICE_MEASURE,
    *GAS_MEASURES,
)


class HousingBuilder(RuleBuilder):
    """Housing stock and communal economy: housing stock and gasification by marzes with their urban
    and rural parts, by cities; apartment prices by cities."""

    code = "housing"
    measures = HOUSING_MEASURES


# --------------------------------------------------------------------------- agricultural census

_TABLE_11_RE = re.compile(r"(?:Աղյուսակ|Table|Таблица)\s*11(?!\d)")
_AGRITOURISM_RE = re.compile(r"ագրոտուրիզմ|agrot\w*urism|агротуризм", re.I)
_TOTAL_TAIL_RE = re.compile(r",\s*(?:ընդամենը|total|всего)\s*$", re.I)
_CENSUS_LANG_RANK = {"hy": 0, "en": 1, "ru": 2}


class AgriCensusBuilder(TerritorialBuilder):
    """Table 11 of the 2024 agricultural census: holdings engaged in non-agricultural activities.

    Every volume (the country, Yerevan, a marz) is one Excel sheet per language: its first row is the
    territory of the volume, the rows below are the parts of it. The columns are known by the row of
    their numbers (1 ... 5) and by the agritourism in the heads of the last two."""

    code = "agri_census_2024"
    dimensions = (TERRITORY_DIMS[0],
                  Dimension("activity", "Non-agricultural activity of the holding",
                            "Տնտեսության ոչ գյուղատնտեսական գործունեություն", "Несельскохозяйственная деятельность хозяйства"),
                  Dimension("status", "Legal status of the holding", "Տնտեսության իրավական կարգավիճակ",
                            "Юридический статус хозяйства"))
    indicators = (
        Indicator("holdings_non_agricultural", "Holdings engaged in non-agricultural activities",
                  "Ոչ գյուղատնտեսական գործունեությամբ զբաղված տնտեսություններ",
                  "Хозяйства, занятые несельскохозяйственной деятельностью", unit="units", measure="level",
                  frequency="irregular", dimensions=("territory", "activity", "status"),
                  description_en="Census table 11, 11.10.2023-10.10.2024. A holding with several activities is counted "
                                 "in each of them, so the activities add up to more than the total. Of the holdings "
                                 "with legal status only those engaged in agritourism are published."),
    )
    COLUMNS = {1: ("total", "individual"), 2: ("processing", "individual"), 3: ("trade", "individual"),
               4: ("agritourism", "individual"), 5: ("agritourism", "legal")}
    PERIOD = ("period", date(2023, 10, 11), date(2024, 10, 10))
    #: type of the volume's territory -> hint for the rows below it
    PARTS = {"country": "marz", "capital": "yerevan_district", "marz": "community"}

    def __init__(self) -> None:
        super().__init__()
        self.dim_values.pop("area", None)
        for dim, values in {
            "activity": (("total", "Any non-agricultural activity", "Ցանկացած ոչ գյուղատնտեսական գործունեություն",
                          "Любая несельскохозяйственная деятельность"),
                         ("processing", "Processing industry", "Մշակող արդյունաբերություն", "Обрабатывающая промышленность"),
                         ("trade", "Wholesale and retail trade", "Մեծածախ և մանրածախ առևտուր", "Оптовая и розничная торговля"),
                         ("agritourism", "Agritourism", "Ագրոտուրիզմ", "Агротуризм")),
            "status": (("individual", "Without legal status", "Ֆիզիկական անձի կարգավիճակով", "Со статусом физического лица"),
                       ("legal", "With legal status", "Իրավաբանական անձի կարգավիճակով", "Со статусом юридического лица")),
        }.items():
            for code, en, hy, ru in values:
                self.add_dim_value(dim, code, name_en=en, name_hy=hy, name_ru=ru)

    def collect(self, ctx: Context) -> Iterator[Obs]:
        tables = [t for t in ctx.tables("d.format IN ('xlsx', 'xls') AND t.n_numbers > 0") if _TABLE_11_RE.search(t["title"] or "")]
        self.count("tables", len(tables))
        cells: dict[int, list[dict]] = defaultdict(list)
        for c in ctx.staging_cells(tables) if tables else []:
            cells[c["table_id"]].append(c)
        # the Armenian book gives the value, the English and the Russian ones are compared with it
        best: dict[tuple, Obs] = {}
        for t in sorted(tables, key=lambda t: (t["pub_id"], _CENSUS_LANG_RANK.get(t["text_script"], 3), t["sha256"])):
            for ob in self._table(t, cells[t["table_id"]]):
                key = (ob.pub_id, *sorted(ob.dims.items()))
                if key not in best:
                    best[key] = ob
                    continue
                self.count("values_compared")
                if best[key].value != ob.value:
                    self.count("conflicts")
                    log.warning("%s: %s pub %s: %s <> %s (%s)", self.code, ob.dims, ob.pub_id, best[key].value, ob.value,
                                t["file_name"])
        yield from best.values()

    def _table(self, t: dict, cells: list[dict]) -> Iterator[Obs]:
        rows: dict[int, dict[int, dict]] = defaultdict(dict)
        for c in cells:
            if (c["text"] or "").strip():
                rows[c["row"]][c["col"]] = c
        numbers = next((r for r in sorted(rows) if [rows[r][k]["text"].strip() for k in sorted(rows[r]) if k][:5]
                        == ["1", "2", "3", "4", "5"]), None)
        if numbers is None:
            self.count("tables_without_columns")
            return
        columns = {k: int(rows[numbers][k]["text"]) for k in rows[numbers] if k}
        named = {columns.get(k) for r in rows if r < numbers for k, c in rows[r].items() if k and _AGRITOURISM_RE.search(c["text"])}
        if not {4, 5} <= named:
            self.count("tables_without_columns")
            return
        within: str | None = None
        hint: str | None = None
        found: dict[str, dict[int, float]] = {}
        for r in sorted(r for r in rows if r > numbers):
            values = {columns[k]: self._count_of(c) for k, c in rows[r].items() if k in columns}
            if 0 not in rows[r] or not values or None in values.values():
                continue  # "of which by communities:", the note below the table
            label = _TOTAL_TAIL_RE.sub("", " ".join(rows[r][0]["text"].split()))
            code = self.idx.resolve(label, hint, within if hint != "marz" else None)
            kind = self.idx.get(code).type if code else None
            if kind is None or (within is None and kind not in self.PARTS):
                self.count("rows_not_territory")
                log.warning("%s: row %r of pub %s is not a territory", self.code, label, t["pub_id"])
                continue
            if within is None:
                within, hint = code, self.PARTS[kind]
            self.territory_value(code)
            found[code] = values
            for k, c in rows[r].items():
                if k in columns:
                    activity, status = self.COLUMNS[columns[k]]
                    yield Obs("holdings_non_agricultural", {"territory": code, "activity": activity, "status": status},
                              *self.PERIOD, values[columns[k]], t["pub_id"], t["sha256"],
                              t["sheet_name"] or str(t["table_no"]), c["row"], c["col"], c["text"])
        parts = [v for code, v in found.items() if code != within]
        for n in self.COLUMNS if within else ():
            differs = sum(v[n] for v in parts) != found[within][n]
            self.count("sums_that_differ" if differs else "sums_checked")
            if differs:
                log.warning("%s: column %s of pub %s: the parts do not add up to %s", self.code, n, t["pub_id"], within)

    @staticmethod
    def _count_of(cell: dict) -> float | None:
        """A whole number of holdings ("2.0000000000000004" of a weighted sum is 2), a dash is 0."""
        if re.fullmatch(r"\s*[-–—]\s*", cell["text"] or ""):
            return 0.0
        v = cell["number"]
        return float(round(v)) if v is not None and v >= 0 and abs(v - round(v)) < 1e-6 else None


TERRITORIAL_BUILDERS = (PopulationCensusBuilder, AgriCensusBuilder, MarzesBuilder, HousingBuilder)
