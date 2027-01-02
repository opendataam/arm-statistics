"""Column headers of a grid read again where the figures stand under a wrong one.

The extracted observations take the label of a column from the header cells right above it. That
may be the header of another column or none, and the figure gets a wrong name and period:

* the cells of the header of a Word table, or of a sheet copied from one, and those of the rows
  below end at slightly different places: "2015" lies over the figures of 2015 and a part of those
  of the first quarter of 2016, or the first figure of a row under the header of the row labels.
  The first cell after the label of a row is still that of the first column, so the cells go with
  the columns in their order;
* one of the years has the number of a footnote, "2023 | 2024 | 2025 | 2026¹" with "20261" in the
  cell: the row is then no row of years but one of figures, and no column has a year;
* the quarters are abbreviated, "2016 | I եռ." or "I եռ./qrtr", or cut into pieces, which is no period for
  :mod:`armstat.series.phrases`: the quarter would stay in the name of the variable, and the
  figures would get the period of "2016".

The first is read right in every bulletin, the other two in ``fsp``.
"""

from __future__ import annotations

import re

from ..extract.grid import Cell, Grid, Normalised, normalise
from ..extract.numbers import is_year_like

_YEAR_NOTE_RE = re.compile(r"((?:19|20)\d\d)[1-9]?(?:,[1-9]?)?")  # a year, maybe with numbers of footnotes: "20142,3"
_NO_ROW_LABEL_RE = re.compile(r"\W*(?:չափի\s*միավոր\W*)?", re.I)  # the header of the column of units
_HEADING_RE = re.compile(r"գլխաքանակը", re.I)  # "Կովերի գլխաքանակը": the heading as the label of the row of years
# "I եռ.", "I եռ./qrtr", "I եռ. qrtr 1" and the word cut by the lines of a header: "I | եռամս- | յակ"
_QUARTER_RE = re.compile(r"(?:(?<=[\s|(-])|(?<=\d\d\d\dթ)|(?<=թ\.)|^)(IV|I{1,3})[\s|]*(?:" + r"[\s|-]*".join(("ե", "[ռո]", "ա", "մ", "ս", "յ?", "ա", "կ"))
                         + r"|ե[ռո](?:\s*\.|(?!\w))(?:\s*/?\s*qrtr\.?(?:\s*\d(?!\d))?)?)", re.I)
_NO_FIGURE_RE = re.compile(r"\s*(?:[-–—−…. ]+|[xXхХ])\s*")  # in the place of a figure
MAX_YEARS_BETWEEN = 5  # columns: "1996 | 2001 | 2002"


def to_grid(source: str, cells: list[dict], caption: str | None = None) -> Grid:
    """The grid of the cells of :meth:`Context.staging_cells`."""
    return Grid(source=source, caption=caption, cells=[
        Cell(row=c["row"], col=c["col"], text=c["text"] or "", number=c["number"], row_span=c["row_span"] or 1,
             col_span=c["col_span"] or 1, is_piece=c.get("is_piece", False)) for c in cells])


# ------------------------------------------------------------------ quarters

def quarters_in_full(label: str | None) -> str | None:
    """"2016 | I եռ./qrtr" -> "2016 | I եռամսյակ"."""
    return _QUARTER_RE.sub(r" \1 եռամսյակ", label).replace("  ", " ").strip() if label else label


# ------------------------------------------------------------------ years with footnotes

def noted_years(row: list[dict], last_year: int) -> dict[int, int] | None:
    """{column: year} when the figures of a row are years and some have the number of a footnote.

    Such a row has no label, and its years go on from left to right, once or for each group of
    columns ("2016 | 20171 | 2018 | 2016 | 20171 | 2018"); average wages of "20307 | 19773 | 20341" do
    not. In two PDF tables of livestock the heading above the years is their label.
    ``last_year``: the latest year a column can have."""
    heading = all(_HEADING_RE.search(o["row_label"] or "") for o in row)
    if len(row) < 2 or not (heading or all(_NO_ROW_LABEL_RE.fullmatch(o["row_label"] or "") for o in row)):
        return None
    row = sorted(row, key=lambda o: o["col"])
    texts = ["".join((o["value_text"] or "").split()) for o in row]
    found = [_YEAR_NOTE_RE.fullmatch(x) for x in texts]
    if not all(found) or (all(len(x) == 4 for x in texts) and not heading):
        return None
    years = [int(m.group(1)) for m in found if m]
    steps = [b - a for a, b in zip(years, years[1:], strict=False)]
    if (min(years) < 1990 or max(years) > last_year or not any(s > 0 for s in steps)
            or not all(0 <= s <= MAX_YEARS_BETWEEN or b == years[0] for s, b in zip(steps, years[1:], strict=True))):
        return None
    return {o["col"]: y for o, y in zip(row, years, strict=True)}


