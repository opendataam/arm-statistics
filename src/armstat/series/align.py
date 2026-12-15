"""Align the Russian version of a bulletin table with the Armenian one by their numbers.

Armstat publishes every section of a bulletin as an Armenian and a Russian file with the same
numbers. The tables do not line up by position: a Russian sheet may have one title row less, a
Word table may be split differently, the n-th table of one file may be the (n+1)-th of the other.
Taking the Russian label of "row 7" therefore gives the label of another row. Instead:

1. the Russian table is the one of the same issue and section that shares most values with the
   Armenian table (same ``table_no`` wins ties);
2. a row (column) is matched to the Russian row (column) that holds exactly the same values;
3. rows (columns) whose values are not unique are placed by the dominant offset between the
   matched positions (``ru_row = hy_row + offset``).

When no Russian table shares enough values, no Russian labels are taken: an empty name is better
than a wrong one.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field


def _keys(value: float, digits: int) -> float:
    return round(float(value), digits)


@dataclass
class TableCells:
    """Numeric cells of one table and its row/column labels (from staging observations)."""

    rows: dict[int, list[float]] = field(default_factory=dict)
    cols: dict[int, list[float]] = field(default_factory=dict)
    row_labels: dict[int, str] = field(default_factory=dict)
    col_labels: dict[int, str] = field(default_factory=dict)

    @classmethod
    def from_obs(cls, obs: list[dict]) -> TableCells:
        t = cls()
        for o in obs:
            if o.get("col_label") and o["col"] not in t.col_labels:
                t.col_labels[o["col"]] = o["col_label"]
            if o.get("row_label") and not o.get("row_label_inherited") and o["row"] not in t.row_labels:
                t.row_labels[o["row"]] = o["row_label"]
            v = o.get("value")
            if v is None:
                continue
            t.rows.setdefault(o["row"], []).append(float(v))
            t.cols.setdefault(o["col"], []).append(float(v))
        return t

    def values(self, digits: int) -> Counter:
        return Counter(_keys(v, digits) for vals in self.rows.values() for v in vals)

    def signatures(self, axis: str, digits: int) -> dict[int, tuple]:
        """Position -> sorted multiset of its values (robust to a different order of the other axis)."""
        src = self.rows if axis == "rows" else self.cols
        return {p: tuple(sorted(_keys(v, digits) for v in vals)) for p, vals in src.items()}


def align_positions(hy: dict[int, tuple], ru: dict[int, tuple], stats: Counter | None = None,
                    prefix: str = "") -> dict[int, int]:
    """Map Armenian positions to Russian positions with the same values (see the module docstring)."""
    stats = stats if stats is not None else Counter()
    hy_by: dict[tuple, list[int]] = defaultdict(list)
    ru_by: dict[tuple, list[int]] = defaultdict(list)
    for p, s in hy.items():
        if s:
            hy_by[s].append(p)
    for p, s in ru.items():
        if s:
            ru_by[s].append(p)
    mapping: dict[int, int] = {}
    for s, hps in hy_by.items():
        rps = ru_by.get(s, [])
        if rps and len(hps) == len(rps):  # unique, or the same repeated rows in both: pair in order
            mapping.update(zip(sorted(hps), sorted(rps), strict=True))
    stats[f"{prefix}exact"] += len(mapping)
    if mapping:
        offsets = Counter(r - h for h, r in mapping.items())
        off, n = offsets.most_common(1)[0]
        if n >= 2 and n >= 0.5 * len(mapping):
            used = set(mapping.values())
            for h in hy:
                r = h + off
                if h not in mapping and r in ru and r not in used:
                    mapping[h] = r
                    used.add(r)
                    stats[f"{prefix}offset"] += 1
    stats[f"{prefix}unmatched"] += sum(1 for h in hy if h not in mapping)
    return mapping


@dataclass
class Alignment:
    ru_table_id: int
    score: float
    rows: dict[int, str]  # Armenian row -> Russian row label
    cols: dict[int, str]  # Armenian column -> Russian column label


class Candidates:
    """The Russian tables of one issue and section with an inverted index of their values.

    An issue of the PDF era is one file with hundreds of tables in one "section"; comparing every
    Armenian table with every Russian one would be quadratic, the index only visits the tables
    that share a value.
    """

    def __init__(self, tables: list[tuple[int, int, TableCells]]):
        self.tables = {tid: (no, cells) for tid, no, cells in tables}
        self._index: dict[int, dict[float, list[tuple[int, int]]]] = {}

    def __bool__(self) -> bool:
        return bool(self.tables)

    def scores(self, hv: Counter, digits: int) -> dict[int, float]:
        """Table id -> share of the values ``hv`` found in that table (as multisets)."""
        if digits not in self._index:
            inv: dict[float, list[tuple[int, int]]] = defaultdict(list)
            for tid, (_no, cells) in self.tables.items():
                for v, n in cells.values(digits).items():
                    inv[v].append((tid, n))
            self._index[digits] = inv
        inv = self._index[digits]
        total = sum(hv.values())
        acc: dict[int, int] = defaultdict(int)
        for v, n in hv.items():
            for tid, m in inv.get(v, ()):
                acc[tid] += min(n, m)
        return {tid: s / total for tid, s in acc.items()} if total else {}


def align_table(hy: TableCells, candidates: Candidates | list[tuple[int, int, TableCells]], hy_table_no: int,
                min_overlap: float = 0.5, stats: Counter | None = None) -> Alignment | None:
    """Pick the Russian table among ``candidates`` ((table_id, table_no, cells) of the same issue
    and section) and align its rows and columns with the Armenian table ``hy``."""
    stats = stats if stats is not None else Counter()
    if not isinstance(candidates, Candidates):
        candidates = Candidates(candidates)
    if not hy.rows or not candidates:
        stats["ru_table_none"] += 1
        return None
    best = None
    for digits in (6, 1):  # exact values first; one decimal when the files round differently
        scored = [(s, candidates.tables[tid][0] == hy_table_no, tid)
                  for tid, s in candidates.scores(hy.values(digits), digits).items()]
        if scored:
            score, same_no, tid = max(scored)
            if score >= min_overlap:
                best = (digits, score, same_no, tid, candidates.tables[tid][1])
                break
    if best is None:
        stats["ru_table_none"] += 1
        return None
    digits, score, same_no, tid, ru = best
    stats["ru_table_same_no" if same_no else "ru_table_other_no"] += 1
    rmap = align_positions(hy.signatures("rows", digits), ru.signatures("rows", digits), stats, "ru_rows_")
    cmap = align_positions(hy.signatures("cols", digits), ru.signatures("cols", digits), stats, "ru_cols_")
    rows = {h: ru.row_labels[r] for h, r in rmap.items() if r in ru.row_labels}
    cols = {h: ru.col_labels[c] for h, c in cmap.items() if c in ru.col_labels}
    return Alignment(tid, score, rows, cols)
