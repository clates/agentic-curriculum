"""Step 1 of the pipeline: the week plan (narrator, arc, days, worksheet kinds + focus).

When the week is written one day at a time (``AUTHOR_PIPELINE=days``, ``ladder.py``) the plan
also carries what keeps five separate writers consistent: a short style sheet and the
callbacks between days. Both are optional in the model, so plans stored before them still
load; ``plan_faults`` requires them for the day-by-day writer.
"""

from __future__ import annotations

import re
from typing import Annotated, Callable, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator
from weekdoc import HOSTED_KINDS, is_page
from weekdoc.kinds_pictures import PICTURE_KINDS

from .catalog import MENU_HIDDEN
from .gate import (
    DAYS,
    MAX_PAGES_PER_DAY,
    MIN_PAGES_PER_DAY,
    PICTURE_DAYS_3_TO_5,
    READING_MAX_ANSWER_LINES,
    TEN_FRAME_MAX_PROBLEMS,
)

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)]
RespondsBy = Literal[
    "writes words",
    "writes numbers",
    "circles or marks",
    "draws",
    "cuts and sorts",
    "says aloud",
    "does off the page",
]


class PlanWorksheet(BaseModel):
    id: str
    kind: str
    focus: str = Field(min_length=3)
    responds_by: RespondsBy  # how the child answers on this page
    # The library drawings the child works with on this page; not the one beside a title or passage.
    pictures: list[str] = Field(default_factory=list, max_length=20)
    # What fills most of the page, with counts ("6 word problems, 2 lines each"). Longer than a
    # Line: a page of several tasks often needs 300 to 400 characters to say it.
    fills: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]

    @model_validator(mode="after")
    def _kind_exists(self) -> "PlanWorksheet":
        if self.kind not in HOSTED_KINDS or self.kind in MENU_HIDDEN:
            raise ValueError(f"kind {self.kind!r} is not in the kind menu")
        return self


class PlanDay(BaseModel):
    day: str
    title: str = Field(min_length=1)
    standards: list[str] = Field(min_length=1)
    worksheets: list[PlanWorksheet]


class StoryFact(BaseModel):
    """A name, number, price, size, time or place the story uses on more than one page."""

    fact: Line
    value: Line


class WatchFact(BaseModel):
    """Something children's sources often get wrong about the topic, and the right version."""

    wrong: Line
    right: Line


class Character(BaseModel):
    """Someone the story names on more than one day."""

    name: Line
    who: Line  # one line: what they are and how they talk or act


class StyleSheet(BaseModel):
    """How the week sounds, so days written apart read as one week."""

    voice: Line  # how the narrator talks ("cheerful, short sentences, asks the child questions")
    person_and_tense: Line  # "the narrator speaks in first person, present tense"
    reading_level: Line  # sentence length and words to use or avoid
    recurring_phrases: list[Line] = Field(default_factory=list, max_length=8)
    characters: list[Character] = Field(default_factory=list, max_length=10)


class Callback(BaseModel):
    """A later day refers back to something an earlier day did."""

    day: str  # the day that refers back
    refers_to: str  # the earlier day
    what: Line  # what is recalled, in one line


class WeekPlan(BaseModel):
    narrator: str = Field(min_length=1)
    arc: str = Field(min_length=1)
    days: list[PlanDay]
    # Pinned before any page is written, so later pages agree and repeated mistakes are named.
    story_facts: list[StoryFact] = Field(max_length=30)
    watch_facts: list[WatchFact] = Field(min_length=3, max_length=5)
    # For a week written one day at a time; optional so older plans still load.
    style: StyleSheet | None = None
    callbacks: list[Callback] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def _shape(self) -> "WeekPlan":
        if [d.day for d in self.days] != DAYS:
            raise ValueError(
                "plan must cover Monday, Tuesday, Wednesday, Thursday, Friday in order"
            )
        for d in self.days:
            pages = sum(1 for w in d.worksheets if is_page(w.kind))
            if not MIN_PAGES_PER_DAY <= pages <= MAX_PAGES_PER_DAY:
                raise ValueError(
                    f"{d.day} has {pages} printed page(s); plan {MIN_PAGES_PER_DAY} to "
                    f"{MAX_PAGES_PER_DAY} (a doingCard is not a page: it prints at the foot of one)"
                )
        ids = [w.id for d in self.days for w in d.worksheets]
        if len(set(ids)) != len(ids):
            raise ValueError("worksheet ids must be unique across the week")
        facts = [f.fact.casefold() for f in self.story_facts]
        if len(set(facts)) != len(facts):
            raise ValueError("each story fact appears once in story_facts, with one value")
        return self

    def kinds(self) -> list[str]:
        return sorted({w.kind for d in self.days for w in d.worksheets})


