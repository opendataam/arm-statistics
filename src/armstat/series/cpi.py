"""Consumer price index series (series code ``cpi``).

Source: the monthly bulletin "Consumer price index in the Republic of Armenia", Excel
workbooks from December 2009 on (Armenian; Armenian + English from 2019).

The workbook layout changed several times (2009-2016: sheets "1-1,1-2", ... with two lines per
item; 2017-2018: transitional; 2019+: COICOP-coded TABLE 1..10). The builder therefore does not
rely on sheet positions. For every table it determines

* the measure of the first and second line of each item - from the footnotes
  ("Առաջին տողով` ...", "Երկրորդ տողով` ...") or, if absent, from the table title;
* the period of every column from the column headers (years are carried forward from left to
  right, Roman numerals and month names in Armenian/English/Russian are recognised);
* the product (COICOP code from the row label, or a crosswalk for uncoded national
  aggregates, series/cpi/products.csv) and the city (column header or table title).

Values are stored in a canonical form: percent changes for mom / yoy / ytd measures and index
numbers for "December of the previous year = 100" and fixed-base indices.
"""

from __future__ import annotations

import csv
import hashlib
import logging
import re
import statistics
from collections import defaultdict
from collections.abc import Iterator
from datetime import date

from ..config import REPO_ROOT
from .build import Context, Dimension, Indicator, Obs, SeriesBuilder
from .labels import CITY_NAMES, find_city, find_month, find_quarter, find_year, normalise_label
from .periods import _month_end

log = logging.getLogger(__name__)

PRODUCTS_CSV = REPO_ROOT / "series" / "cpi" / "products.csv"

# ------------------------------------------------------------------------------ measures

M_MOM, M_YOY, M_YTD, M_DEC, M_BASE, M_QYOY, M_QQOQ = "mom", "yoy", "ytd", "dec", "base", "q_yoy", "q_qoq"
PCT_MEASURES = {M_MOM, M_YOY, M_YTD, M_QYOY, M_QQOQ}

_RULES: list[tuple[str, re.Pattern]] = [
    (M_YTD, re.compile(r"աճողական|տարվա սկզբից|cumulative|from the beginning of the year|нарастающ", re.I)),
    (M_DEC, re.compile(r"դեկտեմբեր\w*\s*=\s*100|դեկտեմբեր\w*\s+(?:համեմատ|նկատմամբ)|"
                       r"december\s*(?:of\s*)?(?:\d{4})?\s*=\s*100|декабр\w*\s*(?:\d{4}\s*г?\.?\s*)?=\s*100", re.I)),
    (M_MOM, re.compile(r"նախորդ ամս|over 1 month|previous month|предыдущ\w* месяц", re.I)),
    (M_YOY, re.compile(r"նախորդ տարվա (?:համապատասխան|նույն) ամս|ամիսը նախորդ տարվա|"
                       r"same month of the previous year|соответствующ\w* месяц", re.I)),
]
_BASE_RE = re.compile(r"((?:19|20)\d\d)\s*թ?\.?\s*(?:=\s*100|-?ի\s*համեմատ)|((?:19|20)\d\d)\s*=\s*100", re.I)


def classify_measure(text: str | None) -> tuple[str | None, str | None]:
    """(measure, base_year) described by a title or footnote."""
    if not text:
        return None, None
    for measure, rx in _RULES:
        if rx.search(text):
            return measure, None
    m = _BASE_RE.search(text)
    if m:
        return M_BASE, m.group(1) or m.group(2)
    return None, None


_FIRST_RE = re.compile(r"առաջին տողով\W*(.+)", re.I)
_SECOND_RE = re.compile(r"երկրորդ տողով\W*(.+)", re.I)
_CITY_TITLE_RE = re.compile(r"քաղաքի|town of|city of|г\. ", re.I)

def _is_year_value(o: dict) -> bool:
    """Header years that leaked into the data block ("2022" written as a number)."""
    v = o["value"]
    return v is not None and float(v).is_integer() and 1990 <= v <= 2035


# ------------------------------------------------------------------------------ products

