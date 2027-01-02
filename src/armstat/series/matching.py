"""Matching "the same table" across issues of a periodic bulletin.

Every table gets a signature of three token sets:

* **title** - words of the title (periods and numbers removed);
* **rows** - row labels as loose keys (spacing, hyphenation, article and codes ignored);
* **header** - column headings without periods and "in % to" phrases.

Similarity is a weighted Jaccard index per component, with IDF weights computed within the
section: words that occur in most tables of a section (the section heading "ԱՐՏԱՔԻՆ ՀԱՏՎԱԾ",
"Ընդամենը", "մլն դրամ") carry little weight. The components are combined with weights
title 0.35, rows 0.45, header 0.20 (renormalised over the components both tables have).

Clustering runs in two passes:

1. **sequential** - issues from newest to oldest; a table joins the most similar cluster of its
   section that has no table of the same issue yet, comparing with the cluster's most recent
   member (titles drift slowly from issue to issue);
2. **stitching** - clusters of a section that never occur in the same issue are merged when the
   signatures at their edges (oldest and newest members) are similar. This links the same table
   across format changes (PDF -> Word -> Excel) where the first pass breaks.

Tables with a different ``subject`` (see :mod:`armstat.series.subjects`) are never put together.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

from .phrases import find_periods, strip_periods

WEIGHTS = {"title": 0.35, "rows": 0.45, "header": 0.20, "sheet": 0.15}


@dataclass(frozen=True)
class Signature:
    title: frozenset[str]
    rows: frozenset[str]
    header: frozenset[str]
    sheet: frozenset[str] = frozenset()  # meaningful sheet name ("5.8.1.3", "Փողի բազա"), not "Sheet3"
    subject: str | None = None  # what the table measures, where tables are easily taken for one another

    def tokens(self) -> set[str]:
        return {f"t:{x}" for x in self.title} | {f"r:{x}" for x in self.rows} | {f"h:{x}" for x in self.header}


@dataclass
class Group:
    uid: int
    section: str
    members: list[tuple[int, int, date, Signature]] = field(default_factory=list)  # table_id, pub, date, sig
    pubs: set[int] = field(default_factory=set)
    code: str = ""
    subject: str | None = None
    points: bool = False  # the rows are observation points, and begin with their numbers

    def add(self, table_id: int, pub: int, d: date, sig: Signature) -> None:
        self.members.append((table_id, pub, d, sig))
        self.pubs.add(pub)
        self.subject = self.subject or (sig.subject if sig else None)

    @property
    def latest(self) -> Signature:
        return self.members[-1][3]  # in pass 1 members are added from newest to oldest

    def edges(self) -> list[Signature]:
        ordered = sorted(self.members, key=lambda m: m[2])
        return [ordered[0][3], ordered[-1][3]] if len(ordered) > 1 else [ordered[0][3]]

    @property
    def first(self) -> date:
        return min(m[2] for m in self.members)

    @property
    def last(self) -> date:
        return max(m[2] for m in self.members)


class Idf:
    """Per-section inverse document frequencies of signature tokens."""

    def __init__(self, sigs: list[Signature]):
        self.n = max(len(sigs), 1)
        self.df: dict[str, Counter] = {k: Counter() for k in WEIGHTS}
        for s in sigs:
            for k in WEIGHTS:
                self.df[k].update(getattr(s, k))

    def weight(self, component: str, token: str) -> float:
        return math.log(1 + self.n / (1 + self.df[component][token]))

    def common(self, share: float = 0.3) -> set[str]:
        """Tokens present in more than `share` of the tables (not useful to find candidates)."""
        out = set()
        for k, prefix in (("title", "t:"), ("rows", "r:"), ("header", "h:"), ("sheet", "s:")):
            out |= {prefix + t for t, c in self.df[k].items() if c > share * self.n}
        return out


def weighted_jaccard(a: frozenset[str], b: frozenset[str], w) -> float:
    if not a or not b:
        return 0.0
    inter = sum(w(x) for x in a & b)
    union = sum(w(x) for x in a | b)
    return inter / union if union else 0.0


def components(a: Signature, b: Signature, idf: Idf) -> dict[str, float]:
    """Weighted Jaccard per component present in both signatures."""
    out = {}
    for comp in WEIGHTS:
        x, y = getattr(a, comp), getattr(b, comp)
        if x and y:
            out[comp] = weighted_jaccard(x, y, lambda t, c=comp: idf.weight(c, t))
    return out


def differ(a: str | None, b: str | None) -> bool:
    """Two known subjects that are not the same."""
    return a is not None and b is not None and a != b


def similarity(a: Signature, b: Signature, idf: Idf, min_title_without_rows: float = 0.6) -> float:
    comps = components(a, b, idf)
    # without row labels (tables with months in rows) the title must decide: "trade turnover"
    # and "trade turnover of cars" have the same months and headers
    if "rows" not in comps and "title" in comps and comps["title"] < min_title_without_rows:
        return 0.0
    total = sum(WEIGHTS[c] for c in comps)
    return sum(WEIGHTS[c] * v for c, v in comps.items()) / total if total else 0.0


def stitch_similarity(a: Signature, b: Signature, idf: Idf, min_rows: float = 0.25) -> float:
    """Similarity for linking groups across time: tables that both have row labels must share
    a fair part of them (titles alone are not enough to link two different tables)."""
    comps = components(a, b, idf)
    if "rows" in comps and comps["rows"] < min_rows:
        return 0.0
    if "rows" not in comps and "title" in comps and comps["title"] < 0.6:
        return 0.0
    total = sum(WEIGHTS[c] for c in comps)
    return sum(WEIGHTS[c] * v for c, v in comps.items()) / total if total else 0.0


# ------------------------------------------------------------------------------ signatures

_DIGITS_RE = re.compile(r"\d+(\.\d+)*\.?")


def title_tokens(text: str | None) -> frozenset[str]:
    t = _DIGITS_RE.sub(" ", strip_periods(text or ""))
    return frozenset(w for w in re.findall(r"[\wԱ-և]{3,}", t.lower()) if not w.isdigit())


def _is_period_label(text: str) -> bool:
    """Row labels that are only periods (months, quarters, years) say nothing about the table."""
    return bool(find_periods(text)) and len(re.sub(r"[\W\d_]+", "", strip_periods(text))) <= 3


_GENERIC_SHEET_RE = re.compile(r"^\s*(sheet|лист|թերթ|table|աղյուսակ)?\s*\d*\s*$", re.I)


def make_signature(title: str | None, row_labels: str | None, header_text: str | None, loose_key,
                   sheet_name: str | None = None) -> Signature:
    rows = frozenset(k for x in (row_labels or "").split(" | ")[:60]
                     if not _is_period_label(x) and len(k := loose_key(x, drop_code=True)) >= 2)
    header = set()
    for part in (header_text or "").split(" | ")[:40]:
        k = loose_key(strip_periods(part), stopwords=True)
        if len(k) >= 3 and not k.isdigit():
            header.add(k)
    sheet = frozenset()
    if sheet_name and not _GENERIC_SHEET_RE.match(sheet_name):
        sheet = frozenset({" ".join(sheet_name.lower().split()).strip(" .")})
    return Signature(title_tokens(title), rows, frozenset(header), sheet)


# ------------------------------------------------------------------------------ clustering

def cluster(tables: list[dict], threshold: float = 0.40, stitch_threshold: float = 0.35,
            stats: Counter | None = None, recency: int = 24) -> dict[int, Group]:
    """tables: dicts with table_id, pub_id, published_date, section, table_no and 'sig'."""
    stats = stats if stats is not None else Counter()
    by_section_tables: dict[str, list[dict]] = defaultdict(list)
    for t in tables:
        by_section_tables[t["section"]].append(t)
    assigned: dict[int, Group] = {}
    uid = 0
    for section, ts in by_section_tables.items():
        idf = Idf([t["sig"] for t in ts])
        groups: list[Group] = []
        by_pub: dict[int, list[dict]] = defaultdict(list)
        for t in ts:
            by_pub[t["pub_id"]].append(t)
        pubs = sorted(by_pub, key=lambda p: by_pub[p][0]["published_date"] or date.min, reverse=True)
        # pass 1: sequential, newest issues first
        last_seen: dict[int, int] = {}
        for step, pub in enumerate(pubs):
            candidates = sorted(by_pub[pub], key=lambda x: x["table_no"])
            # only groups seen recently: older ones are linked by the stitching pass
            recent = [g for g in groups if step - last_seen[g.uid] <= recency]
            # best assignment per table, greedy by similarity (one table per group per issue)
            scored = []
            for t in candidates:
                for g in recent:
                    if differ(t["sig"].subject, g.subject):
                        continue
                    s = similarity(t["sig"], g.latest, idf)
                    if s >= threshold:
                        scored.append((s, t["table_id"], g.uid))
            scored.sort(reverse=True)
            taken_t: set[int] = set()
            taken_g: set[int] = set()
            gmap = {g.uid: g for g in groups}
            tmap = {t["table_id"]: t for t in candidates}
            for _s, tid, guid in scored:
                if tid in taken_t or guid in taken_g:
                    continue
                t = tmap[tid]
                gmap[guid].add(tid, pub, t["published_date"] or date.min, t["sig"])
                last_seen[guid] = step
                taken_t.add(tid)
                taken_g.add(guid)
            for t in candidates:
                if t["table_id"] not in taken_t:
                    uid += 1
                    g = Group(uid, section)
                    g.add(t["table_id"], pub, t["published_date"] or date.min, t["sig"])
                    groups.append(g)
                    last_seen[uid] = step
        stats["clusters_pass1"] += len(groups)
        groups = _stitch(groups, idf, stitch_threshold, stats)
        for g in groups:
            for tid, *_ in g.members:
                assigned[tid] = g
    return assigned


def _stitch(groups: list[Group], idf: Idf, threshold: float, stats: Counter) -> list[Group]:
    """Merge groups that never share an issue and have similar edge signatures."""
    common = idf.common()
    for _round in range(3):
        index: dict[str, set[int]] = defaultdict(set)
        alive = {g.uid: g for g in groups}
        for g in groups:
            for sig in g.edges():
                for tok in sig.tokens() - common:
                    index[tok].add(g.uid)
        pairs: set[tuple[int, int]] = set()
        for uids in index.values():
            if len(uids) > 200:  # still too common to be informative
                continue
            ul = sorted(uids)
            for i, a in enumerate(ul):
                for b in ul[i + 1:]:
                    pairs.add((a, b))
        scored = []
        for a, b in pairs:
            ga, gb = alive[a], alive[b]
            if ga.pubs & gb.pubs or differ(ga.subject, gb.subject):
                continue
            s = max(stitch_similarity(x, y, idf) for x in ga.edges() for y in gb.edges())
            if s >= threshold:
                scored.append((s, a, b))
        if not scored:
            break
        scored.sort(reverse=True)
        merged = 0
        for _s, a, b in scored:
            ga, gb = alive.get(a), alive.get(b)
            if ga is None or gb is None or ga is gb or ga.pubs & gb.pubs or differ(ga.subject, gb.subject):
                continue
            # the larger group absorbs the smaller one
            keep, drop = (ga, gb) if len(ga.members) >= len(gb.members) else (gb, ga)
            for m in drop.members:
                keep.add(*m)
            alive.pop(drop.uid)
            alive[keep.uid] = keep
            merged += 1
        stats["clusters_stitched"] += merged
        groups = list(alive.values())
        if not merged:
            break
    return groups
