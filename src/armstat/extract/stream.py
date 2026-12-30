"""Tables drawn without ruling lines ("stream" tables) on PDF pages.

Older Armstat PDFs (population bulletins 2005–2009, CPI index tables 2000–2009, industry
bulletins of 2007) set their tables as aligned text without any ruling lines, so
``page.find_tables()`` finds nothing. ``page.find_tables(strategy="text")`` finds them, but it
cuts its columns through words (labels lose their first letters) and makes 50x5 "tables" of
every paragraph. This module reads such tables from the words of the page instead:

1. words are grouped into text lines, and the words of a line into phrases (words closer than
   about half a line height: a label, a number written with a space as thousands separator);
   a label set lower or higher than the numbers of its row joins them;
2. a *data line* holds at least two numeric phrases (numbers or "-" with at least one number);
3. a table is a run of at least three data lines close to each other; lines without numbers
   between them (group labels "including:", wrapped labels) belong to it;
4. columns are the x-ranges covered by the phrases of the data lines (a column boundary is a
   vertical strip that no data phrase crosses); the phrases of the other lines take the
   columns they overlap (a header over two columns spans both);
5. the lines right above the first data line (column headers, unit) are taken as header rows
   while they stay close; a title line over the label column ends them. The text above the
   table becomes its caption, like for the ruled tables;
6. in tables where many data rows have no label (industry bulletins: indicator codes 1, 1ա,
   2 ... under one activity), a label wrapped over the lines of several rows is one cell
   spanning them, as in the ruled tables of the same bulletins.

A run is kept as a table only if it looks like data: at least two value columns (numeric in
half of the data lines; a numeric column right before a label column is a code column, as
the section numbers of a table of contents), enough numbers, and mostly numbers in the data
lines. Paragraphs have no such columns, and a line of running text with numbers in it ends a
table. The words of charts (axis ticks, values over bars, pie labels) are left out before all
this: a chart is found by its graphics (bars, slanted or curved lines, an image).
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from functools import cached_property

from .numbers import MISSING_SYMBOLS, REVISION_MARKS, parse_number

MIN_DATA_LINES = 3
MIN_NUMBERS = 8
MIN_VALUE_COLS = 2
MAX_TEXT_LINES_BETWEEN = 3  # lines without numbers inside a table
MAX_HEADER_LINES = 8
_THOUSANDS_HEAD = re.compile(r"^[-–−]?\d{1,3}$")
_THOUSANDS_TAIL = re.compile(rf"^\d{{3}}(?:[.,]\d+)?[*)¹²³{REVISION_MARKS}]*$")
_CODE_NUM_RE = re.compile(r"^\d{1,4}(?:\.\d{1,2})*\.?$")  # row numbers, codes "01.1"
_MISSING = MISSING_SYMBOLS - {"*"}
CHART_MARGIN = 14.0  # axis ticks and category labels beside and below the graphics of a chart
CHART_MARGIN_TOP = 10.0  # values over the bars
MIN_CHART_MARKS = 3
CHART_GAP = 40.0  # marks of one chart (the bars of a group, the groups) are closer than this


@dataclass
class Phrase:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    words: list[Phrase] = field(default_factory=list)  # the words of a joined phrase

    @cached_property
    def number(self) -> float | None:
        return parse_number(self.text)

    @cached_property
    def is_missing(self) -> bool:
        return self.text.strip() in _MISSING

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Line:
    y0: float
    y1: float
    phrases: list[Phrase] = field(default_factory=list)

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def top(self) -> float:
        return min(p.y0 for p in self.phrases)

    @property
    def bottom(self) -> float:
        return max(p.y1 for p in self.phrases)

    @property
    def n_numbers(self) -> int:
        return sum(p.number is not None for p in self.phrases)

    @property
    def is_data(self) -> bool:
        n = self.n_numbers
        return (n >= 2 or (n == 1 and any(p.is_missing for p in self.phrases))) and not self.is_prose

    @property
    def is_valueish(self) -> bool:
        """A data line or a row of "no data" symbols ("Agriculture … … …")."""
        return self.is_data or (sum(p.is_missing for p in self.phrases) >= 2 and not self.is_prose)

    @cached_property
    def is_prose(self) -> bool:
        """A line of running text with numbers in it ("Ukraine, 3.1% for Spain, and 11.5% of the"):
        text of three words or more between two numbers and a word space away from one of them,
        or words separated by spaces only (no column gap) with two numbers or more. A row number
        or code before a label ("119 Bread ...", "01 Food ...") is no number here."""
        ph = self.phrases
        idx = [i for i, p in enumerate(ph) if p.number is not None]
        if idx and idx[0] == 0 and _CODE_NUM_RE.match(ph[0].text.strip()):
            idx = idx[1:]
        if not idx:
            return False
        space = 0.6 * self.height
        for i, p in enumerate(ph):
            if idx[0] < i < idx[-1] and p.number is None and not p.is_missing and len(p.text.split()) >= 3 \
                    and ((ph[i - 1].number is not None and p.x0 - ph[i - 1].x1 <= space)
                         or (ph[i + 1].number is not None and ph[i + 1].x0 - p.x1 <= space)):
                return True
        n_words = sum(len(p.text.split()) for p in ph if p.number is None)
        if len(idx) >= 2 and n_words >= 6:
            gaps = [b.x0 - a.x1 for a, b in zip(ph, ph[1:], strict=False)]
            return max(gaps) <= 0.6 * self.height
        return False


Box = tuple[float, float, float, float]


@dataclass
class StreamCell:
    col: int
    text: str  # raw text of the words (legacy fonts are decoded by the caller)
    bbox: Box
    col_span: int = 1
    row_span: int = 1
    decoded: bool = False  # text taken from a ruled header, legacy fonts already decoded


@dataclass
class StreamTable:
    """Rows of cells with the bbox of the table (header included) and the text above it; the
    first ``n_header`` rows are the header, ``cols`` the x-ranges of the columns."""

    bbox: Box
    rows: list[list[StreamCell]]
    n_cols: int
    caption: str | None = None
    caption_bbox: Box | None = None
    n_header: int = 0
    cols: list[tuple[float, float]] = field(default_factory=list)


def page_words(page, vertical: bool = False) -> list[tuple[float, float, float, float, str]]:
    """Words of the page in the coordinates of the displayed page (like find_tables), without
    vertical text unless asked."""
    words = page.get_text("words", sort=False)
    out = []
    matrix = page.rotation_matrix if page.rotation else None
    for w in words:
        x0, y0, x1, y1, text = w[0], w[1], w[2], w[3], w[4]
        if matrix is not None:
            import pymupdf

            r = pymupdf.Rect(x0, y0, x1, y1) * matrix
            x0, y0, x1, y1 = r.x0, r.y0, r.x1, r.y1
        if text.strip():
            out.append((x0, y0, x1, y1, text))
    if vertical or not out:
        return out
    # vertical headers: taller than wide and taller than a line ("III" is narrow but one line high)
    h_med = statistics.median(w[3] - w[1] for w in out)
    return [w for w in out if not (len(w[4]) >= 3 and w[3] - w[1] > 1.5 * (w[2] - w[0])
                                   and w[3] - w[1] > 1.6 * h_med)]


def chart_areas(page) -> list[Box]:
    """Areas of the charts of a page, whose labels (axis ticks, values over the bars, pie
    labels) would pass for rows of numbers. A chart is a group of at least three graphic marks
    close to each other: filled shapes with no text in them (bars, legend keys), lines that are
    neither horizontal nor vertical (line series, pie leader lines), curves, or an image of a
    chart. The area takes in the grid lines of the chart and a margin for its labels."""
    import pymupdf

    page_area = abs(page.rect)
    matrix = page.rotation_matrix if page.rotation else None

    def shown(r) -> pymupdf.Rect:
        r = pymupdf.Rect(r)
        return r * matrix if matrix is not None else r

    # all words, vertical ones too (a shaded header cell with vertical text is no bar)
    centres = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in page_words(page, vertical=True)]

    def n_inside(r) -> int:
        return sum(r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1 for x, y in centres)

    areas: list[Box] = []
    for info in page.get_image_info():
        r = shown(info["bbox"])
        # an image of a chart (its labels are in the image or set over it): not a logo or a
        # scanned page, not the background strip of a row or text set over an image
        if 0.02 * page_area <= abs(r) <= 0.4 * page_area and max(r.width, r.height) <= 5 * min(r.width, r.height) \
                and n_inside(r) < 8:
            areas.append((r.x0, r.y0, r.x1, r.y1))
    marks: list[pymupdf.Rect] = []
    rules: list[pymupdf.Rect] = []
    for d in page.get_drawings():
        fill = d.get("fill")
        items = d["items"]
        # the bars of a series are often one path of rectangles: each is a mark of its own
        parts = [it[1] for it in items] if len(items) > 1 and all(it[0] == "re" for it in items) else [d["rect"]]
        for part in parts:
            r = shown(part)
            lo, hi = min(r.width, r.height), max(r.width, r.height)
            thin = lo <= 2.5 or (lo <= 4 and hi >= 8 * lo)  # lines and thick rules
            bent = any(it[0] in ("c", "qu") or (it[0] == "l" and abs(it[1].x - it[2].x) > 1 and abs(it[1].y - it[2].y) > 1)
                       for it in items)
            if bent:
                marks.append(r)
            elif fill is not None and min(fill) < 0.8 and not thin and abs(r) >= 6 and not n_inside(r):
                marks.append(r)  # not the light shading of empty table cells
            elif thin or ("s" in d["type"] and all(it[0] == "l" for it in items)):
                rules.append(r)  # straight lines: axes, grid lines (or ruling lines of a table)
    groups = [(pymupdf.Rect(r), 1) for r in marks]
    merged = True
    while merged:
        merged = False
        out: list[tuple[pymupdf.Rect, int]] = []
        for r, n in groups:
            for k, (g, m) in enumerate(out):
                if pymupdf.Rect(g.x0 - CHART_GAP, g.y0 - CHART_GAP, g.x1 + CHART_GAP, g.y1 + CHART_GAP).intersects(r):
                    out[k] = (g | r, m + n)
                    merged = True
                    break
            else:
                out.append((r, n))
        groups = out
    for g, n in groups:
        if n < MIN_CHART_MARKS:
            continue
        area = pymupdf.Rect(g)
        for r in rules:  # axes and grid lines
            if r.intersects(pymupdf.Rect(g.x0 - 3, g.y0 - 3, g.x1 + 3, g.y1 + 3)) \
                    and r.width <= 1.3 * g.width + 20 and r.height <= 1.3 * g.height + 20:
                area |= r
        areas.append((area.x0 - CHART_MARGIN, area.y0 - CHART_MARGIN_TOP, area.x1 + CHART_MARGIN, area.y1 + CHART_MARGIN))
    return areas


def _outside(words, areas: list[Box]):
    return [w for w in words
            if not any(a[0] <= (w[0] + w[2]) / 2 <= a[2] and a[1] <= (w[1] + w[3]) / 2 <= a[3] for a in areas)]


def _lines(words) -> list[Line]:
    """Group words into text lines: a word joins the line it overlaps vertically by 40% of the
    smaller height (labels are often set a few points higher than the numbers of their row)."""
    lines: list[Line] = []
    for w in sorted(words, key=lambda w: (w[1] + w[3]) / 2):
        x0, y0, x1, y1, text = w
        h = y1 - y0
        ln = lines[-1] if lines else None
        if ln is not None and min(ln.y1, y1) - max(ln.y0, y0) >= 0.4 * min(h, ln.height):
            ln.phrases.append(Phrase(x0, y0, x1, y1, text))
        else:
            lines.append(Line(y0, y1, [Phrase(x0, y0, x1, y1, text)]))
    for ln in lines:
        ln.phrases = _phrases(sorted(ln.phrases, key=lambda p: p.x0))
    return _join_split_rows(lines)


def _numbers_only(ln: Line) -> bool:
    return all(p.number is not None or p.is_missing for p in ln.phrases)


def _join_split_rows(lines: list[Line]) -> list[Line]:
    """Join a label line to the numbers of its row when they are set too far apart vertically to
    overlap (labels up to most of a line height lower or higher than the numbers): a line of
    text only, left of a neighbour line of numbers only, nearer to it than to anything else."""
    pairs = []
    for i, ln in enumerate(lines):
        if any(p.number is not None for p in ln.phrases):
            continue
        for j in (i - 1, i + 1):
            if not 0 <= j < len(lines) or not _numbers_only(lines[j]):
                continue
            nums = lines[j]
            if max(p.x1 for p in ln.phrases) >= min(p.x0 for p in nums.phrases):
                continue
            d = abs((ln.y0 + ln.y1) / 2 - (nums.y0 + nums.y1) / 2)
            if d <= 0.9 * max(ln.height, nums.height):
                pairs.append((d, i, j))
    taken: set[int] = set()
    join: dict[int, int] = {}  # label line -> numbers line
    for _d, i, j in sorted(pairs):
        if i in taken or j in taken:
            continue
        taken.update((i, j))
        join[i] = j
    if not join:
        return lines
    out: list[Line] = []
    for i, ln in enumerate(lines):
        if i in join:
            continue
        labels = [lines[k] for k, j in join.items() if j == i]
        if labels:
            lab = labels[0]
            ln = Line(min(ln.y0, lab.y0), max(ln.y1, lab.y1), lab.phrases + ln.phrases)
        out.append(ln)
    return out


def _phrases(words: list[Phrase]) -> list[Phrase]:
    """Join the words of a line that are separated by a normal space. Two numbers are joined
    only as a thousands group ("3 238.0")."""
    if not words:
        return []
    h = statistics.median(w.y1 - w.y0 for w in words)
    out = [words[0]]
    for w in words[1:]:
        p = out[-1]
        gap = w.x0 - p.x1
        p_num, w_num = p.number is not None, w.number is not None
        if p_num and w_num:
            join = gap <= 0.5 * h and bool(_THOUSANDS_HEAD.match(p.text)) and bool(_THOUSANDS_TAIL.match(w.text))
        elif w_num and not p_num:
            # "*)" footnote markers are not numbers; a number after a label is its own cell
            join = gap <= 0.25 * h and not p.is_missing
        else:
            join = gap <= 0.45 * h and not (p.is_missing or w.is_missing)
        if join:
            out[-1] = Phrase(min(p.x0, w.x0), min(p.y0, w.y0), max(p.x1, w.x1), max(p.y1, w.y1),
                             f"{p.text} {w.text}", (p.words or [p]) + [w])
        else:
            out.append(w)
    return out


def _years_only(ln: Line) -> bool:
    """A line of two or more years and nothing else (a header row of years)."""
    vals = [p.number for p in ln.phrases]
    return len(vals) >= 2 and all(v is not None and v.is_integer() and 1900 <= v <= 2100 for v in vals)


def _columns(data_lines: list[Line]) -> list[tuple[float, float]]:
    """x-ranges of the columns: maximal runs covered by phrases of the data lines. A few
    phrases (5%) may cross a boundary (an overlong label)."""
    phrases = [p for ln in data_lines for p in ln.phrases]
    x_min = min(p.x0 for p in phrases)
    x_max = max(p.x1 for p in phrases)
    step = 0.5
    n = int((x_max - x_min) / step) + 2
    cover = [0] * n
    for p in phrases:
        for i in range(int((p.x0 - x_min) / step), int((p.x1 - x_min) / step) + 1):
            cover[i] += 1
    allowed = len(data_lines) // 20
    cols: list[tuple[float, float]] = []
    start = None
    gap = 0
    for i, c in enumerate(cover + [0, 0, 0]):
        if c > allowed:
            if start is None:
                start = i
            gap = 0
        elif start is not None:
            gap += 1
            if gap >= 2:  # a boundary is at least 1pt wide
                cols.append((x_min + start * step, x_min + (i - gap + 1) * step))
                start = None
                gap = 0
    return cols


def _col_of(p: Phrase, cols: list[tuple[float, float]]) -> int:
    for k, (a, b) in enumerate(cols):
        if a - 0.5 <= p.xc <= b + 0.5:
            return k
    return min(range(len(cols)), key=lambda k: min(abs(p.xc - cols[k][0]), abs(p.xc - cols[k][1])))


def _span_of(p: Phrase, cols: list[tuple[float, float]]) -> tuple[int, int]:
    """First column and number of columns a header phrase overlaps (at least by a third of the
    narrower one)."""
    hit = [k for k, (a, b) in enumerate(cols)
           if min(b, p.x1) - max(a, p.x0) >= min(1 / 3 * (b - a), 1 / 3 * (p.x1 - p.x0), 3.0)]
    if not hit:
        return _col_of(p, cols), 1
    return hit[0], hit[-1] - hit[0] + 1


def _row_cells(ln: Line, cols: list[tuple[float, float]], spanning: bool) -> list[StreamCell]:
    """Cells of a line. Data lines take one column per phrase; other lines may span (headers
    over several columns)."""
    placed: dict[int, list] = {}
    for p in ln.phrases:
        k, span = _span_of(p, cols) if spanning else (_col_of(p, cols), 1)
        if span > 1 and k > 0 and _one_word_per_column(p, cols, k, span):
            # column headers set close together ("Գյումրի Վանաձոր Վաղարշապատ"); a phrase that
            # starts over the label column is a title line, whatever its words fall over
            for w in p.words:
                placed.setdefault(_col_of(w, cols), []).append((1, w))
            continue
        placed.setdefault(k, []).append((span, p))
    # a spanning phrase must not cover the column of another phrase
    if spanning:
        starts = sorted(placed)
        for i, k in enumerate(starts):
            nxt = starts[i + 1] if i + 1 < len(starts) else len(cols)
            placed[k] = [(min(span, nxt - k), p) for span, p in placed[k]]
    out = []
    for k in sorted(placed):
        items = sorted(placed[k], key=lambda sp: sp[1].x0)
        out.append(StreamCell(k, " ".join(p.text for _, p in items), _bbox([p for _, p in items]),
                              col_span=max(s for s, _ in items)))
    return out


def _bbox(phrases) -> Box:
    return (min(p.x0 for p in phrases), min(p.y0 for p in phrases),
            max(p.x1 for p in phrases), max(p.y1 for p in phrases))


def _one_word_per_column(p: Phrase, cols: list[tuple[float, float]], k: int, span: int) -> bool:
    """A phrase over several columns made of one text word inside each of them."""
    if len(p.words) != span or any(w.number is not None for w in p.words):
        return False
    return [_col_of(w, cols) for w in p.words] == list(range(k, k + span))


def _is_sentence(ln: Line, cols: list[tuple[float, float]]) -> bool:
    """Words of running text over the label column and the values: no numbers and no gap wider
    than about a line height (a double space parts a phrase, column headers are farther apart)."""
    ps = ln.phrases
    if len(ps) < 2 or len(cols) < 2 or any(p.number is not None or p.is_missing for p in ps):
        return False
    if _col_of(ps[0], cols) != 0 or ps[-1].x1 <= cols[1][0]:
        return False
    return all(b.x0 - a.x1 <= 0.9 * ln.height for a, b in zip(ps, ps[1:], strict=False))


def _is_title_line(ln: Line, cols: list[tuple[float, float]], over_labels: bool = False) -> bool:
    """A line of one phrase over several columns (over the label column too, if asked), or over
    the label column and beyond it."""
    cells = _row_cells(ln, cols, spanning=True)
    if len(cells) != 1:
        return _is_sentence(ln, cols)
    c = cells[0]
    if c.col == 0 and c.bbox[2] > cols[0][1] + 5:
        return True
    return c.col_span >= 2 and (c.col == 0 or not over_labels)


def _value_cols(data_lines: list[Line], cols: list[tuple[float, float]]) -> int:
    n = len(data_lines)
    num = [0] * len(cols)
    text = [0] * len(cols)
    for ln in data_lines:
        seen_num, seen_text = set(), set()
        for p in ln.phrases:
            k = _col_of(p, cols)
            if p.number is not None or p.is_missing:
                seen_num.add(k)
            else:
                seen_text.add(k)
        for k in seen_num:
            num[k] += 1
        for k in seen_text:
            text[k] += 1
    value = 0
    for k in range(len(cols)):
        if num[k] < 0.5 * n:
            continue
        if k + 1 < len(cols) and text[k + 1] >= 0.5 * n and num[k + 1] < 0.3 * n:
            continue  # a code column before the labels (section numbers of a table of contents)
        value += 1
    return value


def _merge_numeric_headers(rows: list[list[StreamCell]]) -> list[list[StreamCell]]:
    """A header line with a number that is not a year ("հունվար / 1") would pass for a data row:
    its cells join the header line above, column by column."""
    out: list[list[StreamCell]] = []
    for row in rows:
        nums = [parse_number(c.text) for c in row]
        if out and any(v is not None and not (v.is_integer() and 1900 <= v <= 2100) for v in nums):
            prev = out[-1]
            for c in row:
                host = next((h for h in prev if h.col <= c.col < h.col + h.col_span), None)
                if host is None:
                    prev.append(c)
                else:
                    host.text = f"{host.text} {c.text}"
                    host.bbox = (min(host.bbox[0], c.bbox[0]), min(host.bbox[1], c.bbox[1]),
                                 max(host.bbox[2], c.bbox[2]), max(host.bbox[3], c.bbox[3]))
            prev.sort(key=lambda c: c.col)
            continue
        out.append(row)
    return out


def _widen_group_headers(rows: list[list[StreamCell]], cols: list[tuple[float, float]]) -> None:
    """A header centred over a group of sub-headed columns spans the group: a year over its
    quarters ("2003" over "I II III IV") covers only the column under its middle, but labels all
    four. Each value column under such a header row goes to the nearest header cell; a cell takes
    its columns when it sits in their middle and every one of them has a header below."""
    def xc(c: StreamCell) -> float:
        return (c.bbox[0] + c.bbox[2]) / 2

    def mid(k: int) -> float:
        return (cols[k][0] + cols[k][1]) / 2

    for h in range(len(rows) - 1):
        below = {k for r in rows[h + 1:] for c in r for k in range(c.col, c.col + c.col_span)}
        row = sorted(rows[h], key=lambda c: c.col)
        for i, c in enumerate(row):
            if c.col == 0:
                continue  # the label column
            prev = row[i - 1] if i else None
            nxt = row[i + 1] if i + 1 < len(row) else None
            lo = prev.col + prev.col_span if prev else 1
            hi = nxt.col - 1 if nxt else len(cols) - 1
            group = [k for k in range(lo, hi + 1)
                     if (prev is None or abs(mid(k) - xc(c)) < abs(mid(k) - xc(prev)))
                     and (nxt is None or abs(mid(k) - xc(c)) <= abs(mid(k) - xc(nxt)))]
            if len(group) <= c.col_span or group != list(range(group[0], group[-1] + 1)) \
                    or not set(group) <= below or not group[0] <= c.col <= group[-1]:
                continue
            g0, g1 = cols[group[0]][0], cols[group[-1]][1]
            if abs(xc(c) - (g0 + g1) / 2) <= 0.15 * (g1 - g0):
                c.col, c.col_span = group[0], len(group)


def _is_numbering(row: list[StreamCell]) -> bool:
    """A row of column numbers ("Ա 1 2 3 4") or of years."""
    vals = [v for v in (parse_number(c.text) for c in row) if v is not None]
    if len(vals) < 2:
        return False
    if all(v.is_integer() and 1900 <= v <= 2100 for v in vals):
        return True
    return all(v.is_integer() for v in vals) and all(b - a == 1 for a, b in zip(vals, vals[1:], strict=False))


_CODE_RE = re.compile(r"^(?:[A-Z]{1,2}|\d{2}(?:\.\d{1,2})*)$")  # NACE section / division
_INCLUDING_RE = re.compile(r"^(այդ թվում|որից|в том числе|из них|including|of which|incl\.)", re.I)


def _stub_blocks(rows: list[list[StreamCell]], is_data: list[bool]) -> None:
    """Labels set over several rows of codes (industry bulletins: an activity name wrapped over
    the lines of its indicator codes 1, 1ա, 2 ...) become one label cell spanning its rows, as in
    the ruled tables. Only in tables where many data rows have no label of their own; there the
    label lines of consecutive data rows are one label, which spans down to the next label, and a
    NACE code set below the rows ("D", "27") belongs to it."""
    stub = [next((c for c in row if c.col == 0), None) for row in rows]
    data = [i for i, d in enumerate(is_data) if d]
    labelled = [i for i in data if stub[i] is not None and parse_number(stub[i].text) is None]
    if len(data) < 4 or len(data) - len(labelled) < 0.25 * len(data) or len(labelled) < 0.2 * len(data):
        return
    blocks: list[dict] = []
    cur: dict | None = None
    for i, c in enumerate(stub):
        if c is None:
            if cur is not None:
                cur["end"] = i
                cur["open"] = False  # rows without a label: the label is complete
            continue
        text = " ".join(c.text.split())
        if cur is not None and not cur["open"] and _CODE_RE.match(text):
            cur["cells"].append((i, c))
            cur["end"] = i
            continue
        if cur is not None and cur["open"] and is_data[i] and is_data[cur["cells"][-1][0]] \
                and not _INCLUDING_RE.match(text):
            cur["cells"].append((i, c))
            cur["end"] = i
            continue
        cur = {"cells": [(i, c)], "end": i, "open": True}
        blocks.append(cur)
    for b in blocks:
        first_row, first = b["cells"][0]
        for i, c in b["cells"][1:]:
            first.text = f"{first.text} {c.text}"
            first.bbox = (min(first.bbox[0], c.bbox[0]), min(first.bbox[1], c.bbox[1]),
                          max(first.bbox[2], c.bbox[2]), max(first.bbox[3], c.bbox[3]))
            rows[i].remove(c)
        first.row_span = b["end"] - first_row + 1


def _caption(lines: list[Line], top: float, h: float) -> tuple[str | None, Box | None]:
    """Text of the lines in the 60pt above a table (the title), like for the ruled tables."""
    above = [ln for ln in lines if top - 60 <= ln.top and ln.bottom <= top + 0.5 * h]
    phrases = [p for ln in above for p in ln.phrases]
    if not phrases:
        return None, None
    return " ".join(p.text for ln in above for p in ln.phrases), _bbox(phrases)


def _runs(lines: list[Line], h_med: float) -> list[list[int]]:
    """Runs of data lines with at most MAX_TEXT_LINES_BETWEEN other lines between them, no blank
    gap of more than 2.5 line heights and no line of running text."""
    runs: list[list[int]] = []
    cur: list[int] = []
    for i, ln in enumerate(lines):
        if cur and (lines[i].top - lines[i - 1].bottom > 2.5 * max(h_med, lines[i - 1].height)
                    or i - cur[-1] - 1 > MAX_TEXT_LINES_BETWEEN or ln.is_prose):
            runs.append(cur)
            cur = []
        if ln.is_valueish:
            cur.append(i)
    if cur:
        runs.append(cur)
    return [r for r in runs if sum(lines[i].is_data for i in r) >= MIN_DATA_LINES]


def find_stream_tables(page, words=None) -> list[StreamTable]:
    """Tables without ruling lines on a page (see the module docstring). The words of charts
    are left out when the words are taken from the page."""
    from_page = words is None
    words = page_words(page) if from_page else words
    if not words:
        return []
    lines = _lines(words)
    if not lines:
        return []
    h_med = statistics.median(ln.height for ln in lines)
    runs = _runs(lines, h_med)
    if runs and from_page:
        areas = chart_areas(page)
        if areas:
            words = _outside(words, areas)
            lines = _lines(words)
            if not lines:
                return []
            h_med = statistics.median(ln.height for ln in lines)
            runs = _runs(lines, h_med)
    tables: list[StreamTable] = []
    used: set[int] = set()  # lines taken by a table (header lines included)

    for run in runs:
        data_lines = [lines[i] for i in run if lines[i].is_data]
        if len(data_lines) < MIN_DATA_LINES:
            continue
        n_numbers = sum(ln.n_numbers for ln in data_lines)
        n_phrases = sum(len(ln.phrases) for ln in data_lines)
        if n_numbers < MIN_NUMBERS or n_numbers < 0.4 * n_phrases:
            continue
        # a row of years is a header: a year centred over its quarters would bridge their columns
        cols = _columns([lines[i] for i in run if not _years_only(lines[i])] or [lines[i] for i in run])
        if len(cols) < 2 or _value_cols(data_lines, cols) < MIN_VALUE_COLS:
            continue
        body = list(range(run[0], run[-1] + 1))
        x0, x1 = cols[0][0], cols[-1][1]
        width = x1 - x0
        # header lines right above the first data line, while they stay close and inside the
        # width of the table (a centred title may be a little wider)
        header: list[int] = []
        i = run[0] - 1
        while i >= 0 and len(header) < MAX_HEADER_LINES and i not in used:
            ln = lines[i]
            above = lines[header[0]] if header else lines[run[0]]
            gap = above.top - ln.bottom
            lx0 = min(p.x0 for p in ln.phrases)
            lx1 = max(p.x1 for p in ln.phrases)
            if gap > 1.6 * max(h_med, ln.height) or lx0 < x0 - 0.25 * width or lx1 > x1 + 0.25 * width:
                break
            if _is_title_line(ln, cols, over_labels=True):
                break  # a title over the labels and the values: the caption
            header.insert(0, i)
            i -= 1
        # the upper lines of a title over two lines are left to the caption
        while header and _is_title_line(lines[header[0]], cols):
            header.pop(0)
        # a NACE code set below the last rows belongs to their label
        j = run[-1] + 1
        while j < len(lines) and j not in used and len(lines[j].phrases) == 1 \
                and _CODE_RE.match(lines[j].phrases[0].text.strip()) and _col_of(lines[j].phrases[0], cols) == 0 \
                and lines[j].top - lines[j - 1].bottom <= 1.6 * max(h_med, lines[j].height):
            body.append(j)
            j += 1
        head_rows = _merge_numeric_headers([_row_cells(lines[j], cols, spanning=True) for j in header])
        body_rows = [_row_cells(lines[j], cols, spanning=not lines[j].is_valueish) for j in body]
        # a row of years opens the body (it has numbers): the rows above the first data row are
        # header rows too
        lead = 0
        for j, r in zip(body, body_rows, strict=True):
            if lines[j].is_valueish and not _is_numbering(r):
                break
            lead += 1
        _widen_group_headers(head_rows + body_rows[:lead], cols)
        _stub_blocks(body_rows, [lines[j].is_valueish and not _is_numbering(r)
                                 for j, r in zip(body, body_rows, strict=True)])
        all_lines = [lines[j] for j in header + body]
        bbox = (min(x0, min(p.x0 for ln in all_lines for p in ln.phrases)),
                min(ln.top for ln in all_lines),
                max(x1, max(p.x1 for ln in all_lines for p in ln.phrases)),
                max(ln.bottom for ln in all_lines))
        used.update(header + body)
        caption, caption_bbox = _caption([ln for k, ln in enumerate(lines) if k not in used], bbox[1], h_med)
        tables.append(StreamTable(bbox=bbox, rows=head_rows + body_rows, n_cols=len(cols),
                                  caption=caption, caption_bbox=caption_bbox, n_header=len(head_rows), cols=cols))
    return tables