def with_years(grid: Grid, row: int, years: dict[int, int]) -> Normalised:
    """The grid read with the years of :func:`noted_years` in their row; the rows before with another
    number, that of the table ("3.10"), are the heading of the table."""
    if any(c.row < row and c.number is not None and not is_year_like(c.number) for c in grid.cells):
        grid.cells = [c for c in grid.cells if c.row >= row]
    for c in grid.cells:
        if c.row == row and c.col in years:
            c.text, c.number = str(years[c.col]), float(years[c.col])
    return normalise(grid)


# ------------------------------------------------------------------ columns by their order

def _label(filled: list[list[str]], header_rows: list[int], col: int) -> str | None:
    """The label of a column as :func:`normalise` makes it."""
    path = [" ".join(filled[r][col].split()) for r in header_rows if filled[r][col].strip()]
    return " | ".join(p for i, p in enumerate(path) if i == 0 or p != path[i - 1]) or None


def _in_a_row(cells: set[tuple[int, int]]) -> list[tuple[int, int, bool]] | None:
    """The places of a row from left to right, (first column, end, whether a cell is there): Word cells
    adjoin each other, so what lies between two of them is a cell without text. ``None``: they overlap."""
    out: list[tuple[int, int, bool]] = []
    end = 0
    for first, last in sorted(cells):
        if first < end:
            return None
        if first > end:
            out.append((end, first, False))
        out.append((first, last, True))
        end = last
    return out


def header_columns(grid: Grid, header_rows: list[int]) -> list[tuple[int, int, bool]] | None:
    """The columns the header names, the one of the row labels first; a cell over several of them
    ("Import", the name of a marz across the table) is no column. ``None``: its rows do not agree."""
    cells = {(c.col, c.col + c.col_span) for c in grid.cells if any(c.row <= r < c.row + c.row_span for r in header_rows)}
    firsts = {first for first, _ in cells}
    cells = {(a, b) for a, b in cells if not any(a < x < b for x in firsts)}
    cells = {(a, b) for a, b in cells if not any((x, y) != (a, b) and a <= x and y <= b for x, y in cells)}
    columns = _in_a_row(cells)
    # the other tables of a sheet may be wider: what lies right of the header is no column of it
    if columns and columns[-1][1] < grid.n_cols and grid.source != "sheet":
        columns.append((columns[-1][1], grid.n_cols, False))
    return columns


def _next_header(grid: Grid, header_rows: list[int], columns: list[tuple[int, int, bool]]) -> int:
    """The row where the next table of a sheet begins, with a header of its own: names of columns or
    years and no figure. No header are the name of a row, which begins at the left edge ("incl.:") or
    goes on from the row above, a line over all columns ("January-June 2019") and a row with a dash or
    "x" for a figure."""
    rows: dict[int, list[Cell]] = {}
    for c in grid.cells:
        if c.row > header_rows[-1] and c.text.strip():
            rows.setdefault(c.row, []).append(c)
    first = grid.n_cols  # the first column with figures so far
    of_a_row = -1  # the last row with figures or the rest of its name
    for row in sorted(rows):
        cells = sorted(rows[row], key=lambda c: c.col)
        figures = [c for c in cells if c.number is not None]
        if len(figures) > 1 and all(is_year_like(c.number, c.text) for c in figures):
            return row
        if figures:
            first, of_a_row = min(first, figures[0].col), row
        elif not any(_NO_FIGURE_RE.fullmatch(c.text) for c in cells) and (names := [c for c in cells if c.col > 0]):
            begin, end = names[0].col, names[0].col + names[0].col_span
            if len(cells) == 1 and begin < first and row == of_a_row + 1:
                of_a_row = row
            elif len(names) > 1 or begin > first or end < columns[-1][1] or sum(begin <= x < end for x, *_ in columns) < 2:
                return row
    return grid.n_rows


