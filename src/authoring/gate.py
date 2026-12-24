"""Completeness gate (M3.4): what the schema allows but a printable, teachable week cannot lack.

``located_problems`` returns every problem found, each with where it is: one day of the week
(an index into ``week.days``) or the week as a whole. A day-scoped repair (``day_repair.py``)
sends back only the days with problems. ``completeness_problems`` is the same list as text;
``make_week_check`` wraps it as the ``check`` hook of ``generate_structured`` so each problem
list becomes repair feedback.
``completeness_warnings`` lists gaps worth a look that never fail a week (the run record keeps
them for the review screen). All checks are deterministic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from weekdoc import HEADLESS_PAGE_KINDS, WeekDoc, art, is_page, item_refs
from weekdoc.render import draw_worksheet
from weekdoc.kinds_pictures import (
    PICTURE_KINDS,
    miscounted,
    picture_names,
    settle,
    told_apart,
    too_alike,
)

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
GUIDE_CALLOUTS = ("answer", "misconception", "extension", "discuss")
# Pages the child does with things off the desk: the day should say what to gather.
HANDS_ON_KINDS = {"doingCard", "cutCards"}
MIN_PREP_CHECKS = 8
# Printed sheets per day. A doingCard or note is not a sheet: it prints at the foot of one.
MIN_PAGES_PER_DAY = 2
MAX_PAGES_PER_DAY = 3
# Open-response pages: the child writes or draws something personal, so there is no key to give.
OPEN_RESPONSE_KINDS = {
    "writingScaffoldWorksheet",
    "letterWorksheet",
    "storyMapWorksheet",
    "taskList",
}
# A 2 or 3 row matching page may keep one row lined up with its answer (3 rows have only two fully
# mixed orders); a longer page may keep none.
SHORT_MATCHING_ROWS = 3
MAX_REPORTED = 12
PICTURE_DAYS_3_TO_5 = 3  # days a week with a page that works with pictures; every day in K-2
# Answer lines under the eight-Moon page, which is the fullest picture page there is.
EIGHT_MOONS_MAX_LINES = 2

# What fits on one Letter page, from the four sample weeks (December 2026): reading pages of up
# to 300 passage words plus a 60-word warm-up fitted; the food truck week's pages ran over at
# about that size with bigger answer boxes, and five ten-frame problems ran a third of a page
# over. These are a cheap first check that works without a browser; the page check
# (page_check.py) measures the real page, so recalibrate these from its run records.
READING_MAX_WORDS = 360  # passage + instructions
READING_MAX_ANSWER_LINES = 8
TEN_FRAME_MAX_PROBLEMS = 4
_WORD = re.compile(r"\w+")

_PLACEHOLDER = re.compile(
    r"\bTBD\b|\blorem\b|\bipsum\b|\[\s*insert|\binsert (?:text|name|question|answer)\b"
    r"|\bplaceholder\b|\bTODO\b|\bX{3,}\b|\bfill in later\b",
    re.I,
)


@dataclass(frozen=True)
class Problem:
    """One reason a week goes back. ``scope`` is the index of the day in ``week.days`` it is on,
    or None for the week as a whole (the day list, the number of prep checks, the guide's day
    list, the week's own fields)."""

    text: str
    scope: int | None = None
    # Worth asking the author to fix, but never worth losing the week: the page already prints
    # something right. What is left when the repairs run out is a warning (``day_repair``).
    soft: bool = False


def hard(problems: list[Problem]) -> list[Problem]:
    """The problems a week can't be handed over with."""
    return [p for p in problems if not p.soft]


def describe(problems: list[Problem]) -> str:
    """Problems as one line of repair feedback, as the gate has always written it."""
    extra = f" (+{len(problems) - MAX_REPORTED} more)" if len(problems) > MAX_REPORTED else ""
    return "; ".join(p.text for p in problems[:MAX_REPORTED]) + extra


def _strings(x: Any, path: str = "") -> list[tuple[str, str]]:
    if isinstance(x, str):
        return [(path, x)]
    if isinstance(x, dict):
        return [s for k, v in x.items() for s in _strings(v, f"{path}.{k}" if path else k)]
    if isinstance(x, (list, tuple)):
        return [s for i, v in enumerate(x) for s in _strings(v, f"{path}.{i}")]
    return []


def _int_prefix(answer: str) -> int | None:
    m = re.match(r"\s*(-?\d+)\b", answer)
    return int(m.group(1)) if m else None


def _expected_arithmetic(kind: str, data: dict[str, Any], idx: int) -> int | None:
    """Recompute the answer for an arithmetic problem, or None for kinds we do not recompute."""
    try:
        if kind in ("twoOperandWorksheet", "mathWorksheet"):
            p = data["problems"][idx]
            a, b, op = int(p["operand_one"]), int(p["operand_two"]), p.get("operator", "+")
        elif kind == "speedMath":
            p = data["problems"][idx]
            a, b, op = int(p["a"]), int(p["b"]), p["op"]
        elif kind == "tenFrameWorksheet":
            p = data["problems"][idx]
            a, b, op = int(p["addend_a"]), int(p["addend_b"]), "+"
        else:
            return None
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return a + b if op == "+" else a - b


def _clock_problems(where: str, data: dict[str, Any], answers: dict[str, str]) -> list[str]:
    """Each answer on a clock page must be the time its clock is drawn at, as H:MM."""
    out = []
    for i, clock in enumerate(data["clocks"]):
        ref, expected = f"clocks.{i}", f"{clock['hour']}:{clock['minute']:02d}"
        if ref in answers and answers[ref].strip() != expected:
            out.append(
                f"{where}: {ref} answer {answers[ref]!r} is wrong; the clock shows {expected} "
                f'(write exactly "{expected}")'
            )
    return out


def _norm(s: str) -> str:
    return " ".join(s.casefold().split())


def _size_problems(where: str, kind: str, data: dict[str, Any]) -> list[str]:
    """Pages that will not fit on one Letter sheet, by counts alone (see READING_MAX_WORDS)."""
    out = []
    if kind == "readingWorksheet":
        words = len(_WORD.findall(str(data.get("passage", "")))) + len(
            _WORD.findall(str(data.get("instructions") or ""))
        )
        if words > READING_MAX_WORDS:
            out.append(
                f"{where}: passage and warm-up are {words} words; one page holds about "
                f"{READING_MAX_WORDS}, so shorten them"
            )
        lines = sum(int(q.get("response_lines", 2)) for q in data.get("questions", []))
        if lines > READING_MAX_ANSWER_LINES:
            out.append(
                f"{where}: the questions have {lines} answer lines; keep it to "
                f"{READING_MAX_ANSWER_LINES} so the page fits"
            )
    if kind == "tenFrameWorksheet" and len(data.get("problems", [])) > TEN_FRAME_MAX_PROBLEMS:
        out.append(
            f"{where}: {len(data['problems'])} ten-frame problems run past one page; use at most "
            f"{TEN_FRAME_MAX_PROBLEMS}"
        )
    if kind == "moonPhasesWorksheet" and data.get("moons") == 8:
        lines = sum(int(q.get("lines", 1)) for q in data.get("questions", []))
        if lines > EIGHT_MOONS_MAX_LINES:
            out.append(
                f"{where}: with 8 moons the questions have room for {EIGHT_MOONS_MAX_LINES} answer "
                f"lines, not {lines}"
            )
    return out


def _alike_problems(where: str, ws: Any) -> list[str]:
    return [
        f"{where}: a child can't tell these pictures apart on one page: {clash}; use a "
        "different picture for each thing"
        for clash in too_alike(ws.kind, ws.data)
    ]


def _counting_problems(day: str, ws: Any) -> list[str]:
    """Counted things whose drawings would not agree with the key. The page prints a word card
    (or a plain symbol) for them, so its count is right either way: these are soft problems."""
    where = f"{day} worksheet {ws.id} ({ws.kind})"
    out = [
        f"{where}: {why}; use a drawing of one thing that is only itself"
        for why in miscounted(ws.kind, ws.data)
    ]
    return out + (_alike_problems(where, ws) if ws.kind == "sceneCountWorksheet" else [])


def _worksheet_problems(day: str, ws: Any) -> list[str]:
    out: list[str] = []
    where = f"{day} worksheet {ws.id} ({ws.kind})"
    refs = [r.ref for r in item_refs(ws.kind, ws.data)]
    answers = {a.item_ref: a.answer for a in ws.answers}
    if len(answers) != len(ws.answers):
        out.append(f"{where}: duplicate item_ref in answers")
    if refs and ws.kind not in OPEN_RESPONSE_KINDS:
        missing = [r for r in refs if r not in answers]
        if missing:
            out.append(
                f"{where}: answers missing for item_refs {', '.join(missing[:6])}"
                f"{' ...' if len(missing) > 6 else ''} (every item_ref needs an answer)"
            )
    if ws.kind == "readClockWorksheet":
        out += _clock_problems(where, ws.data, answers)
    out += _size_problems(where, ws.kind, ws.data)
    if ws.kind in PICTURE_KINDS:
        try:
            draw_worksheet(ws.kind, ws.data, day, ws.id)
        except Exception as exc:  # the author can change the data; a crash would lose the week
            out.append(f"{where}: the page can't be drawn ({type(exc).__name__}); use fewer things")
    if ws.kind != "sceneCountWorksheet":  # a scene's are in _counting_problems
        out += _alike_problems(where, ws)
    if ws.kind == "labeledDiagramWorksheet":
        bare = [str(lb.get("number")) for lb in ws.data.get("labels", []) if not lb.get("hint")]
        if bare:
            out.append(
                f"{where}: labels {', '.join(bare)} have no hint. The child draws the picture, so "
                'each numbered line needs a clue saying which part it names ("wiggles to swim")'
            )
    for ref, ans in answers.items():
        m = re.fullmatch(r"problems\.(\d+)", ref)
        if m:
            expected = _expected_arithmetic(ws.kind, ws.data, int(m.group(1)))
            if expected is not None and _int_prefix(ans) != expected:
                out.append(
                    f"{where}: {ref} answer {ans!r} is wrong; the correct answer is {expected}"
                )
    if ws.kind == "matchingWorksheet" and ws.answers:
        left = ws.data.get("left_items", [])
        right = [
            r if isinstance(r, str) else r.get("text", "") for r in ws.data.get("right_items", [])
        ]
        rights = {_norm(r): i for i, r in enumerate(right)}
        picked: list[int] = []
        aligned: list[str] = []
        for ref, ans in answers.items():
            hit = rights.get(_norm(ans))
            if hit is None:
                out.append(f"{where}: answer for {ref} ({ans!r}) is not one of right_items")
            else:
                picked.append(hit)
                if ref == f"left_items.{hit}":
                    aligned.append(ref)
        if len(set(picked)) != len(picked):
            out.append(
                f"{where}: two left items share one right item; each right item is used once"
            )
        if len(aligned) > (1 if len(left) <= SHORT_MATCHING_ROWS else 0):
            out.append(
                f"{where}: these rows print an item beside its own answer: {', '.join(aligned)}; "
                "reorder right_items so each one sits on a different row from its left item "
                "(the answers stay the same)"
            )
    if ws.kind == "wordSortWorksheet" and ws.answers:
        labels = [
            c if isinstance(c, str) else c.get("label", "") for c in ws.data.get("categories", [])
        ]
        for ref, ans in answers.items():
            if not any(_norm(lab) in _norm(ans) for lab in labels if lab):
                out.append(
                    f"{where}: answer for {ref} ({ans!r}) names none of the categories {labels}"
                )
    return out


def completeness_problems(
    week: WeekDoc,
    *,
    allowed_standards: set[str] | None = None,
) -> list[str]:
    return [p.text for p in located_problems(week, allowed_standards=allowed_standards)]


def _path_scope(week: WeekDoc, path: str, day_index: dict[str, int]) -> int | None:
    """The day a dumped field belongs to, from its path ("days.2.…", "teacher_guide.days.1.…",
    "prep_checks.4.…"), or None for the week's own fields."""
    parts = path.split(".")
    try:
        if parts[0] == "days":
            return int(parts[1])
        if parts[0] == "teacher_guide" and parts[1] == "days":
            return day_index.get(week.teacher_guide.days[int(parts[2])].day)
        if parts[0] == "prep_checks":
            return day_index.get(week.prep_checks[int(parts[1])].day)
    except (IndexError, ValueError):
        return None
    return None


def located_problems(
    week: WeekDoc,
    *,
    allowed_standards: set[str] | None = None,
) -> list[Problem]:
    problems: list[Problem] = []
    day_index = {d.day: i for i, d in enumerate(week.days)}

    def add(text: str, scope: int | None = None) -> None:
        problems.append(Problem(text, scope))

    if [d.day for d in week.days] != DAYS:
        add("days must be exactly Monday, Tuesday, Wednesday, Thursday, Friday in order")
    for i, d in enumerate(week.days):
        pages = [ws for ws in d.worksheets if is_page(ws.kind)]
        if len(pages) < MIN_PAGES_PER_DAY:
            add(
                f"{d.day} has {len(pages)} printed page(s); need at least {MIN_PAGES_PER_DAY} "
                "(a doingCard or note is not a page)",
                i,
            )
        for n, ws in enumerate(pages, 1):
            if ws.kind in HEADLESS_PAGE_KINDS:
                missing = [f for f in ("title", "instructions") if not ws.data.get(f)]
                if missing:
                    add(
                        f"{d.day} page {n} ({ws.kind}) has no {' or '.join(missing)}; every page "
                        "needs a title and one sentence telling the child what to do",
                        i,
                    )
        if not d.standards:
            add(f"{d.day} lists no standards", i)
        for ws in d.worksheets:
            for text in _worksheet_problems(d.day, ws):
                add(text, i)
            problems += [Problem(text, i, soft=True) for text in _counting_problems(d.day, ws)]
    if len(week.prep_checks) < MIN_PREP_CHECKS:
        add(f"only {len(week.prep_checks)} prep checks; need at least {MIN_PREP_CHECKS} (about 10)")
    checked_days = {c.day for c in week.prep_checks}
    for day in DAYS:
        if day not in checked_days:
            add(f"no prep check on {day}", day_index.get(day))
    if [g.day for g in week.teacher_guide.days] != DAYS:
        add("teacher_guide must have exactly one entry for each of Monday..Friday in order")
    for g in week.teacher_guide.days:
        styles = {b.style for b in g.blocks if b.style}
        for need in GUIDE_CALLOUTS:
            if need not in styles:
                add(f"teacher_guide {g.day} lacks a '{need}' callout block", day_index.get(g.day))
    if allowed_standards is not None:
        for i, d in enumerate(week.days):
            bad = [s for s in d.standards if s not in allowed_standards]
            if bad:
                add(f"{d.day} uses standards not in the STANDARDS list: {', '.join(bad)}", i)
        for c in week.prep_checks:
            if c.standard_id not in allowed_standards:
                add(
                    f"prep check {c.id} standard_id {c.standard_id} is not in the STANDARDS list",
                    day_index.get(c.day),
                )
    placeholder_hits = 0
    for path, text in _strings(week.model_dump(mode="json", by_alias=True)):
        if _PLACEHOLDER.search(text) or text.strip() in ("...", "…"):
            placeholder_hits += 1
            if placeholder_hits <= 2:
                add(
                    f"placeholder text at {path}: {text[:60]!r}", _path_scope(week, path, day_index)
                )
    return problems


def _unused_vocabulary(data: dict[str, Any]) -> list[str]:
    """The Words to Know that a reading page's passage never uses, in the singular or plural."""
    passage = " ".join(_WORD.findall(str(data.get("passage", "")).casefold()))
    out = []
    for v in data.get("vocabulary") or []:
        term = str(v.get("term", "") if isinstance(v, dict) else v)
        words = " ".join(_WORD.findall(term.casefold()))
        stem = re.sub(r"(?<=\w{3})(?:ies|y|es|s|e)$", "", words)
        if words and not re.search(rf"\b{re.escape(stem)}(?:ies|y|es|s|e|ed|d|ing)?\b", passage):
            out.append(term)
    return out


def _pictures_do_a_job(ws: Any) -> bool:
    """Whether the child works with the page's pictures (counts, names, sorts, orders, matches or
    traces them). A picture beside a title or a passage is not that."""
    if ws.kind in PICTURE_KINDS:
        return True
    return ws.kind != "readingWorksheet" and any(picture_names(ws.data))


def _grade(week: WeekDoc) -> int | None:
    m = re.match(r"\s*(?:grade\s*)?(k\b|kindergarten|\d{1,2}\b)", week.grade_band, re.I)
    return None if not m else 0 if m.group(1)[0] in "kK" else int(m.group(1))


def picture_warnings(week: WeekDoc) -> list[str]:
    """Pictures the library doesn't have (the page prints the closest one, or the word), and too
    few picture pages for a young child. Neither ever sends a week back."""
    known, out = art.pictures(), []

    def missing(where: str, name: str, got: art.Picture | None) -> None:
        instead = f"“{got.name}” is printed" if got else "no picture is printed"
        line = f"{where} asks for a picture called “{name}”, which the library lacks; {instead}"
        if line not in out:
            out.append(line)

    if week.picture and week.picture not in known:
        missing("The week", week.picture, art.find(week.picture))
    for d in week.days:
        for ws in d.worksheets:
            where = f"{d.day} “{ws.data.get('title') or 'card'}”"
            if ws.picture and ws.picture not in known:
                missing(where, ws.picture, art.find(ws.picture))
            whys = miscounted(ws.kind, ws.data)
            if ws.kind == "sceneCountWorksheet":
                whys += [f"{c} look too alike" for c in too_alike(ws.kind, ws.data)]
            instead = "symbol" if ws.kind == "pictographWorksheet" else "word on a card"
            out += [f"{where}: {why}. A {instead} is printed instead" for why in whys]
            printed = {}
            for group in told_apart(ws.kind, ws.data):
                printed |= dict(zip(group, settle(group), strict=True))
            for name in picture_names(ws.data):
                if name not in known:
                    missing(where, name, printed[name] if name in printed else art.find(name))
    grade = _grade(week)
    days = [d.day for d in week.days if any(map(_pictures_do_a_job, d.worksheets))]
    if grade is not None and grade <= 2 and len(days) < len(week.days):
        without = [d.day for d in week.days if d.day not in days]
        out.append(f"No page works with pictures on {', '.join(without)}")
    elif grade is not None and 3 <= grade <= 5 and len(days) < PICTURE_DAYS_3_TO_5:
        out.append(f"Only {len(days)} day(s) have a page that works with pictures")
    return out


def completeness_warnings(week: WeekDoc) -> list[str]:
    """Gaps a parent would notice but that do not stop the week: they never trigger a repair.

    Worded for the admin review screen, so pages are named by label, never by id.
    """
    warnings: list[str] = []
    for d in week.days:
        cards = [ws for ws in d.worksheets if ws.kind in HANDS_ON_KINDS]
        if cards and not d.materials and not week.materials:
            labels = [
                str(ws.data.get("label") or ws.data.get("title") or "").strip() for ws in cards
            ]
            named = ", ".join(f"“{lab}”" for lab in labels if lab)
            warnings.append(
                f"{d.day} has a hands-on card{f' ({named})' if named else ''} "
                "but nothing to gather for it"
            )
        for ws in d.worksheets:
            unused = _unused_vocabulary(ws.data) if ws.kind == "readingWorksheet" else []
            if unused:
                named = ", ".join(f"“{term}”" for term in unused)
                warnings.append(
                    f"{d.day} “{ws.data.get('title')}” lists {named} under Words to Know, but the "
                    "passage does not use it"
                )
    for g in week.teacher_guide.days:
        if not any(b.style == "say" for b in g.blocks):
            warnings.append(f"{g.day}'s guide has no script for what to say")
    return warnings + picture_warnings(week)


def make_week_check(*, allowed_standards: set[str] | None) -> Callable[[WeekDoc], str | None]:
    """The ``check`` hook for generate_structured."""

    def check(week: WeekDoc) -> str | None:
        problems = located_problems(week, allowed_standards=allowed_standards)
        return describe(problems) if problems else None

    return check
