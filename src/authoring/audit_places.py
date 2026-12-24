"""Which fields an auditor means by "Thursday worksheet 0 answer 1".

Auditors name a place by its JSON pointer, or in words: a day, a worksheet by number or title, a
part ("answer key", "passage", "teacher guide, Watch for"), a question by number. They count from
0 or from 1, and nothing says which. ``places_meant`` picks the fields such words fit, out of the
ones that hold the quoted text. Each clue only narrows; a clue that fits nothing names no place.
"""

from __future__ import annotations

import re
from typing import Any

from .text_edits import normalise

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_POINTER = re.compile(
    r"(?<![\w/])/?((?:days|teacher_guide|prep_checks|materials|arc|title|packet_title|theme|"
    r"narrator|subject)(?:/[a-z0-9_]+)+|(?<=/)(?:arc|title|packet_title|theme|narrator|subject))"
    r"(?![\w/])"
)
_BETWEEN = re.compile(r";|&|\balso\b|\band\b|\bvs\b")  # from one place to the next
_ITEM = r"(?:question|answer|task|item|pair|grid|q)s?"
# The parts of a week, by the words for them and the pointers they are at.
_PARTS = (
    ("guide", r"\bguide\b|\btg\b", r"/teacher_guide/"),
    ("prep", r"\bprep\b", r"/prep_checks/"),
    ("passage", r"\bpassages?\b|\bparagraph\b", r"/days/\d+/worksheets/\d+/data/passage$"),
    ("instructions", r"\binstructions\b", r"/days/\d+/worksheets/\d+/data/instructions$"),
    ("vocabulary", r"\bvocabulary\b", r"/days/\d+/worksheets/\d+/data/vocabulary/"),
    ("materials", r"\bmaterials\b", r"/(days/\d+/)?materials/"),
    ("arc", r"\barc\b|\boverview\b", r"/(teacher_guide/)?arc$"),
)
_KEY = r"/days/\d+/worksheets/\d+/answers/"
_PAGE = r"/days/\d+/worksheets/\d+/(answers|data)/(?!passage$)"
_SECTIONS = (  # of a teacher-guide day: its heading, and the style of the block under it
    (r"\banswers?\b", "answer"),
    (r"\bwatch for\b", "misconception"),
    (r"\bif there's time\b", "extension"),
    (r"\btalk about it\b", "discuss"),
    (r"\bwhat to say\b", "say"),
)


def pointers_named(fields: dict[str, str] | list[str], where: str) -> list[str]:
    """The fields ``where`` names by pointer: in full, or by a part that holds only one field."""
    out = []
    for token in _POINTER.findall(where):
        whole = f"/{token}"
        under = [p for p in fields if p.startswith(f"{whole}/")]
        out += [whole] if whole in fields else under if len(under) == 1 else []
    return list(dict.fromkeys(out))


def day_of(doc: dict[str, Any], pointer: str) -> str:
    m = re.match(r"/(days|teacher_guide/days|prep_checks)/(\d+)", pointer)
    if not m:
        return ""
    group = doc["teacher_guide"]["days"] if "guide" in m.group(1) else doc[m.group(1)]
    return str(group[int(m.group(2))].get("day", "")).casefold()


def _style(doc: dict[str, Any], pointer: str) -> str | None:
    m = re.match(r"/teacher_guide/days/(\d+)/blocks/(\d+)/", pointer)
    if not m:
        return None
    return doc["teacher_guide"]["days"][int(m.group(1))]["blocks"][int(m.group(2))].get("style")


