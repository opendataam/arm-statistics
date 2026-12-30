"""Numbers that the cells of a ruled PDF table run together, set apart by the words of the page.

``find_tables`` gives a cell all characters between its lines. Where a table has no line between two
rows or columns a cell holds the numbers of both ("4588897\\n286813\\n4378143", "38076 31245 121.9"),
and a line that runs through a number leaves its halves in two cells ("101." and "6 98.2" of 101.6 and
98.2). The words of the page are whole and have a place, so that such a row is read again:

* a number belongs to the column its middle is in (:func:`_mend_cut_numbers`), a cell merged over
  several columns gives each its number (:func:`_split_merged`);
* two numbers stand under two numbers of the header ("1991  1992"): the column is two columns
  (:func:`_split_columns`);
* the lines of the cells stand on the lines of the row labels: the row is several rows
  (:func:`_split_rows`).

Only rows with several numbers in one cell are read again, and only where every number finds a place
of its own. Elsewhere the cell stays as it is, and the series builders leave it out
(:func:`armstat.extract.numbers.holds_several_numbers`).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
from itertools import pairwise

from .grid import Cell, Grid, make_cell
from .numbers import MISSING_SYMBOLS, holds_several_numbers, parse_number, with_superscripts

BBox = tuple[float, float, float, float]

_DIGIT_RE = re.compile(r"\d")
_SPACED_RE = re.compile(r"\d\s+\d")
_NOTE_RE = re.compile(r"\d{1,2}(?:,\d{1,2})*")
_YEAR_RE = re.compile(r"(?:19|20)\d\d")
SAME_LINE = 2.5  # pt between the baselines of the words of one line
# the gap between the thousands of one number is up to 0.4 of the height of its line, that between
# the numbers of two columns 1.6 and more
WIDE_GAP = 1.0
# digits of one number stand evenly; two numbers set close to each other leave a gap of a tenth
EVEN_GAP = 0.03


def _is_value(text: str) -> bool:
    """One number, or the sign of a missing one."""
    return text.strip() in MISSING_SYMBOLS or (parse_number(text) is not None and not holds_several_numbers(text))


@dataclass
class Word:
    """A word of a page or several words that are one number ("45 247 832")."""

    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def is_value(self) -> bool:
        return _is_value(self.text)


def _in_lines(words: list[Word]) -> list[list[Word]]:
    """Words line by line, from left to right."""
    out: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.y1):
        if out and abs(out[-1][0].y1 - w.y1) <= SAME_LINE:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(line, key=lambda w: w.x0) for line in out]


@dataclass
class PageWords:
    words: list[Word]
    notes: list[Word] = field(default_factory=list)  # superscript numbers of footnotes
    read_chars: Callable[[], list[Word]] = list  # the characters of the page, one by one

    @classmethod
    def of(cls, page) -> PageWords:
        """The words of a page in the coordinates of the displayed page, as the tables are."""
        import pymupdf

        def word(bbox, text: str) -> Word:
            if page.rotation:
                bbox = tuple(pymupdf.Rect(bbox) * page.rotation_matrix)
            return Word(*bbox, text)

        words = [word(w[:4], w[4]) for w in page.get_text("words")]
        notes = [word(s["bbox"], s["text"].strip()) for b in page.get_text("dict")["blocks"] for ln in b.get("lines", [])
                 for s in ln["spans"] if s["flags"] & 1 and _NOTE_RE.fullmatch(s["text"].strip())]

        def chars() -> list[Word]:
            return [word(c["bbox"], c["c"]) for b in page.get_text("rawdict")["blocks"] for ln in b.get("lines", [])
                    for s in ln["spans"] for c in s["chars"] if c["c"].strip()]

        return cls(_once(words), notes, chars)

    @cached_property
    def chars(self) -> list[Word]:
        return self.read_chars()

    def inside(self, box: BBox) -> list[Word]:
        return [w for w in self.words if box[0] <= w.xc <= box[2] and box[1] <= w.yc <= box[3]]

    def with_note(self, w: Word) -> Word:
        """The word with the number of a footnote at its end as such: "98.33" -> "98.3³"."""
        for n in self.notes:
            if w.x0 < n.xc <= w.x1 + 1 and w.y0 - 2 <= n.yc <= w.y1 and w.text.endswith(n.text):
                return Word(w.x0, w.y0, w.x1, w.y1, with_superscripts([(w.text[:-len(n.text)], False), (n.text, True)]))
        return w

    def lines(self, box: BBox) -> list[list[Word]]:
        """The words in a cell line by line, those of one number joined, also with the number of a
        footnote after it, which stands higher ("51 465.0 ²")."""
        words = [self._whole(w, box) for w in self.inside(box)]
        notes = [w for w in words if any(_same(w, n) for n in self.notes)]
        lines = [self._joined(line) for line in _in_lines([w for w in words if w not in notes])]
        alone = []
        for n in notes:
            before = [(i, k) for i, line in enumerate(lines) for k, w in enumerate(line) if w.is_value
                      and w.y0 - 2 <= n.yc <= w.y1 and -1 <= n.x0 - w.x1 < WIDE_GAP * (w.y1 - w.y0)]
            if before:
                i, k = max(before, key=lambda at: lines[at[0]][at[1]].x1)
                w = lines[i][k]
                lines[i][k] = Word(w.x0, w.y0, n.x1, w.y1, with_superscripts([(w.text + " ", False), (n.text, True)]))
            else:
                alone.append(n)
        return _in_lines([w for line in lines for w in line] + alone)

    def _whole(self, w: Word, box: BBox) -> Word:
        """A number that reaches over a side of its cell, with a tab where two numbers meet there: the
        page has "123.9132.3" for a word when the numbers of two columns are set close to each other."""
        for x in (box[0], box[2]):
            if w.x0 < x - 1 and w.x1 > x + 1 and _DIGIT_RE.search(w.text):
                chars = _once(sorted((c for c in self.chars if w.x0 - 0.5 <= c.xc <= w.x1 + 0.5 and w.y0 - 1 <= c.yc <= w.y1 + 1),
                                     key=lambda c: c.xc))
                gaps = [(b.x0 - a.x1) / (w.y1 - w.y0) for a, b in pairwise(chars)]
                i = next((i for i, c in enumerate(chars) if c.xc > x), 0)
                if i and "".join(c.text for c in chars) == w.text and gaps[i - 1] > EVEN_GAP + max([0, *gaps[:i - 1], *gaps[i:]]):
                    return Word(w.x0, w.y0, w.x1, w.y1, f"{w.text[:i]}\t{w.text[i:]}")
        return w

    def _joined(self, line: list[Word]) -> list[Word]:
        out: list[Word] = []
        for w in line:
            last = out[-1] if out else None
            if last is not None and w.x0 - last.x1 < WIDE_GAP * (last.y1 - last.y0):
                one = Word(last.x0, min(last.y0, w.y0), w.x1, max(last.y1, w.y1), f"{last.text} {w.text}")
                if one.is_value:
                    out[-1] = self.with_note(one)
                    continue
            out.append(self.with_note(w))
        return out


def _same(a: Word, b: Word) -> bool:
    return a.text == b.text and abs(a.xc - b.xc) < 2 and abs(a.yc - b.yc) < 2


def _once(words: list[Word]) -> list[Word]:
    """Words without those drawn twice, one over the other, to look bold."""
    seen: dict[str, list[Word]] = {}
    out = []
    for w in words:
        same = seen.setdefault(w.text, [])
        if not any(_same(w, x) for x in same):
            same.append(w)
            out.append(w)
    return out


@dataclass
class RuledTable:
    """A grid with the places of its cells, columns and rows on the page."""

    grid: Grid
    boxes: dict[tuple[int, int], BBox]  # (row, col) of a cell -> its lines
    cols: list[tuple[float, float] | None]
    rows: list[BBox]
    words: PageWords
    decode: Callable[[str, BBox], str]  # the text of legacy fonts

    def cell(self, row: int, col: int) -> Cell | None:
        return next((c for c in self.grid.cells if c.row == row and c.col == col), None)

    def lines(self, c: Cell) -> list[list[Word]]:
        return self.words.lines(self.boxes[c.row, c.col])

    def zone(self, col: int) -> tuple[float, float] | None:
        """The x-range of a column, up to the next one: most cells of a column may be merged with it."""
        if self.cols[col] is None:
            return None
        x0, x1 = self.cols[col]
        return x0, min([x1, *(r[0] for r in self.cols[col + 1:] if r is not None and r[0] > x0 + 1)])

    def columns_of(self, c: Cell) -> list[tuple[int, tuple[float, float]]]:
        return [(k, r) for k in range(c.col, min(c.col + c.col_span, len(self.cols))) if (r := self.zone(k))]


def _several(text: str) -> bool:
    """A cell of several numbers, also one that no reading takes for a number ("104.8 2.3 109.")."""
    if holds_several_numbers(text) and parse_number(text) is not None:
        return True
    tokens = text.split()
    return len(tokens) > 1 and all(t in MISSING_SYMBOLS or parse_number(t) is not None for t in tokens) \
        and sum(parse_number(t) is not None for t in tokens) > 1 and parse_number(text) is None


def _apart(text: str) -> bool:
    """A number with spaces inside, maybe the numbers of two columns ("638 297")."""
    return bool(_SPACED_RE.search(text)) and parse_number(text) is not None and not holds_several_numbers(text)


def separate_numbers(t: RuledTable) -> dict[str, int]:
    """Give the numbers run together in the cells of a table cells of their own, in place. Returns what
    was done, by kind."""
    done = {"apart": 0, "cut": 0, "merged": 0, "columns": 0, "rows": 0}
    _mark_notes(t)
    done["apart"] = _mark_numbers_apart(t)
    rows = sorted({c.row for c in t.grid.cells if _several(c.text)})
    if not rows:
        return done
    cut = {r: whole for r in rows if (whole := _cut_numbers(t, r))}
    if cut and all(_is_named(t, r, k) for r, whole in cut.items() for k, ws in whole.items() if ws):
        # the same lines run through the header and the other rows
        cut |= {r: whole for r in range(t.grid.n_rows) if r not in rows and (whole := _cut_numbers(t, r))}
        for r, whole in cut.items():
            _mend_cut_numbers(t, r, whole)
        for r in range(t.grid.n_rows):
            _mend_cut_words(t, r)
        done["cut"] = sum(len(whole) for whole in cut.values())
    done["merged"] = sum(_split_merged(t, r) for r in rows)
    if done["merged"]:
        for r in range(t.grid.n_rows):
            _part_label(t, r)
    done["columns"] = _split_columns(t)
    done["rows"] = _split_rows(t)
    t.grid.cells.sort(key=lambda c: (c.row, c.col))
    return done


def _mark_numbers_apart(t: RuledTable) -> int:
    """Numbers that read as the thousands of one, but are two on the page, get a tab between them: those
    of two columns far apart ("638   297"), the end of a number cut by a line before a whole one
    ("3 117.0" of 111.3 and 117.0)."""
    n = 0
    for c in t.grid.cells:
        if (c.row, c.col) in t.boxes and _apart(c.text):
            words = [w for line in t.lines(c) for w in line]
            if words and [_digits(w.text) for w in words] != [_digits(c.text)]:
                c.text = "\t".join(c.text.split())
                n += 1
    return n


def _digits(text: str) -> str:
    return "".join(_DIGIT_RE.findall(text))


def _mark_notes(t: RuledTable) -> None:
    """The numbers of footnotes at the end of the figures as such: "98.33" -> "98.3³"."""
    for c in t.grid.cells:
        if parse_number(c.text) is None or (box := t.boxes.get((c.row, c.col))) is None:
            continue
        for n in t.words.notes:
            if box[0] <= n.xc <= box[2] and box[1] <= n.yc <= box[3] and c.text.endswith(n.text):
                text = with_superscripts([(c.text[:-len(n.text)], False), (n.text, True)])
                c.text, c.number = text, parse_number(text)
                break


def _set(t: RuledTable, row: int, col: int, words: list[Word], box: BBox, **spans) -> None:
    text = " ".join(w.text for w in words)
    t.grid.cells = [c for c in t.grid.cells if (c.row, c.col) != (row, col)]
    if text:
        t.grid.cells.append(make_cell(row, col, text, text, **spans))
    t.boxes[row, col] = box


# ------------------------------------------------------------------ numbers cut by a line

def _cut_numbers(t: RuledTable, row: int) -> dict[int, list[Word]]:
    """{column: its number} for the cells of a row that a line runs through a number of. A number goes
    whole to the cell its middle is in, if each of the cells touched gets one number and nothing else."""
    boxes = {k: b for (r, k), b in t.boxes.items() if r == row}
    touched: set[int] = set()
    whole: dict[int, list[Word]] = {}
    for k, b in boxes.items():
        whole[k] = [w for line in t.words.lines(b) for w in line]
    for ws in whole.values():
        for w in ws:
            if _DIGIT_RE.search(w.text):
                over = {k for k, b in boxes.items() if min(w.x1, b[2]) - max(w.x0, b[0]) > 1 and b[1] <= w.yc <= b[3]}
                if len(over) > 1:
                    touched |= over
    if not all(len(whole[k]) <= 1 and all(w.is_value for w in whole[k]) for k in touched):
        return {}
    return {k: whole[k] for k in sorted(touched)}


def _mend_cut_numbers(t: RuledTable, row: int, whole: dict[int, list[Word]]) -> None:
    for k, words in whole.items():
        old = t.cell(row, k)
        _set(t, row, k, words, t.boxes[row, k], row_span=old.row_span if old else 1, col_span=old.col_span if old else 1)


def _is_named(t: RuledTable, row: int, col: int) -> bool:
    """Whether a number has a label in its row and a header over it, words or the numbers of the columns
    in a row with a label ("Ա 1 2 3"): the captions of the bars of a chart, which ``find_tables`` takes
    for a table, have none."""
    named = {c.row for c in t.grid.cells if _is_name(c.text)}
    label = any(c.col < col and c.row <= row < c.row + c.row_span and _is_name(c.text) for c in t.grid.cells)
    return label and any(c.row < row and c.row in named and c.col <= col < c.col + c.col_span for c in t.grid.cells)


def _is_name(text: str) -> bool:
    return any(ch.isalpha() for ch in text) or bool(_YEAR_RE.fullmatch(text.strip()))


def _mend_cut_words(t: RuledTable, row: int) -> None:
    """The words of a header that the same lines run through ("Ապր | իլ Մայիս"), each to the cell its
    middle is in."""
    boxes = {k: b for (r, k), b in t.boxes.items() if r == row}
    cut = [w for b in boxes.values() for w in t.words.inside(b) if any(
        w.x0 < x - 1 and w.x1 > x + 1 for b2 in boxes.values() for x in (b2[0], b2[2]) if b2[1] <= w.yc <= b2[3])]
    if not cut or any(_DIGIT_RE.search(w.text) for w in cut):
        return
    for k, b in boxes.items():
        if not any(min(w.x1, b[2]) - max(w.x0, b[0]) > 1 and b[1] <= w.yc <= b[3] for w in cut):
            continue
        old = t.cell(row, k)
        text = "\n".join(" ".join(w.text for w in line) for line in t.words.lines(b))
        t.grid.cells = [c for c in t.grid.cells if c is not old]
        if text:
            # the span of a legacy font lies under the words, also where they leave the cell
            box = (min(w.x0 for w in t.words.inside(b)) - 1, b[1], max(w.x1 for w in t.words.inside(b)) + 1, b[3])
            text = t.decode(text, box)
            t.grid.cells.append(make_cell(row, k, text, text, row_span=old.row_span if old else 1,
                                          col_span=old.col_span if old else 1))


# ------------------------------------------------------------------ a cell over several columns

def _split_merged(t: RuledTable, row: int) -> int:
    """A cell merged over columns that other rows tell apart, with a number under each of them."""
    n = 0
    for c in [c for c in t.grid.cells if c.row == row and c.col_span > 1
              and (_several(c.text) or _numbers_columns(c.text.split(), c.col_span))]:
        lines, columns = t.lines(c), t.columns_of(c)
        if len(lines) != 1 or len(columns) < 2:
            continue
        place = [_column(w, columns) for w in lines[0]]
        if None in place or len(set(place)) != len(place):
            continue
        numbering = _numbers_columns(c.text.split(), len(columns))
        if not numbering and not all(w.is_value and _is_named(t, row, k) for w, k in zip(lines[0], place, strict=True)):
            continue
        box = t.boxes[row, c.col]
        t.grid.cells.remove(c)
        for w, k in zip(lines[0], place, strict=True):
            x0, x1 = t.zone(k)
            _set(t, row, k, [w], (x0, box[1], x1, box[3]), row_span=c.row_span)
        if numbering:  # the letter was decoded with the cell, alone it may not be
            t.cell(row, place[0]).text = c.text.split()[0]
        n += 1
    return n


def _numbers_columns(words: list[str], n_columns: int) -> bool:
    """The first cells of a row of column numbers ("Ա 1 2 3"): the letter of the column of labels and
    numbers from one on, a word to a column. Left in one cell beside "4" and "5", it would pass for the
    label of the row."""
    if not words:
        return False
    head, *rest = words
    return len(words) == n_columns and len(rest) > 1 and len(head) == 1 and head.isalpha() \
        and rest == [str(i) for i in range(1, len(rest) + 1)]


def _column(w: Word, columns: list[tuple[int, tuple[float, float]]]) -> int | None:
    """The column that a word stands in, not reaching into its neighbours."""
    return next((k for k, (x0, x1) in columns if x0 - 1 <= w.x0 and w.x1 <= x1 + 1), None)


def _part_label(t: RuledTable, row: int) -> None:
    """The label of a row merged over the columns beside it ("Main pharmaceutical 1 6 / products 1a /
    ..."): its box takes in the codes of the rows below, which have cells of their own. The label keeps
    its words, and what stands on the line of the row goes to its columns."""
    c = min((c for c in t.grid.cells if c.row == row), key=lambda c: c.col, default=None)
    if c is None or c.col_span < 2 or c.row_span < 2 or len(columns := t.columns_of(c)) < 2:
        return
    box = t.boxes[row, c.col]
    below = [b for (r, k), b in t.boxes.items() if row < r < row + c.row_span and k > c.col and _contains(box, b)]
    if not below:
        return
    bottom, first = min(b[1] for b in below), columns[0][1]
    name: list[Word] = []
    beside: dict[int, Word] = {}
    for w in t.words.inside(box):
        if any(b[0] <= w.xc <= b[2] and b[1] <= w.yc <= b[3] for b in below):
            continue
        k = _column(w, columns)
        if k == c.col:
            name.append(w)
        elif k is None or w.yc > bottom or k in beside:
            return
        else:
            beside[k] = w
    if not name or not beside:
        return
    lines = _in_lines(name)
    box = (first[0], box[1], first[1], box[3])
    t.grid.cells.remove(c)
    text = t.decode("\n".join(" ".join(w.text for w in line) for line in lines), box)
    t.grid.cells.append(make_cell(row, c.col, text, text, row_span=c.row_span))
    t.boxes[row, c.col] = box
    for k, w in beside.items():
        x0, x1 = t.zone(k)
        t.boxes[row, k] = (x0, box[1], x1, bottom)
        text = t.decode(w.text, t.boxes[row, k])
        t.grid.cells.append(make_cell(row, k, text, text))


def _contains(outer: BBox, inner: BBox) -> bool:
    return outer[0] - 1 <= inner[0] and outer[1] - 1 <= inner[1] and inner[2] <= outer[2] + 1 and inner[3] <= outer[3] + 1


# ------------------------------------------------------------------ two columns without a line between

def _phrases(line: list[Word]) -> list[Word]:
    """The words of a line of a header that stand apart as those of two columns do."""
    out: list[Word] = []
    for w in line:
        last = out[-1] if out else None
        if last is not None and w.x0 - last.x1 < WIDE_GAP * (last.y1 - last.y0):
            out[-1] = Word(last.x0, min(last.y0, w.y0), w.x1, max(last.y1, w.y1), f"{last.text} {w.text}")
        else:
            out.append(w)
    return out


def _names_columns(phrases: list[Word]) -> bool:
    """Years, column numbers or words: a header, not the figures of a first row."""
    if any(any(ch.isalpha() for ch in p.text) for p in phrases):
        return all(any(ch.isalpha() for ch in p.text) for p in phrases)
    values = [parse_number(p.text) for p in phrases]
    if None in values:
        return False
    steps = {b - a for a, b in pairwise(values)}
    return steps == {1} and all(v.is_integer() for v in values) and (values[0] < 30 or 1900 <= values[0] <= 2100)


def _split_columns(t: RuledTable) -> int:
    """Columns whose header names two or more of them ("1991  1992") over two numbers in a cell."""
    n = 0
    for k in sorted({c.col for c in t.grid.cells if c.col_span == 1 and _several(c.text)}, reverse=True):
        cells = sorted((c for c in t.grid.cells if c.col == k and c.col_span == 1), key=lambda c: c.row)
        first = next(c.row for c in cells if _several(c.text) and not _is_header(t, c))\
            if any(_several(c.text) and not _is_header(t, c) for c in cells) else None
        head = next((c for c in cells if first is not None and c.row < first and _is_header(t, c)), None)
        if head is None or t.zone(k) is None:
            continue
        names = _phrases(t.lines(head)[0])
        x0, x1 = t.zone(k)
        edges = [x0, *((a.x1 + b.x0) / 2 for a, b in pairwise(names)), x1]
        zones = list(enumerate(pairwise(edges)))
        parts = {id(c): _in_zones(t, c, zones) for c in cells if c is not head}
        if not any(p for c in cells if _several(c.text) and c is not head and (p := parts[id(c)])):
            continue
        more = len(zones) - 1
        boxes = {(r, q + more if q > k else q): b for (r, q), b in t.boxes.items()}
        out: list[Cell] = []
        for c in t.grid.cells:
            if c.col > k:
                c.col += more
            elif c.col + c.col_span > k and not (c.col == k and c.col_span == 1):
                c.col_span += more
            elif c.col == k:
                box = t.boxes[c.row, k]
                texts = _parts_of_header(t, c, names) if c is head else parts[id(c)]
                if texts:
                    for q, text in texts.items():
                        out.append(make_cell(c.row, k + q, text, text, row_span=c.row_span))
                        boxes[c.row, k + q] = (edges[q], box[1], edges[q + 1], box[3])
                    continue
                c.col_span += more
            out.append(c)
        t.grid.cells, t.boxes = out, boxes
        t.cols[k:k + 1] = [z for _, z in zones]
        n += 1
    return n


def _parts_of_header(t: RuledTable, c: Cell, names: list[Word]) -> dict[int, str]:
    """{part of the column: its name}. The text of the cell is decoded as a whole, which one letter of
    it may not be ("ÿ ô" is "я ф", months by their first letters)."""
    words, sizes = c.text.split(), [len(w.text.split()) for w in names]
    if len(words) != sum(sizes):
        return {q: t.decode(w.text, (w.x0 - 1, w.y0, w.x1 + 1, w.y1)) for q, w in enumerate(names)}
    return {q: " ".join(words[sum(sizes[:q]):sum(sizes[:q + 1])]) for q in range(len(names))}


def _is_header(t: RuledTable, c: Cell) -> bool:
    lines = t.lines(c)
    return len(lines) == 1 and len(names := _phrases(lines[0])) > 1 and _names_columns(names)


def _in_zones(t: RuledTable, c: Cell, zones: list[tuple[int, tuple[float, float]]]) -> dict[int, str] | None:
    """{part of the column: text} of a cell: a number of each line in every part, or all lines in one."""
    lines = t.lines(c)
    place = [[_column(w, zones) for w in line] for line in lines]
    if not lines or any(None in p for p in place):
        return None
    if all(p == [k for k, _ in zones] for p in place) and all(w.is_value for line in lines for w in line):
        return {k: "\n".join(line[i].text for line in lines) for i, (k, _) in enumerate(zones)}
    if len({k for p in place for k in p}) == 1 and not _several(c.text):
        return {place[0][0]: c.text}
    return None


# ------------------------------------------------------------------ several rows without a line between

def _split_rows(t: RuledTable) -> int:
    n = 0
    for row in sorted({c.row for c in t.grid.cells if _several(c.text)}, reverse=True):
        n += _split_row(t, row)
    return n


def _split_row(t: RuledTable, row: int) -> int:
    """A row whose figures stand in lines, one under another, on the lines of the row labels
    ("Georgia / Kazakhstan / Kyrgyzstan", "2a / 3 / 3a"), becomes a row for each line."""
    values: list[tuple[Cell, list[Word]]] = []
    others: list[Cell] = []
    for c in [c for c in t.grid.cells if c.row == row]:
        lines = t.lines(c)
        if lines and all(len(line) == 1 and line[0].is_value for line in lines) \
                and all(_is_value(x) for x in c.text.split("\n")):  # a code "1ա" is "1³" in a legacy font
            values.append((c, [line[0] for line in lines]))
        else:
            others.append(c)
    # a column of codes of numbers only ("1 / 2") goes with the labels: it is left of the figures
    codes = [v for v in values if v[0].col < min((c.col for c in others), default=0)]
    values = [v for v in values if v not in codes]
    if len(values) < 1 or len(others) + len(codes) < 1:
        return 0
    ys = [w.y1 for w in values[0][1]]
    span = values[0][0].row_span
    if len(ys) < 2 or any(c.row_span != span or not _on(ys, [w.y1 for w in ws]) for c, ws in values):
        return 0
    end = row + span
    first = min(c.col for c, _ in values)
    labels: dict[int, list[str]] = {}
    for k in sorted({c.col for c in t.grid.cells if row <= c.row < end and c not in [v for v, _ in values]}):
        cells = sorted((c for c in t.grid.cells if c.col == k and row <= c.row < end), key=lambda c: c.row)
        if any(c.row + c.row_span > end or c.col_span > 1 for c in cells):
            continue
        texts = [x for c in cells for x in c.text.split("\n")]
        places = [min(w.y1 for w in line) for c in cells for line in t.lines(c)]
        if len(texts) == len(places) and _on(ys, places) and _names_rows(texts):
            labels[k] = texts
    if not any(k < first for k in labels):
        return 0
    if any(c.col not in labels for c in t.grid.cells if row < c.row < end):
        return 0
    more = len(ys) - span
    edges = [t.rows[row][1], *((a + b) / 2 - (b - a) / 4 for a, b in pairwise(ys)), t.rows[end - 1][3]]
    moved = {(r + more if r >= end else r, k): b for (r, k), b in t.boxes.items() if not (row <= r < end and k in labels)}
    out: list[Cell] = []
    for c in t.grid.cells:
        if c.row >= end:
            c.row += more
        elif c.row >= row and (c.col in labels or any(c is v for v, _ in values)):
            continue
        elif c.row + c.row_span > row and c.row + c.row_span >= end:
            c.row_span += more
        out.append(c)
    x = {k: b for (r, k), b in t.boxes.items() if row <= r < end}
    for k, texts in [*labels.items(), *((c.col, [w.text for w in ws]) for c, ws in values)]:
        for i, text in enumerate(texts):
            out.append(make_cell(row + i, k, text, text))
            moved[row + i, k] = (x[k][0], edges[i], x[k][2], edges[i + 1])
    t.grid.cells, t.boxes = sorted(out, key=lambda c: (c.row, c.col)), moved
    left, right = t.rows[row][0], t.rows[row][2]
    t.rows[row:end] = [(left, a, right, b) for a, b in pairwise(edges)]
    return 1


def _on(ys: list[float], places: list[float]) -> bool:
    return len(ys) == len(places) and all(abs(a - b) <= SAME_LINE for a, b in zip(ys, places, strict=True))


def _names_rows(lines: list[str]) -> bool:
    """Whether each line is a label of its own: none goes on from the line before, none is figures."""
    if any(_several(x) or (_is_value(x) and not x.strip().isdigit()) for x in lines):
        return False
    return all(x and (x[0].isdigit() or x[0].isupper() or x[0] in "«\"") for x in (y.strip() for y in lines)) \
        and not any(x.rstrip().endswith(("-", ",", "–", "\u058a")) for x in lines)
