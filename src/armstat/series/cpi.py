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
from .labels import CITY_NAMES, MONTHS_HY, find_city, find_month, find_quarter, find_year, normalise_label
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

# ------------------------------------------------------------------------- column blocks
# 2009-2016 workbooks put several blocks of columns side by side, each with its own measures:
# "December of the previous year = 100" + months (line 2: change on the previous month), then the
# same months again (line 1: cumulative change on the same period of the previous year, line 2:
# change on the same month of the previous year), then columns that state their comparison
# ("January-February | 2009 January-February | compared"). Footnote markers "*)", "**)" right of a
# block, on the first or second line of the first item, tie the footnotes to the block.
_MARKER_CELL_RE = re.compile(r"^\s*(\*{1,4})\s*\)\s*$")
_MARKER_NOTE_RE = re.compile(r"^\s*(\*{1,4})\s*\)\s*(\S.*)$")
_COMPARE_RE = re.compile(r"համեմատ|նկատմամբ", re.I)
_SPAN_RE = re.compile(rf"(?<![Ա-և])((?:{'|'.join(MONTHS_HY)})[Ա-և]*)"
                      rf"(?:\s*[-–]\s*\|?\s*((?:{'|'.join(MONTHS_HY)})[Ա-և]*))?", re.I)
_YEAR_BEFORE_RE = re.compile(r"((?:19|20)\d\d)\s*(?:թ\.?|թվական\w*)?[\s,|]*$")
_YTD_WORDS_RE = re.compile(r"տարվա\s*սկզբից|աճողական", re.I)
_YEAR_ONLY_RE = re.compile(r"^\s*((?:19|20)\d\d)\s*(?:թ\.?)?\s*$")


def compare_column(label: str | None) -> tuple[str, int | None, int | None] | None:
    """(measure, target month, target year) of a column header that states its comparison.

    "հունվար-փետրվարը | 2009թ.հունվար-փետրվարի | համեմատ"  -> (ytd, 2, 2010)
    "հունվարը | 2009թ. հունվարի | համեմատ"                    -> (yoy, 1, 2010)
    "2010 | հունվարը | 2009 դեկտեմբերի համեմատ"               -> (dec, 1, 2010)

    The compared period is the month (range) in the genitive ("-ի"); the year of the target is
    the year written before it or, if none, the year after the compared one. ``None`` when the
    header does not state a comparison this function understands.
    """
    if not label or not _COMPARE_RE.search(label):
        return None
    targets, refs = [], []
    for m in _SPAN_RE.finditer(label):
        w1, w2 = m.group(1), m.group(2)
        m1 = find_month(w1)
        m2 = find_month(w2) if w2 else m1
        y = _YEAR_BEFORE_RE.search(label[:m.start()])
        span = (m1, m2, int(y.group(1)) if y else None)
        (refs if (w2 or w1).endswith("ի") else targets).append(span)
    if not targets and not refs and _YTD_WORDS_RE.search(label):
        return M_YTD, None, None  # "from the beginning of the year ... same period": the issue period
    if len(targets) != 1 or len(refs) != 1 or None in targets[0][:2] or None in refs[0][:2]:
        return None
    (t1, t2, ty), (r1, r2, ry) = targets[0], refs[0]
    year = ty or (ry + 1 if ry else None)
    if r1 == r2 == 12:
        return M_DEC, t2, year
    if (r1, r2) == (t1, t2) and (ty is None or ry is None or ty == ry + 1):
        if t1 == t2:
            return M_YOY, t2, year
        if t1 == 1:
            return M_YTD, t2, year
    return None


def column_blocks(cols: list[int]) -> dict[int, int]:
    """Column -> block number; a block is a run of adjacent value columns."""
    out: dict[int, int] = {}
    block, prev = 0, None
    for c in sorted(set(cols)):
        if prev is not None and c > prev + 1:
            block += 1
        out[c] = block
        prev = c
    return out