def _with_titles_marked(doc: dict[str, Any], where: str) -> str:
    """``where`` in plain small letters, each worksheet title replaced by "§day.sheet§" and any
    other quoted title dropped, so that the words of a title are not read as a place. A title that
    another title that day starts with ("Moon", "Moon Phases Chart") may be short for it, so it
    stands for both."""
    titles = {}
    for i, day in enumerate(doc["days"]):
        for j, ws in enumerate(day["worksheets"]):
            for key in ("title", "passage_title"):
                title = normalise(str((ws.get("data") or {}).get(key) or ""))
                if title:
                    titles.setdefault(title, []).append(f"{i}.{j}")
    where = normalise(where)
    for title in sorted(titles, key=len, reverse=True):
        days = {at.split(".")[0] for at in titles[title]}
        longer = [
            at
            for other, places in titles.items()
            for at in places
            if other.startswith(f"{title} ") and at.split(".")[0] in days
        ]
        marks = "".join(f" §{at}§ " for at in dict.fromkeys(titles[title] + longer))
        where = re.sub(rf"(?<!\w){re.escape(title)}(?!\w)", marks, where)
    return re.sub(r"(?<!\w)(['\"])([^§]+?)\1(?!\w)", " ", where)


def _either_base(number: str, pattern: str, hits: list[str]) -> list[str]:
    """The hits whose index is ``number`` counted from 0 or from 1; all of them if none is."""
    wanted = {int(number), int(number) - 1}
    fit = [p for p in hits if (m := re.match(pattern, p)) and int(m.group(1)) in wanted]
    return fit or hits


def _fitting(doc: dict[str, Any], hits: list[str], words: str, day: str) -> list[str]:
    """The hits one place in words fits, on ``day`` when it names none itself; none when it gives
    no clue of its own."""
    days = [d for d in DAYS if d in words]
    left, clues = hits, len(days)
    if days or day:
        left = [p for p in left if day_of(doc, p) in (days or [day])]
    parts = [at for _, said, at in _PARTS if re.search(said, words)]
    guide = _PARTS[0][2] in parts
    if re.search(r"\banswer keys?\b", words) or (not guide and re.search(r"\banswers?\b", words)):
        parts.append(_KEY)
    elif not guide and re.search(rf"\b(?:{_ITEM}|discuss|discussion)\b", words):
        parts.append(_PAGE)
    if parts:
        left, clues = [p for p in left if any(re.match(at, p) for at in parts)], clues + 1
    sheets = re.findall(r"§(\d+)\.(\d+)§", words)
    if sheets:
        on = tuple(f"/days/{i}/worksheets/{j}/" for i, j in sheets)
        left, clues = [p for p in left if p.startswith(on) or not p.startswith("/days/")], clues + 1
    elif m := re.search(r"\bworksheet (\d+)", words):
        left = _either_base(m.group(1), r"/days/\d+/worksheets/(\d+)/", left)
    elif re.search(r"\breading\b", words) and not guide:
        kinds = {
            f"/days/{i}/worksheets/{j}/": ws["kind"]
            for i, day in enumerate(doc["days"])
            for j, ws in enumerate(day["worksheets"])
        }
        reading = tuple(p for p, kind in kinds.items() if kind == "readingWorksheet")
        left = [p for p in left if p.startswith(reading)] or left
    if m := re.search(rf"\b{_ITEM}[ .]?(\d+)", words):
        left = _either_base(
            m.group(1), r"/days/\d+/worksheets/\d+/(?:answers|data/\w+)/(\d+)", left
        )
    if guide:
        styles = {style for said, style in _SECTIONS if re.search(said, words)}
        left = [p for p in left if _style(doc, p) in styles | {None}] if styles else left
    return left if clues else []


def places_meant(doc: dict[str, Any], hits: list[str], where: str) -> tuple[list[str], bool]:
    """The fields among ``hits`` that ``where`` means, and whether that is clear: each place it
    names is one field. When it names none of them, all the hits and not clear."""
    if len(hits) < 2:
        return hits, True
    found: list[str] = []
    clear, day = True, ""
    for words in _BETWEEN.split(_with_titles_marked(doc, where)):
        named = [p for p in pointers_named(hits, words) if p in hits]
        if named:
            found += named
            continue
        fit = _fitting(doc, hits, words, day)
        day = next((d for d in DAYS if d in words), day)
        found += fit
        clear = clear and len(fit) < 2
    found = [p for p in hits if p in found]
    return (found, clear) if found else (hits, False)