_CODE_RE = re.compile(r"^\s*((?:0\d|1[0-3])(?:\.\d{1,2}){0,3})\.?\s+(.+?)\s*$")
_LIST_NO_RE = re.compile(r"^\s*\d{1,3}[.)]?\s+(?=\D)")
# a table uses COICOP codes when some code has a dot ("01.1") or a leading zero ("01"); list
# numbers of the national classification are never zero-padded ("1", "89")
_COICOP_TABLE_RE = re.compile(r"^\s*(?:(?:0\d|1[0-3])\.\d|0[1-9]\s)")
_MARKER_RE = re.compile(r"\s*\((ND|SD|D|S|Ծ|ԿԵ|ԿՏ|Կ|Չ|ՉԿ|ԵԿ)\)\s*$")
_TOTAL_RE = re.compile(r"^(սպառողական գների ինդեքս|consumer price index)", re.I)


def _load_crosswalk() -> dict[str, dict]:
    out = {}
    if PRODUCTS_CSV.exists():
        with PRODUCTS_CSV.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                out[_label_key(row["label"])] = row
    return out


def _label_key(label: str) -> str:
    t = normalise_label(label)
    t = re.sub(r"[`՝,:()*]+", " ", t)
    return " ".join(t.split())


# ------------------------------------------------------------------------------ builder

