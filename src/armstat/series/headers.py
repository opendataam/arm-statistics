"""Column headers of a grid read again where the figures stand under a wrong year.

The extracted observations take the label of a column from the header cells right above it. In
``fsp`` that often gives a wrong period:

* a Word table goes on on the next page with a copy of its header, and the cells of the header and
  those of the rows below end at slightly different places: "2015" lies over the figures of 2015 and
  a part of those of the first quarter of 2016. The first cell after the label of a row is still
  that of the first column, so the cells of a full row go with the columns in their order;
* one of the years has the number of a footnote, "2023 | 2024 | 2025 | 2026¹" with "20261" in the
  cell: the row is then no row of years but one of figures, and no column has a year;
* the quarters are abbreviated, "2016 | I եռ." or "I եռ./qrtr", or cut into pieces, which is no period for
  :mod:`armstat.series.phrases`: the quarter would stay in the name of the variable, and the
  figures would get the period of "2016".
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
MAX_YEARS_BETWEEN = 5  # columns: "1996 | 2001 | 2002"


def to_grid(source: str, cells: list[dict], caption: str | None = None) -> Grid:
    """The grid of the cells of :meth:`Context.staging_cells`."""
    return Grid(source=source, caption=caption, cells=[
        Cell(row=c["row"], col=c["col"], text=c["text"] or "", number=c["number"], row_span=c["row_span"] or 1,
             col_span=c["col_span"] or 1) for c in cells])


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


def labels_in_order(grid: Grid, header_rows: list[int], rows: set[int]) -> dict[tuple[int, int], str | None]:
    """{(row, column): label} of the cells of ``rows`` that do not lie under the header cell of their
    column. Only rows with as many cells as the header has columns tell it; the first cell of each
    is the row label."""
    if not header_rows:
        return {}
    header = [c for c in grid.cells if c.row in header_rows]
    columns = sorted((c.col, c.col + c.col_span) for c in header if c.col > 0 and not any(
        d.row >= c.row + c.row_span and c.col <= d.col < c.col + c.col_span for d in header))
    by_row: dict[int, list[Cell]] = {}
    for c in grid.cells:
        if c.row in rows and c.col > 0:
            by_row.setdefault(c.row, []).append(c)
    filled = grid.filled()
    out: dict[tuple[int, int], str | None] = {}
    for row, cells in by_row.items():
        if len(cells) != len(columns):
            continue
        for c, (first, end) in zip(sorted(cells, key=lambda c: c.col), columns, strict=True):
            if not first <= c.col < end:
                out[(row, c.col)] = _label(filled, header_rows, first)
    return out