def make_plan_check(allowed_standards: set[str]) -> Callable[[WeekPlan], str | None]:
    def check(plan: WeekPlan) -> str | None:
        bad = sorted({s for d in plan.days for s in d.standards if s not in allowed_standards})
        if bad:
            return f"plan uses standards not in the STANDARDS list: {', '.join(bad)}"
        return None

    return check


# Kinds that work with pictures only when the page is given some.
_TAKES_PICTURES = frozenset(
    {
        "matchingWorksheet",
        "wordSortWorksheet",
        "sequencingWorksheet",
        "pictureSequenceWorksheet",
        "pictographWorksheet",
    }
)


def picture_fault(plan: WeekPlan, grade: int) -> str | None:
    """What a plan lacks when too few of its days have a page that works with pictures: every
    day up to grade 2, three days in grades 3 to 5 (rule 25)."""
    without = [
        d.day
        for d in plan.days
        if not any(
            w.kind in PICTURE_KINDS or (w.kind in _TAKES_PICTURES and w.pictures)
            for w in d.worksheets
        )
    ]
    days = len(plan.days) - len(without)
    if grade > 5 or not without or (grade >= 3 and days >= PICTURE_DAYS_3_TO_5):
        return None
    need = "every day needs one" if grade <= 2 else f"at least {PICTURE_DAYS_3_TO_5} days need one"
    return (
        f"no page works with pictures on {', '.join(without)}, and {need}; replace a page there "
        f"with {', '.join(sorted(PICTURE_KINDS))}, or one of {', '.join(sorted(_TAKES_PICTURES))} "
        'with the PICTURES ids it prints in "pictures"'
    )


# The count next to the noun: "3 problems", "6 ten-frame problems", never "6 to 10" or "10-frame".
_PROBLEMS = re.compile(r"(\d+)\s+(?:[\w-]+\s+)?problems?\b", re.I)
_QUESTIONS = re.compile(r"(\d+)\s+(?:\w+\s+)?questions?", re.I)


def _fit_faults(d: PlanDay) -> list[str]:
    """Pages a plan line already says will not fit one sheet, by the gate's own limits."""
    out = []
    cards = [w.id for w in d.worksheets if not is_page(w.kind)]
    if len(cards) > 1:
        out.append(f"{d.day} plans {len(cards)} cards ({', '.join(cards)}); plan at most one a day")
    for w in d.worksheets:
        if w.kind == "tenFrameWorksheet":
            m = _PROBLEMS.search(w.fills)
            if m and int(m.group(1)) > TEN_FRAME_MAX_PROBLEMS:
                out.append(
                    f"{d.day} page {w.id} plans {m.group(1)} ten-frame problems; one page holds "
                    f"{TEN_FRAME_MAX_PROBLEMS}"
                )
        if w.kind == "readingWorksheet":
            m = _QUESTIONS.search(w.fills)
            if m and int(m.group(1)) > READING_MAX_ANSWER_LINES:
                out.append(
                    f"{d.day} page {w.id} plans {m.group(1)} questions; one page holds about "
                    f"{READING_MAX_ANSWER_LINES} answer lines"
                )
    return out


def plan_faults(plan: WeekPlan, allowed_standards: set[str]) -> list[str]:
    """What must be right in a plan before any day is written from it on its own: every
    standard placed on a day, pages that fit, and the style sheet and callbacks a day writer
    needs. Empty when the plan is ready."""
    out = []
    bad = sorted({s for d in plan.days for s in d.standards if s not in allowed_standards})
    if bad:
        out.append(f"plan uses standards not in the STANDARDS list: {', '.join(bad)}")
    placed = {s for d in plan.days for s in d.standards}
    missing = sorted(allowed_standards - placed)
    if missing:
        out.append(
            f"no day teaches {', '.join(missing)}; every standard in the STANDARDS list goes on "
            "at least one day"
        )
    for d in plan.days:
        out += _fit_faults(d)
    if plan.style is None:
        out.append(
            "the plan has no style sheet: give style (voice, person_and_tense, reading_level, "
            "recurring_phrases, characters)"
        )
    order = {name: k for k, name in enumerate(DAYS)}
    for c in plan.callbacks:
        if c.day not in order or c.refers_to not in order or order[c.refers_to] >= order[c.day]:
            out.append(
                f"callback {c.what!r} must go from a later day back to an earlier one "
                f"(it says {c.day} refers to {c.refers_to})"
            )
    return out


def make_ladder_plan_check(allowed_standards: set[str]) -> Callable[[WeekPlan], str | None]:
    """``plan_faults`` as the ``check`` hook of generate_structured."""

    def check(plan: WeekPlan) -> str | None:
        return "; ".join(plan_faults(plan, allowed_standards)) or None

    return check