class CPIBuilder(SeriesBuilder):
    code = "cpi"
    dimensions = (
        Dimension("product", "Product group (COICOP or national aggregate)", "Ապրանքային խումբ",
                  "Товарная группа"),
        Dimension("city", "Observed city", "Դիտարկվող քաղաք", "Наблюдаемый город"),
        Dimension("base", "Base year of a fixed-base index", "Հիմնական տարի", "Базисный год"),
    )
    indicators = (
        Indicator("cpi_mom", "Consumer price index, percent change over the previous month",
                  "Սպառողական գների ինդեքս, տոկոսային փոփոխությունը նախորդ ամսվա նկատմամբ",
                  "Индекс потребительских цен, изменение к предыдущему месяцу, %",
                  unit="percent", measure="pct_change_previous_period", dimensions=("product", "city")),
        Indicator("cpi_yoy", "Consumer price index, percent change over the same month of the previous year",
                  "Սպառողական գների ինդեքս, տոկոսային փոփոխությունը նախորդ տարվա համապատասխան ամսվա նկատմամբ",
                  "Индекс потребительских цен, изменение к соответствующему месяцу предыдущего года, %",
                  unit="percent", measure="pct_change_same_period_previous_year", dimensions=("product", "city")),
        Indicator("cpi_ytd_yoy", "Consumer price index, percent change of the period from the beginning of the "
                  "year over the same period of the previous year (cumulative)",
                  "Սպառողական գների ինդեքս, տարվա սկզբից ժամանակահատվածը նախորդ տարվա համապատասխան "
                  "ժամանակահատվածի նկատմամբ (աճողական), %",
                  "Индекс потребительских цен, период с начала года к соответствующему периоду предыдущего "
                  "года (нарастающим итогом), %",
                  unit="percent", measure="pct_change_ytd_same_period_previous_year",
                  dimensions=("product", "city")),
        Indicator("cpi_dec_index", "Consumer price index, December of the previous year = 100",
                  "Սպառողական գների ինդեքս, նախորդ տարվա դեկտեմբերը=100",
                  "Индекс потребительских цен, декабрь предыдущего года = 100",
                  unit="index", measure="index_december_previous_year", dimensions=("product", "city")),
        Indicator("cpi_index", "Consumer price index, fixed base year = 100 (base year in dimension 'base')",
                  "Սպառողական գների ինդեքս, հիմնական տարին=100",
                  "Индекс потребительских цен, базисный год = 100",
                  unit="index", measure="index_fixed_base", dimensions=("product", "city", "base")),
        Indicator("cpi_q_yoy", "Consumer price index by quarters, percent change over the same quarter of the "
                  "previous year", "Սպառողական գների ինդեքս ըստ եռամսյակների, նախորդ տարվա համապատասխան "
                  "եռամսյակի նկատմամբ, %", "Индекс потребительских цен по кварталам, к соответствующему "
                  "кварталу предыдущего года, %", unit="percent", measure="pct_change_same_period_previous_year",
                  frequency="quarterly", dimensions=("product",)),
        Indicator("cpi_q_qoq", "Consumer price index by quarters, percent change over the previous quarter",
                  "Սպառողական գների ինդեքս ըստ եռամսյակների, նախորդ եռամսյակի նկատմամբ, %",
                  "Индекс потребительских цен по кварталам, к предыдущему кварталу, %",
                  unit="percent", measure="pct_change_previous_period", frequency="quarterly",
                  dimensions=("product",)),
    )
    MEASURE_TO_INDICATOR = {M_MOM: "cpi_mom", M_YOY: "cpi_yoy", M_YTD: "cpi_ytd_yoy", M_DEC: "cpi_dec_index",
                            M_BASE: "cpi_index", M_QYOY: "cpi_q_yoy", M_QQOQ: "cpi_q_qoq"}

    def __init__(self) -> None:
        super().__init__()
        self.crosswalk = _load_crosswalk()
        for code, names in CITY_NAMES.items():
            self.add_dim_value("city", code, **names)

    # -------------------------------------------------------------------- products
    def product(self, label: str, lang: str, coicop: bool = True) -> str | None:
        """Product code from a row label. In tables without COICOP codes a leading number is a
        list number ("89 Կաղամբ") and is dropped."""
        if not label:
            return None
        label = label.strip()
        if not coicop:
            label = _LIST_NO_RE.sub("", label)
        m = _CODE_RE.match(label) if coicop else None
        if m:
            code, name = m.group(1), m.group(2)
            marker = _MARKER_RE.search(name)
            name = _MARKER_RE.sub("", name).strip()
            parent = code.rsplit(".", 1)[0] if "." in code else "00"
            self.add_dim_value("product", code, parent_code=parent, level=code.count(".") + 1,
                               note=f"marker {marker.group(1)}" if marker else None,
                               **{f"name_{lang}": name})
            return code
        key = _label_key(_MARKER_RE.sub("", label))
        row = self.crosswalk.get(key)
        if row is None and _TOTAL_RE.match(key):
            row = self.crosswalk.get("consumer price index")
        if row:
            self.add_dim_value("product", row["code"], name_en=row["name_en"], name_hy=row["name_hy"],
                               level=0 if row["code"] == "00" else None, note=row.get("note"))
            return row["code"]
        if coicop and _TOTAL_RE.match(key):
            return "00"
        # uncoded national item: stable code from the label
        code = f"{lang}:{hashlib.md5(key.encode('utf-8')).hexdigest()[:8]}"
        self.add_dim_value("product", code, note="label without code (national classification)",
                           **{f"name_{lang}": _MARKER_RE.sub("", label).strip()})
        return code

    # -------------------------------------------------------------------- collect
    def collect(self, ctx: Context) -> Iterator[Obs]:
        tables = [t for t in ctx.tables("t.source = 'sheet'")]
        log.info("cpi: %d spreadsheet tables", len(tables))
        footnotes = self._footnotes(ctx, tables)
        rows = ctx.staging_observations(tables)
        by_table: dict[int, list[dict]] = defaultdict(list)
        for r in rows:
            by_table[r["table_id"]].append(r)
        # footnotes often sit at the bottom of a sheet holding several tables: a table uses its
        # own footnotes first, then those of the whole sheet
        sheet_notes: dict[tuple, list[str]] = defaultdict(list)
        for t in tables:
            sheet_notes[(t["sha256"], t["sheet_name"])].extend(footnotes.get(t["table_id"], []))
        for t in tables:
            own = footnotes.get(t["table_id"], [])
            shared = [n for n in sheet_notes[(t["sha256"], t["sheet_name"])] if n not in own]
            yield from self._table(t, by_table.get(t["table_id"], []), own, shared)

    def _footnotes(self, ctx: Context, tables: list[dict]) -> dict[int, list[str]]:
        import duckdb
        import pyarrow as pa

        keys = pa.Table.from_pylist([{"sha256": t["sha256"], "run_id": t["run_id"], "table_no": t["table_no"],
                                      "table_id": t["table_id"]} for t in tables])
        con = duckdb.connect()
        con.register("_k", keys)
        glob = str(ctx.paths.staging / "cells" / "*.parquet")
        out: dict[int, list[str]] = defaultdict(list)
        for table_id, text in con.execute(f"""
                SELECT k.table_id, c.text FROM read_parquet('{glob}') c JOIN _k k USING (sha256, run_id, table_no)
                WHERE regexp_matches(c.text, 'տողով|^\\s*\\*+\\)?\\s*\\S') AND c.number IS NULL
                ORDER BY k.table_id, c."row" """).fetchall():
            out[table_id].append(" ".join(text.split()))
        return out

    def _line_measures(self, t: dict, notes: list[str], obs: list[dict], shared: list[str] | None = None):
        title = " ".join(filter(None, [t.get("title"), t.get("caption")]))
        first = second = (None, None)
        generic_note = None
        # priority: the table's own footnotes, then its title, then footnotes of the whole sheet
        for i, group in enumerate((notes, shared or [])):
            if i == 1 and first == (None, None):
                first = classify_measure(title)
            for n in group:
                m1 = _FIRST_RE.search(n)
                m2 = _SECOND_RE.search(n)
                if m1 and first == (None, None):
                    first = classify_measure(m1.group(1))
                if m2 and second == (None, None):
                    second = classify_measure(m2.group(1))
                if not m1 and not m2 and len(n) > 8:
                    generic_note = generic_note or n
        if first == (None, None):
            first = classify_measure(title)
        if first == (None, None):
            # fixed-base index: a year-only column whose total value is 100
            for o in obs:
                lbl = (o["col_label"] or "").strip()
                if re.fullmatch(r"(19|20)\d\d", lbl) and o["value"] == 100:
                    first = (M_BASE, lbl)
                    break
        if second == (None, None) and generic_note and "հավելաճ" in generic_note.lower():
            second = classify_measure(generic_note)
        return first, second

    def _table(self, t: dict, obs: list[dict], notes: list[str], shared: list[str] | None = None) -> Iterator[Obs]:
        if not obs:
            return
        title = " ".join(filter(None, [t.get("title"), t.get("caption")])).strip()
        lang = "en" if t["text_script"] == "en" else "hy"
        if re.search(r"եռամսյակ|quarter|квартал", title, re.I) or \
                any(find_quarter(o["col_label"] or "") for o in obs[:5]):
            yield from self._quarterly(t, obs, lang)
            return
        if re.search(r"ձևավորման|կշիռ|weight|веса|ԿԱԶՄՆ ՈՒ ԿԱՌՈՒՑՎԱԾՔ", title, re.I):
            self.count("skipped_weights_tables")
            return
        first, second = self._line_measures(t, notes, obs, shared)
        if first[0] is None and second[0] is None:
            self.count("skipped_unknown_measure")
            return
        coicop = any(_COICOP_TABLE_RE.match(o["row_label"] or "") for o in obs)
        table_city = None
        if _CITY_TITLE_RE.search(title) or find_city(t.get("sheet_name")):
            table_city = find_city(t.get("sheet_name")) or find_city(title)
        pub_end: date = t["period_end"]
        # carry the year forward over the columns
        col_year: dict[int, int | None] = {}
        last_year = None
        for col in sorted({o["col"] for o in obs}):
            label = next((o["col_label"] for o in obs if o["col"] == col and o["col_label"]), "") or ""
            y = find_year(label)
            if y:
                last_year = y
            col_year[col] = y or last_year
        # group values by (line, measure) to detect index vs percent form
        recs = []
        for o in obs:
            if _is_year_value(o):
                self.count("skipped_year_value")
                continue
            line = 2 if o["row_label_inherited"] else 1
            measure, base = second if line == 2 else first
            if measure is None:
                continue
            label = o["col_label"] or ""
            city = find_city(label) or table_city
            month = find_month(label)
            year = col_year.get(o["col"]) or (pub_end.year if pub_end else None)
            if month is None:
                if city and pub_end:  # city tables: the column is the reporting month
                    month, year = pub_end.month, pub_end.year
                else:
                    self.count("skipped_no_period")
                    continue
            if year is None:
                continue
            start, end = date(year, month, 1), _month_end(year, month)
            if pub_end and (end > pub_end or year < pub_end.year - 2):
                self.count("skipped_out_of_range")
                continue
            product = self.product(o["row_label"], lang, coicop)
            if product is None:
                continue
            recs.append((line, measure, base, city, product, start, end, o))
        groups: dict[tuple, list[float]] = defaultdict(list)
        for line, measure, _base, *_rest, o in recs:
            groups[(line, measure)].append(abs(o["value"]))
        form = {k: ("index" if statistics.median(v) > 50 else "pct") for k, v in groups.items()}
        for line, measure, base, city, product, start, end, o in recs:
            v = o["value"]
            f = form[(line, measure)]
            if f == "index" and v == 0:
                self.count("skipped_zero_index")  # an index of 0 means "no data"
                continue
            # the form is decided per table line; single values that cannot be in that form are
            # treated individually (an index is never below 20, a percent change of a
            # "December = 100" table is never above 40)
            if measure in PCT_MEASURES and f == "index" and v >= 20:
                v = v - 100.0
            elif measure in (M_DEC, M_BASE) and v <= 20:
                v = 100.0 + v
            if measure == M_DEC and start.month == 12 and start.year == (t["period_end"].year - 1) and v == 100:
                continue  # the base column itself
            dims = {"product": product}
            if city and city != "AM":
                dims["city"] = city
            if measure == M_BASE:
                if v == 100 and start.year == int(base) and start.month == 12:
                    continue
                dims["base"] = base
                self.add_dim_value("base", base, name_en=f"{base} = 100", name_hy=f"{base}=100",
                                   name_ru=f"{base} = 100")
            self.count(f"obs_{measure}")
            yield Obs(self.MEASURE_TO_INDICATOR[measure], dims, "month", start, end, round(v, 6), t["pub_id"],
                      t["sha256"], t["sheet_name"], o["row"], o["col"], o["value_text"])

    def _quarterly(self, t: dict, obs: list[dict], lang: str) -> Iterator[Obs]:
        groups: dict[str, list[float]] = defaultdict(list)
        recs = []
        coicop = any(_COICOP_TABLE_RE.match(o["row_label"] or "") for o in obs)
        for o in obs:
            if _is_year_value(o):
                continue
            parts = [p.strip() for p in (o["col_label"] or "").split("|")]
            if len(parts) < 2:
                continue
            q, y = find_quarter(parts[0]), find_year(parts[0])
            q2, y2 = find_quarter(parts[-1]), find_year(parts[-1])
            if not (q and y and q2 and y2):
                self.count("skipped_quarter_label")
                continue
            if (y2, q2) == (y - 1, q):
                measure = M_QYOY
            elif (y2 * 4 + q2) == (y * 4 + q - 1):
                measure = M_QQOQ
            else:
                self.count("skipped_quarter_compare")
                continue
            product = self.product(o["row_label"], lang, coicop)
            if not product:
                continue
            recs.append((measure, q, y, product, o))
            groups[measure].append(abs(o["value"]))
        form = {k: ("index" if statistics.median(v) > 50 else "pct") for k, v in groups.items()}
        for measure, q, y, product, o in recs:
            if form[measure] == "index" and o["value"] == 0:
                continue
            v = o["value"] - 100.0 if form[measure] == "index" else o["value"]
            start = date(y, 3 * q - 2, 1)
            end = _month_end(y, 3 * q)
            if t["period_end"] and end > t["period_end"]:
                continue
            self.count(f"obs_{measure}")
            yield Obs(self.MEASURE_TO_INDICATOR[measure], {"product": product}, "quarter", start, end,
                      round(v, 6), t["pub_id"], t["sha256"], t["sheet_name"], o["row"], o["col"], o["value_text"])
