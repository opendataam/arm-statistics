"""Series databases of territorial tables, with territory codes as a dimension.

Unlike the generic bulletin builder (one series per row label), these builders read selected
tables whose rows are territories and resolve every row to a code of ``series/territories.toml``
(:mod:`armstat.territories`), so that the values of a city or a community share one code with the
other databases:

* :class:`PopulationCensusBuilder` (``population_census``) - tables 1.1.1 (present population) and
  1.1.2 (permanent population) of the 2022 census: population by sex for the country, the
  marzes, Yerevan and its districts, the 70 communities with their cities and rural settlements,
  as of the census dates of 2001, 2011 and 2022 (2001 and 2011 recomputed for the boundaries of
  2022);
* :class:`MarzesBuilder` (``marzes_in_figures``) and :class:`HousingBuilder` (``housing``) - rule
  driven: a :class:`Measure` names an indicator, the tables (title) and the columns it is read from.

Dimensions: ``territory`` (a code of the reference), ``area`` (total / urban / rural) and, in the
census, ``sex``. Values are converted to the unit of the indicator (thousand persons -> persons);
the published text stays in ``value_text``.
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


class PopulationCensusBuilder(TerritorialBuilder):
    """Population by sex and communities: tables 1.1.1 / 1.1.2 of the 2022 census."""

    code = "population_census"
    DIMS = ("territory", "area", "sex")
    dimensions = TERRITORY_DIMS + (Dimension("sex", "Sex", "Սեռ", "Пол"),)
    indicators = (
        Indicator("population_permanent", "Permanent (de jure) population, persons", "Մշտական բնակչության թվաքանակ",
                  "Численность постоянного населения", unit="persons", measure="level", frequency="irregular",
                  dimensions=DIMS, description_en="Census table 1.1.2; as of the census date (period_end)."),
        Indicator("population_present", "Present (de facto) population, persons", "Առկա բնակչության թվաքանակ",
                  "Численность наличного населения", unit="persons", measure="level", frequency="irregular",
                  dimensions=DIMS, description_en="Census table 1.1.1; as of the census date (period_end)."),
    )
    TABLES = {"1": "population_present", "2": "population_permanent"}

    def __init__(self) -> None:
        super().__init__()
        for code, en, hy, ru in (("total", "Both sexes", "Ընդամենը", "Оба пола"), ("male", "Male", "Տղամարդ", "Мужчины"),
                                 ("female", "Female", "Կին", "Женщины")):
            self.add_dim_value("sex", code, name_en=en, name_hy=hy, name_ru=ru)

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


TERRITORIAL_BUILDERS = (PopulationCensusBuilder, MarzesBuilder, HousingBuilder)