_GROUP_ROW_RE = re.compile(r"^\s*(?:այդ\s*թվում|որից|of which|including|в том числе|из них)", re.I)
_OPEN_END_RE = re.compile(r"[`:՝]\s*$")
_LIST_NO_START_RE = re.compile(r"^\s*\d{1,3}[.)]?\s+\D")
# the stub heading of a table ("Ապրանքախմբի անվանումը" = name of the product group) is not an item
_STUB_HEADING_RE = re.compile(r"անվանում|^name of|наименовани", re.I)


def _is_continuation(label: str, previous: str) -> bool:
    """A row that continues the name of the item above ("(ներառյալ ոգելից խմիչք և ծխախոտ)")."""
    label, previous = (label or "").strip(), previous or ""
    if not label or _GROUP_ROW_RE.match(label):
        return False
    return label.startswith("(") or previous.count("(") > previous.count(")") or bool(_OPEN_END_RE.search(previous))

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
    def product(self, label: str, lang: str, coicop: bool = True, keep_list_no: bool = False) -> str | None:
        """Product code from a row label. In tables without COICOP codes a leading number is a
        list number ("89 Կաղամբ") and is dropped - unless two items of the table have the same
        name ("369/370 Հեռախոսային խոսակցություն (հանրապետությունից դուրս)")."""
        if not label or _STUB_HEADING_RE.search(label):
            return None
        label = label.strip()
        if not coicop and not keep_list_no:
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
        footnotes, markers, stubs = self._footnotes(ctx, tables)
        rows = ctx.staging_observations(tables)
        by_table: dict[int, list[dict]] = defaultdict(list)
        for r in rows:
            by_table[r["table_id"]].append(r)
        # footnotes often sit at the bottom of a sheet holding several tables: a table uses its
        # own footnotes first, then those of the whole sheet
        sheet_notes: dict[tuple, list[str]] = defaultdict(list)
        per_sheet: dict[tuple, int] = defaultdict(int)
        for t in tables:
            sheet_notes[(t["sha256"], t["sheet_name"])].extend(footnotes.get(t["table_id"], []))
            per_sheet[(t["sha256"], t["sheet_name"])] += 1
        out: list[Obs] = []
        for t in tables:
            # row numbers are counted within a table: a sheet with several tables needs the table
            # number to locate the source cell (and to keep the choice between cells deterministic)
            t["source_table"] = t["sheet_name"] if per_sheet[(t["sha256"], t["sheet_name"])] == 1 \
                else f"{(t['sheet_name'] or '').strip()} #{t['table_no']}"
            own = footnotes.get(t["table_id"], [])
            shared = [n for n in sheet_notes[(t["sha256"], t["sheet_name"])] if n not in own]
            out.extend(self._table(t, by_table.get(t["table_id"], []), own, shared, markers.get(t["table_id"], []),
                                   stubs.get(t["table_id"], {})))
        # values that compete for the same series, period and release: the writer keeps one of
        # them, so they are counted to keep an eye on the layouts the builder misreads
        values: dict[tuple, set] = defaultdict(set)
        for o in out:
            values[(o.indicator, tuple(sorted(o.dims.items())), o.period_start, o.period_end, o.pub_id)].add(
                round(o.value, 6))
        self.count("conflicting_values", sum(1 for v in values.values() if len(v) > 1))
        yield from out

    def _footnotes(self, ctx: Context, tables: list[dict]) -> tuple[dict, dict, dict]:
        """Footnote texts of every table, the positions of the footnote markers ("*)", "**)") in
        its body ({table_id: [(row, col, "**")]}) and the stub texts of its rows
        ({table_id: {row: text}}): the name of an item may continue on a row without numbers."""
        import duckdb
        import pyarrow as pa

        keys = pa.Table.from_pylist([{"sha256": t["sha256"], "run_id": t["run_id"], "table_no": t["table_no"],
                                      "table_id": t["table_id"]} for t in tables])
        con = duckdb.connect()
        con.register("_k", keys)
        files = ctx.staging_files("cells", keys)
        out: dict[int, list[str]] = defaultdict(list)
        markers: dict[int, list[tuple]] = defaultdict(list)
        stubs: dict[int, dict[int, str]] = defaultdict(dict)
        if not files:
            return out, markers, stubs
        for table_id, row, col, text in con.execute("""
                SELECT k.table_id, c."row", c.col, c.text FROM read_parquet(?) c
                JOIN _k k USING (sha256, run_id, table_no)
                WHERE regexp_matches(c.text, 'տողով|^\\s*\\*+\\)?\\s*\\S') AND c.number IS NULL
                ORDER BY k.table_id, c."row", c.col""", [files]).fetchall():
            m = _MARKER_CELL_RE.match(text)
            if m:
                markers[table_id].append((row, col, m.group(1)))
            else:
                out[table_id].append(" ".join(text.split()))
        for table_id, row, text in con.execute("""
                SELECT k.table_id, c."row", string_agg(c.text, ' ' ORDER BY c.col)
                FROM read_parquet(?) c JOIN _k k USING (sha256, run_id, table_no)
                WHERE c.col <= 2 AND c.number IS NULL AND trim(coalesce(c.text, '')) <> ''
                GROUP BY ALL""", [files]).fetchall():
            stubs[table_id][row] = " ".join(text.split())
        return out, markers, stubs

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

    def _table(self, t: dict, obs: list[dict], notes: list[str], shared: list[str] | None = None,
               markers: list[tuple] | None = None, stubs: dict[int, str] | None = None) -> Iterator[Obs]:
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
        col_label = {col: next((o["col_label"] for o in obs if o["col"] == col and o["col_label"]), "") or ""
                     for col in sorted({o["col"] for o in obs})}
        block_of = column_blocks(list(col_label))
        line_of, label_of = self._row_lines(obs, two_line=True, stubs=stubs)
        block_measures = self._block_measures(markers or [], notes + (shared or []), line_of, block_of)
        two_line = second[0] is not None or any(line == 2 for _b, line in block_measures)
        if not two_line:
            line_of, label_of = self._row_lines(obs, two_line=False, stubs=stubs)
        if first[0] is None and second[0] is None and not block_measures:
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
        for col, label in col_label.items():
            y = find_year(label)
            if y:
                last_year = y
            col_year[col] = y or last_year
        compared = {col: compare_column(label) for col, label in col_label.items()}
        # the second line of a base column ("December = 100") holds no change, often a 0
        base_cols = {c for c in col_label if self._base_column(c, col_label, obs, line_of)[0]}
        # stacked sub-tables: a heading row "(տոկոսային փոփոխությունը նախորդ ամսվա նկատմամբ)" gives the
        # measure of the rows below it (tables without footnote markers)
        row_measure: dict[int, tuple] = {}
        if not block_measures:
            current = None
            for r in sorted(set(line_of) | set(stubs or {})):
                if r in line_of:
                    if current:
                        row_measure[r] = current
                    continue
                text = (stubs or {}).get(r, "")
                if text.lstrip().startswith("*") or "տողով" in text:
                    continue  # footnotes describe the lines of the items, not the rows below
                m = classify_measure(text)
                if m[0]:
                    current = m
        # names shared by several items of a numbered list keep their list numbers
        names = defaultdict(set)
        for r, lbl in label_of.items():
            if line_of[r] == 1:
                names[_label_key(_LIST_NO_RE.sub("", lbl))].add(r)
        duplicated = {r for rows in names.values() if len(rows) > 1 for r in rows}
        duplicated |= {r for r in label_of if line_of[r] == 2 and any(
            label_of[r] == label_of[d] for d in duplicated)}
        # group values by (block, line, measure) to detect index vs percent form
        recs = []
        for o in obs:
            if _is_year_value(o):
                self.count("skipped_year_value")
                continue
            line = line_of[o["row"]]
            block = block_of[o["col"]]
            if line == 2 and o["col"] in base_cols:
                self.count("skipped_base_column")
                continue
            label = col_label[o["col"]]
            cmp = compared[o["col"]]
            month = year = None
            if cmp and line == 1:
                # the column states its comparison ("January-February | 2009 January-February | compared")
                measure, base = cmp[0], None
                month, year = cmp[1], cmp[2]
                self.count("measure_from_column")
            elif block_measures:
                measure, base = block_measures.get((block, line)) or (None, None)
                if measure is None and line == 1:
                    measure, base = self._block_index(block, block_of, col_label, obs, line_of)
                if measure is None and len(set(block_of.values())) == 1:
                    measure, base = second if line == 2 else first  # one block: the table's measures
                if cmp:
                    month, year = cmp[1], cmp[2]
            else:
                measure, base = second if line == 2 else (row_measure.get(o["row"]) or first)
                if cmp:
                    month, year = cmp[1], cmp[2]
            if measure is None:
                self.count("skipped_unknown_block_measure" if block_measures else "skipped_no_line_measure")
                continue
            city = find_city(label) or table_city
            if month is None:
                month = find_month(label)
            if year is None:
                year = col_year.get(o["col"]) or (pub_end.year if pub_end else None)
            if month is None:
                if _YEAR_ONLY_RE.match(label.split("|")[0]) and len(label.split("|")) == 1:
                    self.count("skipped_base_column")  # "2005" (= 100): the base of a fixed-base index
                    continue
                if (city or cmp) and pub_end:  # city tables / "from the beginning of the year": the issue month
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
            product = self.product(label_of[o["row"]], lang, coicop, keep_list_no=o["row"] in duplicated)
            if product is None:
                continue
            recs.append((block, line, measure, base, city, product, start, end, o))
        groups: dict[tuple, list[float]] = defaultdict(list)
        for block, line, measure, _base, *_rest, o in recs:
            groups[(block, line, measure)].append(abs(o["value"]))
        form = {k: ("index" if statistics.median(v) > 50 else "pct") for k, v in groups.items()}
        for block, line, measure, base, city, product, start, end, o in recs:
            v = o["value"]
            f = form[(block, line, measure)]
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
                      t["sha256"], t.get("source_table", t["sheet_name"]), o["row"], o["col"], o["value_text"])

    @staticmethod
    def _row_lines(obs: list[dict], two_line: bool,
                   stubs: dict[int, str] | None = None) -> tuple[dict[int, int], dict[int, str]]:
        """Line (1 or 2) of every row and the full name of its item.

        The second line of an item has an empty stub, continues the name of the item
        ("պարենային ապրանքներ" / "(ներառյալ ոգելից խմիչք և ծխախոտ)") or, in two-line tables, repeats it. A
        continuation is part of the name: "food products (including alcoholic beverages and
        tobacco)" is another aggregate than "food products".
        """
        info: dict[int, tuple[str, bool]] = {}
        for o in obs:
            info.setdefault(o["row"], (o["row_label"] or "", bool(o["row_label_inherited"])))
        # a name continued on the next row that has no numbers ("Ծառայություններ հագուստի կարի
        # պատվերով`" / "տղամարդու կոստյումի կար"), but not a group heading ("այդ թվում`")
        extra: dict[int, str] = {}
        for r, (lbl, inherited) in info.items():
            nxt = (stubs or {}).get(r + 1)
            if not inherited and nxt and r + 1 not in info and not _GROUP_ROW_RE.match(nxt) and \
                    (nxt.startswith("(") or _OPEN_END_RE.search(lbl) or lbl.count("(") > lbl.count(")")):
                extra[r] = nxt
        line_of: dict[int, int] = {}
        label_of: dict[int, str] = {}
        last_item = prev = None
        for r in sorted(info):
            lbl, inherited = info[r]
            after_line1 = prev is not None and prev == r - 1 and line_of[prev] == 1
            if inherited:
                line_of[r] = 2
                same = last_item is not None and normalise_label(lbl) == normalise_label(info[last_item][0])
                label_of[r] = label_of[last_item] if same else lbl
            elif after_line1 and (_is_continuation(lbl, label_of[prev]) or (
                    two_line and _LIST_NO_START_RE.match(info[prev][0]) and not _LIST_NO_START_RE.match(lbl)
                    and not _GROUP_ROW_RE.match(lbl))):
                line_of[r] = 2
                label_of[prev] = f"{label_of[prev]} {lbl.strip()}".strip()
                label_of[r] = label_of[prev]
            elif after_line1 and normalise_label(lbl) == normalise_label(info[prev][0]):
                line_of[r] = 2
                label_of[r] = label_of[prev]
            else:
                line_of[r] = 1
                label_of[r] = f"{lbl} {extra[r]}" if r in extra else lbl
                last_item = r
            prev = r
        return line_of, label_of

    @staticmethod
    def _block_measures(markers: list[tuple], notes: list[str], line_of: dict[int, int],
                        block_of: dict[int, int]) -> dict[tuple[int, int], tuple]:
        """{(block, line): (measure, base)} from the footnote markers placed right of a block."""
        texts: dict[str, str] = {}
        for n in notes:
            m = _MARKER_NOTE_RE.match(n)
            if m and m.group(1) not in texts:
                texts[m.group(1)] = m.group(2)
        ends: dict[int, int] = {}
        for c, b in block_of.items():
            ends[b] = max(ends.get(b, c), c)
        out: dict[tuple[int, int], tuple] = {}
        for row, col, stars in markers:
            if stars not in texts or row not in line_of:
                continue
            left = [b for b, e in ends.items() if e < col]
            if not left:
                continue
            # the text of the footnote names its line ("Առաջին/Երկրորդ տողով"); an "increment"
            # (հավելաճ) is the second line; otherwise the row of the marker tells
            text = texts[stars]
            line = 1 if _FIRST_RE.search(text) else 2 if (_SECOND_RE.search(text) or "հավելաճ" in text.lower()) \
                else line_of[row]
            key = (max(left, key=lambda b: ends[b]), line)
            measure = classify_measure(text)
            if measure[0] and key not in out:
                out[key] = measure
        return out

    @staticmethod
    def _block_index(block: int, block_of: dict[int, int], col_label: dict[int, str], obs: list[dict],
                     line_of: dict[int, int]) -> tuple[str | None, str | None]:
        """Measure of the first line of a block without a footnote marker: an index whose first
        column is the base ("2005" = 100, "December" of the previous year = 100). The base column
        may stand alone, separated from the months by an empty column."""
        cols = sorted(c for c, b in block_of.items() if b == block)
        measure = CPIBuilder._base_column(cols[0], col_label, obs, line_of)
        before = sorted(c for c, b in block_of.items() if b == block - 1)
        if measure[0] is None and len(before) == 1:
            measure = CPIBuilder._base_column(before[0], col_label, obs, line_of)
        return measure

    @staticmethod
    def _base_column(col: int, col_label: dict[int, str], obs: list[dict],
                     line_of: dict[int, int]) -> tuple[str | None, str | None]:
        """(measure, base year) when the column is the base of an index: "2005" or "December" of
        the previous year with 100 in the first rows."""
        top = [o["value"] for o in obs if o["col"] == col and line_of.get(o["row"]) == 1
               and o["value"] is not None][:3]
        if not any(abs(v - 100) < 1e-9 for v in top):
            return None, None
        parts = [p.strip() for p in col_label[col].split("|") if p.strip()]
        y = _YEAR_ONLY_RE.match(parts[0]) if parts else None
        if y and len(parts) == 1:
            return M_BASE, y.group(1)
        if find_month(col_label[col]) == 12:
            return M_DEC, None
        return None, None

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
                      round(v, 6), t["pub_id"], t["sha256"], t.get("source_table", t["sheet_name"]), o["row"], o["col"],
                      o["value_text"])
