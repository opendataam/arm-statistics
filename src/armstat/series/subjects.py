"""Whole headings and subjects of the tables of the monthly bulletin, used to match them across issues.

The extraction gives a Word table the last three paragraphs above it. The wages of part-time and
contract workers have a heading of four, so it lost its first words and read like the one of the
average wages of all employees. The beginning is in the text of the file."""

from __future__ import annotations

import re
from bisect import bisect_left
from collections import defaultdict

# a heading that starts in the middle: a word in lower case, not "բ) …" and not a unit or "continued"
_CUT_RE = re.compile(r"\s*(?!շարունակ|մլն|մլրդ|հազ|դրամ|մարդ|միավոր|տոկոս|տոննա|քառ|խոր|կմ)[ա-և]{2,}")
_MAX_LINES = 4

# Tables of one section with the same rows, columns and nearly the same words, that are told apart by
# what they measure. The heading of the section, "wages and number of employees", is not a subject.
SUBJECTS = {
    "142": re.compile(
        r"(?P<part_time_wage>պայմանագր\w* աշխատողների միջին ամսական (?:անվանական )?աշխատավարձ)"
        r"|(?P<wage_ratio>աշխատավարձ\w* կին ?/ ?տղամարդ հարաբերակցություն)"
        r"|(?P<employees>(?<!վարձատրություն և )աշխատողների (?:միջին )?(?:ցուցակային )?թվաքանակ)"
        r"|(?P<wage>անվանական (?:միջին ամսական )?աշխատավարձ(?!\w* կին ?/))", re.I),
}


def subject_of(section: str, heading: str | None) -> str | None:
    """What a table measures, for the sections where tables are easily taken for one another.

    None for a table of both employees and wages. Of several wages the last one counts: the heading of
    the table before may stand first."""
    if section not in SUBJECTS:
        return None
    found = [m.lastgroup for m in SUBJECTS[section].finditer(" ".join((heading or "").split()))]
    return found[-1] if found and ("employees" not in found or len(set(found)) == 1) else None


def is_cut(heading: str | None) -> bool:
    return bool(_CUT_RE.match(heading or ""))


def cut_beginnings(text: str, captions: list[str | None]) -> dict[int, str]:
    """{i: words before captions[i]} for the captions that start in the middle of a sentence.

    ``text`` is the text of a Word file, a paragraph or a table row (with tabs) per line; the captions
    are those of its tables in their order."""
    words: list[str] = []
    line_of: list[int] = []
    lines = text.split("\n")
    for n, line in enumerate(lines):
        found = line.split()
        words += found
        line_of += [n] * len(found)
    places: dict[str, list[int]] = defaultdict(list)
    for k, w in enumerate(words):
        places[w].append(k)
    out: dict[int, str] = {}
    pos = 0  # tables follow each other: "բ) մասնավոր" of a later table is not taken for an earlier one
    for i, caption in enumerate(captions):
        own = (caption or "").split()
        if not own:
            continue
        starts = places.get(own[0], [])
        at = next((k for k in starts[bisect_left(starts, pos):] if words[k:k + len(own)] == own), None)
        if at is None:
            continue
        pos = at + len(own)
        if not is_cut(caption):
            continue
        first = next(k for k in range(at, -1, -1) if k == 0 or line_of[k - 1] != line_of[at])
        before = " ".join(words[first:at])
        n, taken = line_of[at] - 1, 0
        while n >= 0 and taken < _MAX_LINES and (not before or is_cut(before)):
            line = " ".join(lines[n].split())
            if "\t" in lines[n]:  # a row of the table before
                break
            if line:
                before, taken = f"{line} {before}".strip(), taken + 1
            n -= 1
        if before and not is_cut(before):
            out[i] = before
    return out
