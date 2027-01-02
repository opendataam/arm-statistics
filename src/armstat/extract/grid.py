"""Uniform table model and heuristic normalisation of statistical tables.

Every table found in a spreadsheet sheet, a Word document or a PDF page is converted to a
:class:`Grid` - a rectangular matrix of cells with merged ranges. Grids are stored as-is
(``table_cells``) and additionally normalised into *observations*: one record per numeric
data cell with its row label (stub) and column header path.

Armstat tables follow a typical layout::

    title row(s)                     "1.2 Industrial output by marzes"
    unit row                         "mln. drams"
    header row(s), often merged      |        | 2024 | 2025 | 2025 in % to 2024 |
    data rows with stub labels       | Total  | 10.1 | 11.2 | 110.9             |
                                     |  incl.:|      |      |                   |
                                     | Yerevan|  5.0 |  5.5 | 110.0             |

The heuristics below detect the stub columns, header rows, title and unit. They work for
the majority of tables; results are flagged so that users can filter by confidence.

The numbers of the rows ("1.", "2.", "3.") are a part of the labels, not figures. Where they stand right of
the first figures, they begin a second table beside the first, whose figures take the labels next to them::

    | 1. | Mane  | 914 | 1. | Narek | 1200 |
    | 2. | Ani   | 733 | 2. | Davit | 1111 |

So are the numbers of observation points, when the header calls the column that ("Դիտակետի համարը").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .numbers import (
    CUT_MARK,
    comma_kind,
    holds_several_numbers,
    is_year_like,
    parse_number,
    uses_comma_thousands,
)

_UNIT_RE = re.compile(
    r"(млн|млрд|тыс\.|тысяч|процент|%|драм|долл|тонн|человек|"  # ru
    r"մլն|մլրդ|հազ\.|հազար|դրամ|դոլար|տոննա|մարդ|տոկոս|"  # hy
    r"\bmln\b|\bmillion|\bbillion|thousand|\bdrams?\b|\busd\b|tonnes|\bpersons\b|percent)",
    re.I,
)
_NAV_RE = re.compile(r"^(back to contents|վերադառնալ|назад|к содержанию|բովանդակություն$)", re.I)
_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
MAX_YEARS_APART = 15  # a table does not go further back or ahead from the years its title names
_INCLUDING_RE = re.compile(r"^(այդ թվում|որից|в том числе|из них|including|of which|incl\.)", re.I)


MAX_GRID_SIZE = 5_000_000  # rows x cols above which normalisation is skipped


@dataclass
class Cell:
    row: int
    col: int
    text: str
    number: float | None = None
    row_span: int = 1
    col_span: int = 1
    is_formula: bool = False
    is_piece: bool = False  # a piece of a number that a line of a PDF table cuts, not a value

    @property
    def published(self) -> str:
        """The text for the staging files, with the mark of a piece of a number ("101.│")."""
        return self.text + CUT_MARK if self.is_piece else self.text


@dataclass
class Grid:
    """A table: sparse master cells plus merged ranges (spans on the master cell)."""

    source: str  # 'sheet' | 'docx' | 'pdf'
    cells: list[Cell] = field(default_factory=list)
    name: str | None = None  # sheet name, if any
    page_no: int | None = None  # PDF page (1-based), if any
    caption: str | None = None  # text found right before the table (Word/PDF)
    hidden: bool = False  # hidden spreadsheet sheet

    @property
    def n_rows(self) -> int:
        return max((c.row + c.row_span for c in self.cells), default=0)

    @property
    def n_cols(self) -> int:
        return max((c.col + c.col_span for c in self.cells), default=0)

    def clip_spans(self) -> None:
        """Clip merged spans to the extent of the actual content (some sheets merge whole rows)."""
        if not self.cells:
            return
        max_r = max(c.row for c in self.cells) + 1
        max_c = max(c.col for c in self.cells) + 1
        for c in self.cells:
            c.row_span = max(1, min(c.row_span, max_r - c.row))
            c.col_span = max(1, min(c.col_span, max_c - c.col))

    def filled(self) -> list[list[str]]:
        """Dense text matrix where merged ranges repeat the master text."""
        m = [["" for _ in range(self.n_cols)] for _ in range(self.n_rows)]
        for c in self.cells:
            for r in range(c.row, c.row + c.row_span):
                for k in range(c.col, c.col + c.col_span):
                    m[r][k] = c.text
        return m

    def dense(self) -> list[list[Cell | None]]:
        m: list[list[Cell | None]] = [[None] * self.n_cols for _ in range(self.n_rows)]
        for c in self.cells:
            m[c.row][c.col] = c
        return m


@dataclass
class Normalised:
    title: str | None
    unit: str | None
    header_rows: list[int]
    stub_cols: list[int]
    first_data_row: int | None
    observations: list[dict]
    quality: str  # 'good' | 'partial' | 'none'
    n_row_numbers: int = 0  # numbers of the rows or points that stand where figures would, not at the left edge


def _is_texty(cell: Cell | None) -> bool:
    return cell is not None and bool(cell.text.strip()) and cell.number is None


def _row_numbers(row: list[Cell | None]) -> list[Cell]:
    return [c for c in row if c is not None and c.number is not None]


def _is_column_numbering(nums: list[Cell]) -> bool:
    vals = [c.number for c in nums]
    if len(vals) < 2 or not all(float(v).is_integer() for v in vals):
        return False
    return all(b - a == 1 for a, b in zip(vals, vals[1:], strict=False))


_ROW_NUMBER_RE = re.compile(r"[1-9]\d{0,2}\.?")
_LETTERS_RE = re.compile(r"[^\W\d_]{2}")
# the header of a column of row numbers: "Հ/Հ", "№", "NN", "п/п"
_NUMBERING_HEADER_RE = re.compile(r"[\W_]*(?:հ\s*/\s*հ|№(?:\s*п\s*/\s*п)?|NN?|п\s*/\s*п)[\W_]*", re.I)
MIN_NUMBERED_ROWS = 3


def _numbering_columns(dense: list[list[Cell | None]], filled: list[list[str]], row_kind: list[str]) -> dict[int, set[int]]:
    """{column: its rows} of the columns that number the rows of the table and hold no figures.

    All numbers of such a column go up by one from row to row, and a label follows each of them. That may
    also be true of figures (the classes of water quality "3 | 4 | 5" before the names of substances) or of
    codes, so one more sign is needed: the numbers are written with a point; the header says so; they are
    those of the table on the left, row by row; or they begin at 1 and have no label on the left."""
    runs: dict[int, dict[int, Cell]] = {}  # {column: {row: number}}
    for k in range(len(dense[0]) - 1):
        cells = [(r, c) for r, row in enumerate(dense) if (c := row[k]) is not None and c.number is not None]
        run: dict[int, Cell] = {}
        above = None  # the last number above the run
        for r, c in reversed(cells):
            label = dense[r][k + c.col_span] if k + c.col_span < len(dense[r]) else None
            if (c.is_piece or not _ROW_NUMBER_RE.fullmatch(c.text) or not _is_texty(label)
                    or not _LETTERS_RE.search(label.text) or run and next(reversed(run.values())).number != c.number + 1):
                above = r
                break
            run[r] = c
        # the number above may be one of the header: the number of the column or a year
        if len(run) >= MIN_NUMBERED_ROWS and (above is None or not any(
                row_kind[r] == "data" for r, _ in cells if r <= above)):
            runs[k] = run
    out: dict[int, set[int]] = {}
    for k, run in runs.items():
        top = min(run)
        header = next((t for r in range(top - 1, -1, -1) if (t := filled[r][k].strip())), "")
        if (2 * sum(c.text.endswith(".") for c in run.values()) > len(run)
                or _NUMBERING_HEADER_RE.fullmatch(header)
                or any(all(r in runs[j] and runs[j][r].number == c.number for r, c in run.items()) for j in out)
                or run[top].number == 1 and not any(_LETTERS_RE.search(filled[r][j]) for r in run for j in range(k))):
            out[k] = set(run)
    return out


# the header of the column with the numbers of observation points or stations, without hyphens and spaces:
# "Դի-տա-կետի հա- մարը", "Номер наб-людатель-ного пункта"; "դիտակետերի քանակը" is how many of them there are
_POINT_HEADER_RE = re.compile(r"դիտա(?:կետ|կայան)ի?համար[ը]?|"
                              r"номер(?:наблюд?ательно(?:го|й)(?:пункта|станции)|(?:пункта|станции)наблюдения)", re.I)
_POINT_RE = re.compile(r"[1-9]\d{0,3}")
_NOT_LETTERS_RE = re.compile(r"[\W\d_]+")


def names_points(header: str | None) -> bool:
    """Whether a text of the header stands over the numbers of observation points ("Դիտակետի համարը քարտեզի վրա")."""
    return _POINT_HEADER_RE.match(_NOT_LETTERS_RE.sub("", header or "")) is not None


def _point_columns(dense: list[list[Cell | None]], filled: list[list[str]]) -> dict[int, set[int]]:
    """{column: its rows} of the columns that hold the numbers of observation points by the header above them.

    They name the place, as the text beside them does ("40 | 10 km to the south of the town"). A column with
    anything else under such a header (fractions, words) is left as it is."""
    out: dict[int, set[int]] = {}
    for k in range(len(dense[0])):
        cells = [(r, c) for r, row in enumerate(dense) if (c := row[k]) is not None and c.text.strip()]
        rows = [r for r, c in cells if c.number is not None and any(
            _is_texty(x) and _LETTERS_RE.search(x.text) for x in dense[r])]  # not a line that numbers the columns
        if not rows:
            continue
        header = next((t for r in range(rows[0] - 1, -1, -1)
                       if (t := _NOT_LETTERS_RE.sub("", filled[r][k]))), "")
        if _POINT_HEADER_RE.fullmatch(header) and all(
                _POINT_RE.fullmatch(c.text) if c.number is not None
                else not (left := _NOT_LETTERS_RE.sub("", c.text)) or _POINT_HEADER_RE.fullmatch(left)
                for r, c in cells if r >= rows[0]):
            out[k] = set(rows)
    return out


def _fills_a_block(dense: list[list[Cell | None]], data_rows: list[int], col: int) -> bool:
    """Whether the column has a number in every row of a block of three or more data rows on end, and
    not only small whole numbers, which may be codes."""
    blocks: list[list[int]] = []
    for r in data_rows:
        if blocks and blocks[-1][-1] == r - 1:
            blocks[-1].append(r)
        else:
            blocks.append([r])
    for block in blocks:
        values = [c.number for r in block if (c := dense[r][col]) is not None and c.number is not None]
        if len(values) == len(block) >= 3 and any(v >= 1000 or not float(v).is_integer() for v in values):
            return True
    return False


@dataclass
class _Block:
    """Columns of labels and the columns of figures they belong to, with the labels read so far."""

    label_cols: list[int]
    value_cols: set[int]
    group: str | None = None
    last: str | None = None


def normalise(grid: Grid, max_title_rows: int = 6) -> Normalised:
    grid.clip_spans()
    n_rows, n_cols = grid.n_rows, grid.n_cols
    if n_rows == 0 or n_cols == 0:
        return Normalised(None, None, [], [], None, [], "none")
    if n_rows * n_cols > MAX_GRID_SIZE:
        return Normalised(None, None, [], [], None, [], "skipped")
    dense = grid.dense()
    filled = grid.filled()

    # years named above a row: by the title of the table and the text cells of the rows before it
    named_years: list[set[int]] = []
    named = set(map(int, _YEAR_RE.findall(grid.caption or "")))
    for row in dense:
        named_years.append(set(named))
        named.update(int(y) for c in row if _is_texty(c) for y in _YEAR_RE.findall(c.text))

    def is_heading(r: int, nums: list[Cell], texts: list[Cell]) -> bool:
        """Years or 1, 2, 3 column numbering. The only number of a row with a label is a value when
        it is far from every year named above and beside it ("Tour of Yerevan | 2100" under
        "January-March 2026", but not "2024◊ | 2025◊ | 2026")."""
        if _is_column_numbering(nums):
            return True
        # one of the years may be written as a figure ("2010 | 2 011 | 2012")
        written = sum(is_year_like(c.number, c.text) for c in nums)
        if not all(is_year_like(c.number) for c in nums) or 2 * written <= len(nums):
            return False
        years = named_years[r].union(int(y) for c in texts for y in _YEAR_RE.findall(c.text))
        far = years and all(abs(nums[0].number - y) > MAX_YEARS_APART for y in years)
        return not (len(nums) == 1 and texts and far)

    # 1. candidate data rows: rows with numbers that are not just years / column numbering
    def classify(r: int, value_cols: set[int] | None) -> str:
        row = dense[r]
        nums = [c for c in _row_numbers(row) if value_cols is None or c.col in value_cols]
        texts = [c for c in row if _is_texty(c)]
        if not nums and not texts and not _row_numbers(row):
            return "empty"
        if not nums:
            return "text"
        if is_heading(r, nums, texts):
            return "header_numeric"  # years or 1,2,3 column numbering
        return "data"

    row_kind = [classify(r, None) for r in range(n_rows)]
    points = _point_columns(dense, filled)
    at_points = set().union(*points.values())
    for r in at_points:
        row_kind[r] = "data"  # "1 | 0.5 km above the village | 2": point 1, class 2
    data_rows = [r for r, k in enumerate(row_kind) if k == "data"]
    if not data_rows:
        return Normalised(_guess_title(dense, n_rows), _guess_unit(filled, n_rows), [], [], None, [], "none")

    # 2. column roles. Stub = label columns on the left (incl. row numbers and code columns such as "01",
    # "B+C"), value columns = the numeric block, right stub = 2nd-language labels on the right.
    numbering = _numbering_columns(dense, filled, row_kind)
    nd = len(data_rows)
    texty_frac = [sum(_is_texty(dense[r][k]) for r in data_rows) / nd for k in range(n_cols)]
    num_frac = [sum(1 for r in data_rows if dense[r][k] is not None and dense[r][k].number is not None) / nd
                for k in range(n_cols)]
    text_cols = [k for k in range(n_cols) if texty_frac[k] >= 0.25]
    first_text = text_cols[0] if text_cols else None
    first_value = None
    for k in range(n_cols):
        if num_frac[k] >= 0.3 and (first_text is None or k > first_text) and k not in numbering:
            # a numeric column directly followed by the label column is a code column
            if k + 1 < n_cols and texty_frac[k + 1] >= 0.5 and num_frac[k + 1] < 0.3:
                continue
            first_value = k
            break
    numbered = set().union(*numbering.values())
    items: set[int] = set()  # the numbered rows of a table that has little but its numbers to go by
    n_points = len(points.get(first_value, ()))
    if first_value is None or first_value in points:
        left = -1 if first_value is None else first_value
        figures = sorted({c.col for r in data_rows for c in _row_numbers(dense[r])
                          if c.col > left and c.col not in numbering and c.col not in points})
        if not figures:  # a numbered list
            return Normalised(_guess_title(dense, data_rows[0], max_title_rows) or grid.caption,
                              _guess_unit(filled, data_rows[0]), [], [], None, [], "none",
                              sum(len(rows) for rows in numbering.values()) + n_points)
        if first_value is None:
            first_value, items = figures[0], numbered
        else:  # behind the place of the point, which is words but for a few rows
            first_value = next((k for k in figures if not any(
                _is_texty(x := dense[r][k]) and _LETTERS_RE.search(x.text) for r in data_rows)), figures[0])
    # several small tables on one page: the first column of figures of each may be a different one
    first_value = next((k for k in range((first_text or 0) + 1, first_value)
                        if texty_frac[k] == 0 and num_frac[k] < 0.3 and k not in numbering and k not in points
                        and _fills_a_block(dense, data_rows, k)), first_value)
    stub_cols = [k for k in range(first_value) if texty_frac[k] > 0 or num_frac[k] > 0]
    value_cols = {k for k in range(first_value, n_cols) if num_frac[k] > 0 and k not in numbering and k not in points}
    last_value = max(value_cols) if value_cols else first_value
    right_stub_cols = [k for k in range(last_value + 1, n_cols) if texty_frac[k] >= 0.25]

    # re-classify rows considering numbers in value columns only
    row_kind = [classify(r, value_cols) for r in range(n_rows)]
    for r in numbered:
        # "39. | Mona | 123 | 39. | Levon | 124" are no numbers of columns, "2. | incl. property | -" is no heading
        if row_kind[r] == "header_numeric" or r in items:
            row_kind[r] = "data"
    for r in at_points:
        row_kind[r] = "data"
    data_rows = [r for r, k in enumerate(row_kind) if k == "data"]
    if not data_rows:
        return Normalised(_guess_title(dense, n_rows), _guess_unit(filled, n_rows), [], stub_cols, None, [],
                          "none")
    first_data = data_rows[0]

    # tables side by side: row numbers right of the first figures begin the labels of the next one
    starts = sorted(k for k in numbering if k > first_value)
    headed_cols = value_cols.union(starts)

    # 3. header block: contiguous non-empty rows directly above the first data row
    header_rows: list[int] = []
    initial_group: str | None = None
    def covering(row: int) -> list[Cell]:
        return [c for c in grid.cells if c.row < row < c.row + c.row_span and c.text.strip()]

    r = first_data - 1
    while r >= 0 and len(header_rows) < 8:
        kind = row_kind[r]
        if kind == "empty":
            # a row covered by header cells merged down from the rows above ("Փաստացի" over
            # "2015թ. | 2014թ." with both spanning the row) belongs to the header; a row under a
            # single merged cell (a title) or a blank row ends it
            if header_rows and len(covering(r)) < 2:
                break
            r -= 1
            continue
        non_empty = [c for c in dense[r] if c is not None and c.text.strip()]
        in_values = [c for c in non_empty if any(k in headed_cols for k in range(c.col, c.col + c.col_span))]
        if not in_values:
            # label-only row: a group label right above the data, otherwise end of header -
            # unless its text lies inside header cells merged over the row (a PDF draws the word
            # "հունվար" of "Փաստացի հունվար մարտ" once more, as a cell of its own)
            if header_rows:
                cover = covering(r)
                if len(cover) >= 2 and all(any(m.col <= c.col < m.col + m.col_span for m in cover)
                                           for c in non_empty):
                    r -= 1
                    continue
                break
            if initial_group is None:
                initial_group = " ".join(c.text.strip() for c in non_empty)
            r -= 1
            continue
        if kind == "text" and len(non_empty) == 1 and _UNIT_RE.search(non_empty[0].text) \
                and len(non_empty[0].text) < 60:
            break
        if kind == "text" and len(non_empty) == 1 and _looks_like_title(non_empty[0].text):
            break
        header_rows.insert(0, r)
        r -= 1
    top = header_rows[0] if header_rows else first_data
    title = _guess_title(dense, top, max_title_rows) or grid.caption
    unit = _guess_unit(filled, top)

    blocks: list[_Block] = []
    for start, end in zip([0, *starts], [*starts, n_cols], strict=True):
        if values := {k for k in value_cols if start <= k < end}:
            blocks.append(_Block(list(range(start, min(values))) if start else stub_cols, values, initial_group))

    # 4. observations
    observations: list[dict] = []
    for r in range(first_data, n_rows):
        row = dense[r]
        first_stub_text = _join_unique(filled[r][k] for k in stub_cols)
        right_text = _join_unique(filled[r][k] for k in right_stub_cols)
        for b in blocks:
            # a row without a label in the table on the right is named by the label at the left edge
            stub_text = _join_unique(filled[r][k] for k in b.label_cols) or first_stub_text
            nums = [c for c in _row_numbers(row) if c.col in b.value_cols]
            if not nums:
                if stub_text:
                    if _INCLUDING_RE.match(stub_text):
                        b.group = b.last
                    else:
                        b.group = stub_text if row_kind[r] == "text" else b.group
                        b.last = stub_text
                continue
            inherited = False
            if stub_text:
                b.last = stub_text
            else:
                stub_text = b.last or ""
                inherited = True
            for c in nums:
                col_path = [" ".join(filled[h][c.col].split()) for h in header_rows if filled[h][c.col].strip()]
                col_path = [p for i, p in enumerate(col_path) if i == 0 or p != col_path[i - 1]]
                observations.append(
                    {
                        "row": r,
                        "col": c.col,
                        "row_label": stub_text,
                        "row_label_alt": right_text or None,
                        "row_group": b.group,
                        "row_label_inherited": inherited,
                        "col_label": " | ".join(col_path) if col_path else None,
                        "value": c.number,
                        "value_text": c.published,
                    }
                )
    quality = "good" if header_rows and stub_cols else "partial"
    n_row_numbers = sum(len(rows) for k, rows in numbering.items() if k in starts or items) + n_points
    return Normalised(title, unit, header_rows, stub_cols, first_data, observations, quality, n_row_numbers)


_TITLE_RE = re.compile(r"^\s*(\d+(\.\d+)*\.?\s|table\b|таблица\b|աղյուսակ\b)", re.I)


def _looks_like_title(text: str) -> bool:
    """A single cell above the header that is a table title rather than a header."""
    t = " ".join(text.split())
    return bool(_TITLE_RE.match(t)) or len(t) > 60


def _guess_title(dense: list[list[Cell | None]], before_row: int, max_rows: int = 6) -> str | None:
    parts = []
    for r in range(0, min(before_row, max_rows + 10)):
        texts = [c.text.strip() for c in dense[r] if c is not None and c.text.strip() and c.number is None]
        texts = [t for t in texts if not _NAV_RE.match(t)]
        if not texts or len(texts) > 2:
            continue
        text = " / ".join(texts)
        if len(text) > 3 and not (_UNIT_RE.search(text) and len(text) < 40):
            parts.append(text)
        if len(parts) >= max_rows:
            break
    return " ".join(parts)[:1000] if parts else None


def _guess_unit(filled: list[list[str]], before_row: int) -> str | None:
    for r in range(min(before_row, len(filled)) - 1, -1, -1):
        texts = dict.fromkeys(t.strip() for t in filled[r] if t.strip())  # left to right, not a set's order
        if len(texts) > 2:
            continue
        for t in texts:
            if len(t) <= 40 and _UNIT_RE.search(t):
                return t
    return None


def _join_unique(parts) -> str:
    out: list[str] = []
    for p in parts:
        p = " ".join(p.split())
        if p and p not in out:
            out.append(p)
    return " ".join(out)


def cell_record(c: Cell) -> dict:
    return {
        "row": c.row,
        "col": c.col,
        "text": c.published,
        "number": c.number,
        "row_span": c.row_span,
        "col_span": c.col_span,
    }


def apply_comma_thousands(grid: Grid) -> int:
    """Read "387,501" as 387501 in a table that uses English thousand separators (decided by all
    its cells, :func:`~armstat.extract.numbers.uses_comma_thousands`). The text stays as published.
    Returns the number of cells read anew."""
    if not uses_comma_thousands(c.text for c in grid.cells):
        return 0
    n = 0
    for c in grid.cells:
        if comma_kind(c.text) == "grouped":
            c.number = parse_number(c.text, comma_thousands=True)
            n += 1
    return n


_SPACED_DIGITS_RE = re.compile(r"[+-]?\s?\d(?:\s?\d)*(?:\s?[.,]\s?\d(?:\s?\d)*)?")
_SPACED_COMMA_RE = re.compile(r"[+-]?[1-9]\d*\s?,\s\d{1,2}")


def _is_spaced_out(text: str) -> bool:
    """A word set with spaces between its letters: "Ը ն դ ա մ ե ն ը"."""
    tokens = text.split()
    return sum(len(x) == 1 and x.isalpha() for x in tokens) >= 4 and all(len(x) <= 2 for x in tokens)


def close_spaced_numbers(grid: Grid) -> int:
    """Close up the numbers that a PDF sets with spaces between their characters, which are told from
    several numbers by the rest of the table: digit by digit ("7 2 7 9 , 5") beside words set the same
    way, and after a decimal comma ("121, 3") beside other decimal commas. Returns the number of cells."""
    odd = [c for c in grid.cells if holds_several_numbers(c.text) and c.number is not None]
    if not odd:
        return 0
    spaced = any(_is_spaced_out(c.text) for c in grid.cells)
    commas = sum(comma_kind(c.text) == "decimal" for c in grid.cells) >= 3
    n = 0
    for c in odd:
        text = "".join(c.text.split())
        if (spaced and all(len(x) == 1 for x in c.text.split()) and _SPACED_DIGITS_RE.fullmatch(c.text)
                and not re.match(r"[+-]?0\d", text)) or (commas and _SPACED_COMMA_RE.fullmatch(c.text)):
            c.text = text
            n += 1
    return n


def make_cell(row: int, col: int, raw: object, text: str | None = None, **kw) -> Cell:
    if text is None:
        if raw is None:
            text = ""
        elif isinstance(raw, float) and raw.is_integer():
            text = str(int(raw))
        else:
            text = str(raw)
    return Cell(row=row, col=col, text=text.strip(), number=parse_number(raw), **kw)
