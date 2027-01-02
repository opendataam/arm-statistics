"""Several tables one under another on a sheet.

The extracted observations take the label of a column from the header at the top of the sheet. The
tables below have headers of their own: "2020 | 2021" over the crimes of the country and, further
down, "total | not grave | grave" over those of the marzes. Here every figure gets the label of the
header it stands under.

The rows between two rows with figures may hold

* a header, which names the columns anew: its table has these labels only, its own title and unit;
* years or units alone ("2021 | 2022", "% | + / -"): they take the place of those of the header above,
  and the names of its columns hold on;
* a line over all columns ("2023", "II quarter", "%, to the previous month", "Women"): it takes the
  place of the line of its kind above ("2022", "I quarter", "drams", "Men");
* names of rows, titles and notes, which change no label.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from ..extract.grid import Cell, Grid, Normalised, _looks_like_title
from .headers import quarters_in_full
from .phrases import find_periods, strip_periods

NEXT = 100_000  # the columns under the n-th header of a sheet are numbered from n * NEXT
# in the place of a figure: "-", "x", one or several figures that were not read ("46.48 48.48 53.48", "479․28",
# "+16.8 +19.0", "<0.005"), one that Excel took for a date, "2.3 times" in one row or in two
_NO_FIGURE_RE = re.compile(r"\s*(?:[-–—−־…․._ ]+|[xXхХ]|[<>≤≥]?\s*[-–−+]?\d+[.,․]\d+(?:\s+[-–−+]?\d+[.,․]\d+)*|\d{4}-\d\d-\d\dT\S+"
                           r"|\d+(?:[.,]\d+)?\s*(?:անգ\w*\.?|times|раза?\.?)|անգ\.|times|раза?)\s*")
_RANGE_RE = re.compile(r"[\d\s.,;+–—−-]*\d[\d\s.,;+–—−-]*")  # days of the month: "23-24", "10, 12"
_DAYS_RE = re.compile(r"\s*\d\d?(?:\s*,\s*\d\d?)*\s*")  # "02", "02, 10"
_LETTER_RE = re.compile(r"[^\W\d_]")
_NOTE_RE = re.compile(r"[¹²³⁴-⁹*◊]|\d\d?\)|\[\d\d?\]")  # the mark of a footnote
_CONTINUED_RE = re.compile(r"\W*(?:\w+\s+)?շարունակություն\w?\W*(?:continued\W*)?", re.I)  # "(continued)"
_MARK_RE = re.compile(r"(?<=թ\.)\s?\d$|[¹²³⁴-⁹*◊]+$")  # "2024թ.3"
_PART_RE = re.compile(r"\s*[ա-ֆ]\)")  # "ա) total", "բ) women": the parts of a table
_CHANGE_RE = re.compile(r"[\s+/±%()-]+")  # "%", "+ / -"
_YEAR_CELL_RE = re.compile(r"\s*((?:19|20)\d\d)\s*(?:թ\.?|թվական)\s*[◊*]?\s*")  # "2014թ.", not the figure 2014
# units the series have no code for
_OTHER_UNIT_RE = re.compile(r"\W*(?:տարի|[սկ]մ|մգ/լ|քառ\.?\s*մ|(?:հազ\.?|1 000)\s*(?:օրինակ|աշխատատեղ))\W*")
_WHEN_RE = re.compile(r"\W*ամսվա (?:վերջի դրությամբ|ընթացքում)\W*")  # "at the end of the month"
# "of them", "of them, by names": what the rows below are
_OF_THEM_RE = re.compile(r"\W*(?:նրանցից|որոնցից|որից|այդ թվում)(?:\W+ըստ [^\W\d][^\d]*)?\W*", re.I)
_RATIO_RE = re.compile(r"%.*(?:նկատմամբ|համեմատ|/)|(?:նկատմամբ|համեմատ).*%|в\s*%\s*к", re.I | re.S)


@dataclass
class LowerTable:
    """Rows ``first`` .. ``end`` - 1 of a sheet with other labels than those of the header at its top."""

    first: int
    end: int
    labels: dict[int, str | None]
    title: str | None = None  # of a table with a header of its own
    unit: str | None = None  # of a table with a header of its own, or the last line of units above
    header: bool = False  # the table has a header of its own


@dataclass
class _Row:
    kind: str  # names, periods, units (of the columns); period, unit, ratio, group (a line over all of them)
    texts: dict[int, str]

    def slot(self) -> str:
        return "unit" if self.kind == "ratio" else self.kind


_LINES = {"period", "unit", "ratio", "group"}


def _unit(text: str) -> tuple[str | None, str]:
    from .bulletin import find_unit  # which reads the sheets with this module

    return find_unit(text)


def is_period(text: str) -> bool:
    """Nothing but a period: "2023", "2023թ. հունվար-հունիս", "31.12.2022թ."."""
    return "%" not in text and bool(find_periods(text)) and len(_LETTER_RE.findall(strip_periods(text))) <= 3


def is_unit(text: str) -> bool:
    """A unit of measure, "+ / -" or "in % to": "մլն դրամ", "%, նախորդ ամսվա նկատմամբ"."""
    if _CHANGE_RE.fullmatch(text) or _OTHER_UNIT_RE.fullmatch(text):
        return True
    unit, rest = _unit(text)
    if _RATIO_RE.search(text):
        return len(text) < 60
    return (unit is not None or "%" in text) and len(_LETTER_RE.findall(rest)) <= 3


def lower_tables(grid: Grid, top: Normalised, last_year: int | None = None) -> list[LowerTable]:
    """The parts of a sheet whose columns have other labels than its first table. ``top``: the sheet
    as :func:`~armstat.extract.grid.normalise` reads it. ``last_year``: the latest a header can name."""
    columns_of: dict[int, set[int]] = {}
    for o in top.observations:
        columns_of.setdefault(o["row"], set()).add(o["col"])
    if not top.header_rows or not columns_of:
        return []
    left = min(min(cols) for cols in columns_of.values())  # the first column with figures
    rows: dict[int, list[Cell]] = {}
    for c in grid.cells:
        if c.text.strip():
            rows.setdefault(c.row, []).append(c)
    # "1 rouble | 1 dollar | 1" over "euro", "up to 1.5 | 1.5 to 3 | 3 – 5 | 6 | 7" over "years of age": rows of the
    # header, not of figures; "4 | phosphates" is a figure and a text beside it
    figures = {col for cols in columns_of.values() for col in cols}
    for r in [r for r in columns_of if r in rows]:
        names = [c for c in rows[r] if c.number is None and _LETTER_RE.search(c.text)]
        numbers = [c.number for c in rows[r] if c.col in columns_of[r]]
        if len(names) >= len(columns_of[r]) and min(c.col for c in names) >= left and (
                all(n == 1 or _is_year(n, last_year) for n in numbers) or (len(numbers) > 1 and all(n < 100 for n in numbers) and all(_over([c], figures) for c in names))):
            del columns_of[r]
        elif numbers and all(_is_year(n, last_year) for n in numbers) and all(  # "2015◊ | 2016◊ | 2017"
                c.number is not None or is_period(c.text) for c in rows[r] if c.col >= left) and any(
                c.number is None for c in rows[r] if c.col >= left):
            del columns_of[r]
    for r in _rows_of_years(top.observations, last_year or 2100):
        columns_of.pop(r, None)
    between = _between(rows, columns_of, left) if columns_of else []
    if not between:
        return []

    texts: dict[int, dict[int, str]] = {r: {} for r in rows}
    for c in grid.cells:  # a figure over two rows is one of the first of them
        for r in range(c.row, c.row + (c.row_span if c.number is None else 1)):
            if r in texts and c.text.strip():
                texts[r].update(dict.fromkeys(range(c.col, c.col + c.col_span), " ".join(c.text.split())))
    everywhere = {col for cols in columns_of.values() for col in cols}
    above = [r for r in rows if r < top.header_rows[0] and top.unit and top.unit in (c.text.strip() for c in rows[r])]
    first = current = _Header([_Row("unit", {}) for _ in above[-1:]] + [
        _Row(_kind(rows.get(r, []), texts.get(r, {}), everywhere, left), texts.get(r, {})) for r in top.header_rows])
    out: list[LowerTable] = []
    for run, end in zip(between, [r[0] for r in between[1:]] + [grid.n_rows], strict=True):
        figures = {col for r, cols in columns_of.items() if run[0] <= r < end for col in cols}
        current = current.below(run, rows, texts, figures, left)
        if current.header or current.unit or any(current.label(c) != first.label(c) for c in figures):
            labels = {col: current.label(col) for col in range(left, grid.n_cols)}
            out.append(LowerTable(run[0], end, labels, current.title, current.line(), current.header))
    return out


def relabel(grid: Grid, top: Normalised, obs: list[dict], heading: Callable[[LowerTable | None], object],
            last_year: int | None = None) -> int:
    """Gives the figures ``obs`` of a sheet the labels of the headers they stand under; returns the
    number of the labels changed.

    A column has one label in a table, so the columns under a lower header are numbered anew:
    ``NEXT`` * n + the column, with the place of the cell in ``source_col``. Those with the label they
    had stay, as long as the ``heading`` of the lower table (what its title and unit say) is that of
    the sheet. ``below``: the lower table of a figure; ``row_year``: the year in a cell of its own beside the
    name of the row ("of them, in Yerevan | 2014 | 4116")."""
    changed = 0
    numbers: dict[tuple, int] = {}
    parts = lower_tables(grid, top, last_year)
    years = _years_of_rows(grid) if parts else {}
    for part in parts:
        figures = [o for o in obs if part.first <= o["row"] < part.end]
        own = heading(part)
        same = own == heading(None)
        labels = {o["col"]: part.labels.get(o["col"]) for o in figures}
        # "current prices | II | quarter" of two rows; under a year the numeral is read alone
        labels |= {c: quarters_in_full(x) for c, x in labels.items() if x and not any(p.year for p in find_periods(x))}
        n = numbers.setdefault((tuple(sorted(labels.items(), key=lambda x: x[0])), own), len(numbers) + 1)
        for o in figures:
            o["below"] = part
            if (year := years.get(o["row"])) and year[0] < o["col"]:
                o["row_year"] = year[1]
            label = labels[o["col"]]
            changed += label != o["col_label"]
            if same and label == o["col_label"]:
                continue
            o.update(source_col=o.get("source_col", o["col"]), col=n * NEXT + o["col"], col_label=label)
    return changed


def _years_of_rows(grid: Grid) -> dict[int, tuple[int, int]]:
    """{row: (column, year)} of the years that stand in a cell of their own before the first figure of a row."""
    out: dict[int, tuple[int, int]] = {}
    first = {}
    for c in grid.cells:
        if c.number is not None:
            first[c.row] = min(c.col, first.get(c.row, c.col))
    for c in grid.cells:
        if c.number is None and c.col < first.get(c.row, 0) and (year := _YEAR_CELL_RE.fullmatch(c.text)):
            out[c.row] = c.col, int(year[1])
    return out


def _rows_of_years(obs: list[dict], last_year: int) -> list[int]:
    """Rows of a header with the years written as figures: "Financing sources | 2011 | 2012 | 2013". Not
    "Moldova | 2011 | 2011" of those who crossed the border."""
    from .bulletin import year_cells  # which reads the sheets with this module

    years = year_cells(obs)
    rows: dict[int, list[dict]] = {}
    for o in obs:
        rows.setdefault(o["row"], []).append(o)
    out = []
    for r, cells in rows.items():
        named = {o["value"] for o in cells}
        if all((r, o["col"]) in years for o in cells) and len(named) > 1 and max(named) <= last_year:
            out.append(r)
    return out


def _between(rows: dict[int, list[Cell]], columns_of: dict[int, set[int]], left: int) -> list[list[int]]:
    """The rows without figures between those with figures, where one has text over the figures."""
    listed = {c.col for r in rows if r not in columns_of for c in rows[r] if c.col >= left and _is_range(c.text)}
    days = {col for col in listed if (found := [c for r in columns_of for c in rows.get(r, []) if c.col == col and c.number is not None])
            and all(c.number < 32 and _DAYS_RE.fullmatch(c.text) for c in found)}
    ranges = {c.col for r in columns_of for c in rows.get(r, []) if c.col >= left and c.number is None and _is_range(c.text)}
    out: list[list[int]] = []
    run: list[int] = []
    for row in sorted(r for r in rows if r > min(columns_of)):
        if row in columns_of:
            if run:
                out.append(run)
            run = []
        # where other rows have them too, "23-24" stand for a figure as well, and so do days under a day
        elif not (any(_NO_FIGURE_RE.fullmatch(c.text) or (c.col in ranges and _is_range(c.text)) for c in rows[row] if c.col >= left)
                or [c.col in days for c in rows[row] if c.col >= left and _is_range(c.text)] == [True]):
            run.append(row)
    return [run for run in out if any(c.col + c.col_span > left for r in run for c in rows[r])]


def _is_year(number: float | None, last_year: int | None) -> bool:
    return number is not None and 1900 <= number <= (last_year or 2100) and not number % 1


def _is_range(text: str) -> bool:
    return bool(_RANGE_RE.fullmatch(text)) and not find_periods(text)


def _over(cells: list[Cell], figures: set[int]) -> int:
    return sum(any(c.col <= col < c.col + c.col_span for c in cells) for col in figures)


def _kind(row: list[Cell], texts: dict[int, str], figures: set[int], left: int) -> str:
    """What a row without figures is: see :class:`_Row`, "title" for a title or note, "" for a name of a row."""
    if all(_CONTINUED_RE.fullmatch(c.text) for c in row):
        return "title"
    if min(c.col for c in row) < left and all(_OF_THEM_RE.fullmatch(" ".join(c.text.split())) for c in row):
        return ""  # over the names of the rows, maybe in each of the tables side by side
    cells = [c for c in row if c.col + c.col_span > left]
    if not cells:
        return "names" if texts and any(col in texts for col in figures) else ""  # covered by cells from above
    if len(cells) == 1:
        text = " ".join(cells[0].text.split())
        # a line that stood over all columns may miss those added later
        if 2 * _over(cells, figures) > len(figures):
            if is_period(text):
                return "period"
            if is_unit(text):
                return "ratio" if _RATIO_RE.search(text) else "unit"
            # or the last line of one: "by regions, February 2016"
            if _looks_like_title(text) or (text[:1].islower() and find_periods(text)):
                return "title"
            return "names" if len(figures) == 1 and cells[0].col >= left else "group"
        return "unit" if is_unit(text) else "title" if _looks_like_title(text) else "part"
    found = [texts[col] for col in figures if col in texts]
    if found and all(is_period(x) for x in found):
        return "periods"
    return "units" if found and all(is_unit(x) for x in found) else "names"


@dataclass
class _Header:
    rows: list[_Row]
    title: str | None = None
    unit: str | None = None
    header: bool = False
    whole: str | None = None  # the title of the table whose part "բ) women" is

    def label(self, col: int) -> str | None:
        """The label of a column as :func:`~armstat.extract.grid.normalise` makes it."""
        path = [r.texts[col] for r in self.rows if r.kind != "unit" and r.texts.get(col)]
        return " | ".join(p for i, p in enumerate(path) if i == 0 or p != path[i - 1]) or None

    def line(self) -> str | None:
        """The unit: said of the table or, in the first header of a sheet, by a line of its own: "units" over "Total"."""
        last = next((r for r in reversed(self.rows) if r.slot() == "unit" and r.texts), None)
        return self.unit or (_text(last) if last and last.kind == "unit" else None)

    def below(self, run: list[int], rows: dict[int, list[Cell]], texts: dict[int, dict[int, str]], figures: set[int],
              left: int) -> _Header:
        """The header that holds below the rows ``run``."""
        kinds = {r: _kind(rows[r], texts[r], figures, left) for r in run}
        block = self._header_block(run, rows, texts, figures, kinds, left)
        lines = [r for r in _next_to(run, rows, kinds) if not block or r > block[-1]]
        head = self
        if block:
            own = [_Row(kinds[r] if kinds[r] != "part" else "names", texts[r]) for r in block]
            alone = {r.kind for r in own}
            title, first = _title(rows, kinds, [r for r in run if r < block[0]])
            if alone == {"names"} and title is None and all(any(_same_names(r, x, figures) for x in self.rows if r.kind == x.kind) for r in own):
                return self._with_lines(lines, kinds, rows, texts, figures, left)  # the header is printed again
            grouped = any(r.kind == "group" for r in self.rows)  # "by the new method" in the place of "by the former method"
            if alone <= {"units"} or (alone == {"units", "group"} and grouped and title is None) or (alone <= {"periods", "units"} and title is None and not any(
                    kinds[r] in ("", "part") for r in run if r < block[0])):
                keep = [r for r in self.rows if r.kind not in alone]
                if any(r.kind in ("names", "periods") for r in keep):
                    return replace(self, rows=[*keep, *own])._with_lines(lines, kinds, rows, texts, figures, left)
            # the unit of a chart further up is not that of a table with a title
            unit = next((r for r in reversed(run) if first - 1 <= r < block[0] and _is_unit_line(r, rows, kinds)), None)
            unit = next((r for r in reversed(block) if kinds[r] == "unit"), unit)
            whole = self.whole if title is None or _PART_RE.match(title) else None
            if title and whole:
                title = f"{whole} {title}"
            elif title and (part := re.search(r"\s" + _PART_RE.pattern, title)):
                whole = title[:part.start()]
            # a table without a title goes on with the one above
            head = _Header(own, title or self.title, _line(rows[unit]) if unit is not None else None if title else self.unit, True, whole)
        return head._with_lines(lines, kinds, rows, texts, figures, left)

    @staticmethod
    def _header_block(run: list[int], rows: dict[int, list[Cell]], texts: dict[int, dict[int, str]], figures: set[int],
                      kinds: dict[int, str], left: int) -> list[int]:
        """The last rows of ``run`` on end that name the columns."""
        blocks: list[list[int]] = []
        for r in run:
            if kinds[r] not in ("names", "periods", "units", "part", "period", "group"):
                after = blocks and blocks[-1][-1] == r - 1
                if after and kinds[r] == "unit" and 2 * _over(rows[r], figures) <= len(figures):
                    kinds[r] = "part"  # "Average pension, | drams" of two rows is no line of units
                # "organisations with 1 employee and more", "%, 2019 / 2018" over all columns, "total | state"
                elif not (after and kinds[r] in ("unit", "ratio") and kinds[r - 1] == kinds.get(r + 1) == "names"):
                    continue
            reach = max((c.row + c.row_span for b in blocks[-1:] for x in b for c in rows[x]), default=0)
            if blocks and (blocks[-1][-1] == r - 1 or reach >= r):
                blocks[-1].append(r)
            else:
                blocks.append([r])
        for block in reversed(blocks):
            named = [i for i, r in enumerate(block) if kinds[r] in ("names", "periods", "units")]
            if not named:
                continue
            block = block[:named[-1] + 1 + sum(1 for r in block[named[-1] + 1:] if kinds[r] == "part")]
            # "at the end of the month, mln drams" at the edge of the table, maybe under the last line of the title
            for i, r in enumerate(block[:2]):
                line = _line(rows[r])
                if kinds[r] != "part" or i + 1 == len(block) or (i and min(c.col for c in rows[block[0]]) >= left):
                    break
                if _unit(line)[0] or is_unit(line) or _WHEN_RE.fullmatch(line):
                    kinds[r] = "" if _WHEN_RE.fullmatch(line) else "unit"
                    kinds |= dict.fromkeys(block[:i], "title")
                    block = block[i + 1:]
                    break
            if 2 * len({col for r in block for col in figures if col in texts[r]}) >= len(figures):
                return block
        return []

    def _with_lines(self, lines: list[int], kinds: dict[int, str], rows: dict[int, list[Cell]], texts: dict[int, dict[int, str]],
                    figures: set[int], left: int) -> _Header:
        """Lines take the place of those of their kinds and end the lines that stood below these."""
        grouped = any(r.kind == "group" for r in self.rows)
        new = [_Row(kinds[r], dict.fromkeys(range(left, 1 + max(max(texts[x], default=0) for x in texts)),
                                            _MARK_RE.sub("", _line(rows[r])))) for r in lines
               # the name of a group of rows is their name, not that of a column, if the first has none
               if kinds[r] != "group" or grouped or min(c.col for c in rows[r]) >= left]
        if not new:
            return self
        slots = {r.slot() for r in new}
        place = min((i for i, r in enumerate(self.rows) if r.kind in _LINES and r.slot() in slots), default=len(self.rows))
        # "by the former method" over all columns is all their name: it holds for the rows in % too
        stay = slots == {"unit"} and all(r.kind in ("unit", "group") for r in self.rows)
        # "2021" over all columns holds below "drams" and "%, to the previous month", but not below "%, 2021 / 2020"
        # and "2022" over the drams of the next year ends "%, 2021 / 2020"
        dated = len(slots) == 1 and any(p.year for r in new for p in find_periods(_text(r)))
        kept = [r for i, r in enumerate(self.rows) if r.kind not in _LINES or (stay and r.kind == "group") or (
            not (dated and any(p.year for p in find_periods(_text(r))))
            if (r.kind == "period" and slots == {"unit"}) or (r.kind == "ratio" and slots == {"period"}) else i < place)]
        unit = next((r for r in reversed(new) if r.slot() == "unit"), None)
        return replace(self, rows=[*kept, *new], unit=self.line() if unit is None else None if unit.kind == "ratio" else _text(unit))


def _same_names(a: _Row, b: _Row, figures: set[int]) -> bool:
    return all("".join(_LETTER_RE.findall(a.texts.get(c, ""))).lower() == "".join(_LETTER_RE.findall(b.texts.get(c, ""))).lower()
               for c in figures)


def _next_to(run: list[int], rows: dict[int, list[Cell]], kinds: dict[int, str]) -> list[int]:
    """The lines over the columns right above the figures, up to a title, a name of a row or a gap."""
    out: list[int] = []
    for r in reversed(run):
        if kinds[r] not in _LINES or (out and out[0] - r > 1):
            break
        out.insert(0, r)
    return out


def _title(rows: dict[int, list[Cell]], kinds: dict[int, str], above: list[int]) -> tuple[str | None, int]:
    """The lines right above a header but that of the unit, and the first row of them; notes to the table
    before stand apart. A title may stand apart from its second line in brackets and from "ա) total"."""
    out: list[str] = []
    last = 0
    for r in reversed(above):
        if _is_unit_line(r, rows, kinds) or _CONTINUED_RE.fullmatch(_line(rows[r])):
            continue
        if (out and last - r > (2 if out[0].startswith("(") or _PART_RE.match(out[0]) else 1)) or _NOTE_RE.match(_line(rows[r])):
            break
        out.insert(0, _line(rows[r]))
        last = r
    return " ".join(out) or None, last


def _is_unit_line(r: int, rows: dict[int, list[Cell]], kinds: dict[int, str]) -> bool:
    return kinds[r] in ("unit", "ratio") or (not kinds[r] and is_unit(_line(rows[r])))  # "units" over the names of rows


def _line(row: list[Cell]) -> str:
    return " ".join(x for c in row for x in c.text.split())


def _text(row: _Row) -> str:
    return next(iter(row.texts.values()))