def _within(cells: set[tuple[int, int]], columns: list[tuple[int, int, bool]]) -> bool:
    """Whether every cell lies in one column or over whole columns."""
    return not any(max(a, first) < min(b, end) and not (first <= a and b <= end) and not (a <= first and end <= b)
                   for a, b in cells for first, end, _ in columns)


def columns_in_order(grid: Grid, header_rows: list[int], figures: dict[int, list[int]]) -> dict[tuple[int, int], int]:
    """{(row, column of the cell): first column of its header} of the figures of the rows whose cells
    do not lie under the headers of their columns. ``figures``: the columns with figures of every row.

    A row without empty cells and with as many cells as the header has columns is shifted when two
    of its figures lie under one header, one lies under that of the row labels or a cell lies across
    the edge of a column; its cells go with the columns in their order. A row with empty cells shows
    nothing itself: it goes like a shifted one when all its cells are laid out the same way. Where
    a row that lies right has these cells too, the nearest of them tells.

    A sheet is shifted only when its figures take several columns, and its header holds up to the
    next one: a sheet may have several tables, whose rows may happen to have as many cells."""
    columns = header_columns(grid, header_rows) if header_rows else None
    if not columns or len(columns) < 2:
        return {}
    unnamed: set[int] = set()  # columns without a name in a sheet, where two tables may lie side by side
    if grid.source == "sheet":
        if not any(c.number is not None and c.col_span > 1 for c in grid.cells):
            return {}
        end, filled = _next_header(grid, header_rows, columns), grid.filled()
        figures = {row: cols for row, cols in figures.items() if row < end}
        unnamed = {i for i, (first, *_) in enumerate(columns) if not any(filled[r][first].strip() for r in header_rows)}
    under = {x: i for i, (first, end, _) in enumerate(columns) for x in range(first, end)}
    rows: dict[int, set[tuple[int, int]]] = {row: set() for row in figures}
    for c in grid.cells:
        for row in range(c.row, c.row + c.row_span):
            if row in rows:
                rows[row].add((c.col, c.col + c.col_span))

    layouts: dict[frozenset, dict[tuple[int, int], int]] = {}  # the cells of a full row: {cell: its column}
    rows_of: dict[frozenset, list[int]] = {}
    shifted: set[frozenset] = set()
    for row, cells in rows.items():
        places = _in_a_row(cells)
        if places is None or not all(filled for *_, filled in places):
            continue
        key = frozenset(cells)
        lies = [under.get(c, len(columns)) for c in figures[row]]
        right = len(set(lies)) == len(lies) and 0 not in lies
        if (len(places) == len(columns) and 0 not in figures[row] and not (right and _within(cells, columns))
                and not any(a in figures[row] for i, (a, *_) in enumerate(places) if i in unnamed)):
            shifted.add(key)
            layouts[key] = {(a, b): i for i, (a, b, _) in enumerate(places)}
        elif right:
            layouts.setdefault(key, {cell: under.get(cell[0], len(columns)) for cell in cells})
        else:
            continue
        rows_of.setdefault(key, []).append(row)
    if not shifted:
        return {}

    out: dict[tuple[int, int], int] = {}
    for row, cells in rows.items():
        key = frozenset(cells)
        if key not in layouts:
            own = [c for c in cells if c[0] >= min(figures[row])]
            fits = [k for k in rows_of if all(c in layouts[k] for c in own)]
            if not any(k in shifted for k in fits):
                continue
            key = min(fits, key=lambda k: min((abs(r - row), r) for r in rows_of[k]))
        if key in shifted:
            out.update({(row, a): columns[layouts[key][a, b]][0] for a, b in cells if a in figures[row]})
    return out


def labels_in_order(grid: Grid, header_rows: list[int], figures: dict[int, list[int]]) -> dict[tuple[int, int], tuple[int, str | None]]:
    """{(row, column of the cell): (first column of its header, label)} of the figures of
    :func:`columns_in_order`."""
    return labels_under(grid, header_rows, columns_in_order(grid, header_rows, figures))


def labels_under(grid: Grid, header_rows: list[int], moved: dict[tuple[int, int], int]) -> dict[tuple[int, int], tuple[int, str | None]]:
    """The same for figures whose columns are known: {(row, column of the cell): first column of its header}."""
    filled = grid.filled() if moved else []
    return {cell: (col, _label(filled, header_rows, col)) for cell, col in moved.items()}
