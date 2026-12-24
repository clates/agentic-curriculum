"""Day-scoped repair of a written week (``AUTHOR_REPAIR_SCOPE=day``, the default).

The week step writes the whole week in one call. When the gate or the page check rejects it,
a whole-week repair resends the brief and the entire previous week and gets the entire week
back, so a problem on Friday makes the model rewrite Monday to Thursday too. Here, when every
problem is on one day or another, each such day is repaired alone:

- The call keeps the original messages unchanged as its prefix (so a provider can reuse their
  cache) and adds one message: the plan for that day, the story and watch facts, a short
  outline of the other days, the day's unit as written now, and that day's problems.
- The model returns only that day's unit (``DayUnit``), which is validated on its own, then
  swapped into the week. The whole week is checked again, because a fix to one day can break
  something across days.

A week-level problem, a draft that is not a valid WeekDoc, a day whose repairs ran out, or more
failing days than repairs left goes to the whole-week repair (``full_repair_messages``). Each
call counts against the step's repair limit, and every call goes through the run budget.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from llm import LLMClient
from llm.ledger import UsageContext
from llm.structured import (
    StructuredResult,
    exhausted,
    full_repair_messages,
    parse_structured,
    response_format_for,
    structured_request,
)
from weekdoc import WeekDoc
from weekdoc.models import Day, GuideDay, PrepCheck

from .gate import Problem, describe
from .plan import WeekPlan

MAX_DAY_ATTEMPTS = 2  # repairs of one day before the week goes to a whole-week repair


class DayUnit(BaseModel):
    """What one day of a week is, for a repair: the day, its teacher-guide day and the prep
    checks on it."""

    model_config = ConfigDict(extra="forbid")

    day: Day
    guide: GuideDay
    prep_checks: list[PrepCheck] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_day(self) -> "DayUnit":
        name = self.day.day
        if self.guide.day != name:
            raise ValueError(f"guide is for {self.guide.day}, but this unit is {name}")
        wrong = [c.id for c in self.prep_checks if c.day != name]
        if wrong:
            raise ValueError(f"prep checks {', '.join(wrong)} are not on {name}")
        return self


def _guide_index(week: WeekDoc, name: str) -> int | None:
    return next((j for j, g in enumerate(week.teacher_guide.days) if g.day == name), None)


def day_unit(week: WeekDoc, i: int) -> DayUnit:
    """Day ``i`` of ``week`` as a unit. The day must have a teacher-guide day."""
    day = week.days[i]
    gi = _guide_index(week, day.day)
    if gi is None:
        raise LookupError(f"the teacher guide has no {day.day}")
    return DayUnit(
        day=day,
        guide=week.teacher_guide.days[gi],
        prep_checks=[c for c in week.prep_checks if c.day == day.day],
    )


def swap_day(week: WeekDoc, i: int, unit: DayUnit) -> WeekDoc:
    """``week`` with day ``i`` replaced by ``unit``; everything else is kept as it was. The new
    prep checks take the place of the day's old ones. Raises ValidationError when the result is
    not a valid week (an id another day uses, say)."""
    doc = week.model_dump(mode="json")
    name = week.days[i].day
    doc["days"][i] = unit.day.model_dump(mode="json")
    doc["teacher_guide"]["days"][_guide_index(week, name)] = unit.guide.model_dump(mode="json")
    order = {d.day: k for k, d in enumerate(week.days)}
    new = [c.model_dump(mode="json") for c in unit.prep_checks]
    checks: list[dict[str, Any]] = []
    placed = False
    for c in doc["prep_checks"]:
        if not placed and (c["day"] == name or order.get(c["day"], -1) > i):
            checks += new
            placed = True
        if c["day"] != name:
            checks.append(c)
    doc["prep_checks"] = checks if placed else checks + new
    return WeekDoc.model_validate(doc)


def _outline(week: WeekDoc, skip: int) -> str:
    lines = []
    for k, d in enumerate(week.days):
        if k == skip:
            continue
        pages = ", ".join(f"{w.id} ({w.kind})" for w in d.worksheets)
        checks = ", ".join(c.id for c in week.prep_checks if c.day == d.day) or "none"
        lines.append(f"{d.day}: {d.title} | pages {pages} | prep checks {checks}")
    return "\n".join(lines)


def day_repair_messages(
    prefix: list[dict[str, Any]],
    plan: WeekPlan,
    week: WeekDoc,
    i: int,
    problems: list[str],
) -> list[dict[str, Any]]:
    """The original messages, unchanged, and one message asking for day ``i`` alone."""
    name = week.days[i].day
    planned = next((d for d in plan.days if d.day == name), None)
    dumps = lambda x: json.dumps(x, ensure_ascii=False)  # noqa: E731
    unit = day_unit(week, i).model_dump(mode="json")
    ask = (
        f"REPAIR ONE DAY. You wrote the whole week; it was checked and {name} has problems. "
        f"Rewrite {name} alone. The other days are kept exactly as they are.\n\n"
        f"PROBLEMS ON {name.upper()} (fix every one):\n"
        + "\n".join(f"- {p}" for p in problems)
        + f"\n\nYOUR PLAN FOR {name.upper()}:\n"
        + (dumps(planned.model_dump(mode="json")) if planned else "(not in the plan)")
        + f"\nARC: {plan.arc}\nSTORY FACTS (keep exactly these values): "
        + dumps([f.model_dump(mode="json") for f in plan.story_facts])
        + "\nWATCH FACTS (never write the wrong version): "
        + dumps([f.model_dump(mode="json") for f in plan.watch_facts])
        + "\n\nTHE OTHER DAYS (an outline for continuity; do not rewrite them):\n"
        + _outline(week, i)
        + f"\n\n{name.upper()} AS WRITTEN NOW (its day, its teacher_guide day and its prep "
        "checks):\n"
        + dumps(unit)
        + '\n\nReply with ONE JSON object with exactly the keys "day" (a Day), "guide" (a '
        'GuideDay) and "prep_checks" (a list of PrepCheck), as in the schema, for '
        f"{name} only. Keep its worksheet ids and everything that was already correct. Ids must "
        "not repeat ids the other days use."
    )
    return [*prefix, {"role": "user", "content": ask}]


def write_week(
    messages: list[dict[str, Any]],
    plan: WeekPlan,
    find_problems: Callable[[WeekDoc], list[Problem]],
    *,
    client: LLMClient,
    usage: UsageContext | None,
    max_repairs: int,
    scopes: list[str],
) -> StructuredResult[WeekDoc]:
    """Write the week and repair it day by day where it can. ``scopes`` gets one label per
    call made, in order: "draft", "repair-day-<index into days>" or "repair-week". Raises
    StructuredOutputError when the repairs run out, and whatever the client raises (the run
    budget's CostCapExceeded among them)."""
    task = "author"
    cfg = client.config(task)
    msgs, week_format = structured_request(task, messages, WeekDoc, client)
    unit_format = response_format_for(task, DayUnit, client)

    def call(label: str, request: list[dict[str, Any]], fmt: dict[str, Any], first=False):
        if first:
            comp = client.complete(task, request, response_format=fmt, usage=usage)
        else:
            comp = client.complete(
                "repair",
                request,
                config_task=task,  # same model and sampling as the author call it repairs
                response_format=fmt,
                usage=usage,
                max_tokens=cfg.max_tokens,
            )
        scopes.append(label)
        completions.append(comp)
        return comp

    completions: list = []
    comp = call("draft", msgs, week_format, first=True)
    week, error = parse_structured(comp.text, WeekDoc)
    previous = comp.text  # what a whole-week repair shows as the model's previous output
    errors: list[str] = []
    tries: Counter[int] = Counter()
    notes: dict[int, list[str]] = {}  # why a day's last reply was rejected
    while True:
        located: list[Problem] = []
        if week is not None:
            located = find_problems(week)
            if not located:
                return StructuredResult(parsed=week, completions=completions, errors=errors)
            error = f"incomplete: {describe(located)}"
        errors.append(error or "unknown")
        left = max_repairs - (len(completions) - 1)
        if left <= 0:
            raise exhausted(task, WeekDoc, completions, errors)
        days = sorted({p.scope for p in located if p.scope is not None})
        scoped = (
            week is not None
            and all(p.scope is not None for p in located)
            and len(days) <= left
            and all(tries[i] < MAX_DAY_ATTEMPTS for i in days)
            and all(_guide_index(week, week.days[i].day) is not None for i in days)
        )
        if scoped:
            for i in days:
                tries[i] += 1
                mine = [p.text for p in located if p.scope == i] + notes.pop(i, [])
                comp = call(
                    f"repair-day-{i}",
                    day_repair_messages(msgs, plan, week, i, mine),
                    unit_format,
                )
                unit, why = parse_structured(comp.text, DayUnit)
                if unit is not None and unit.day.day != week.days[i].day:
                    unit, why = None, f"the reply is for {unit.day.day}, not {week.days[i].day}"
                if unit is not None:
                    try:
                        week = swap_day(week, i, unit)
                    except ValidationError as exc:
                        why = "the week is not valid with it: " + "; ".join(
                            e["msg"] for e in exc.errors()
                        )
                if why:
                    errors.append(f"repair-day-{i}: {why}")
                    notes[i] = [f"Your last reply for this day was rejected: {why}"]
            previous = json.dumps(week.model_dump(mode="json"), ensure_ascii=False)
            continue
        cut_off = scopes[-1] in ("draft", "repair-week") and comp.finish_reason == "length"
        comp = call(
            "repair-week",
            full_repair_messages(msgs, previous, error or "unknown", cut_off),
            week_format,
        )
        week, error = parse_structured(comp.text, WeekDoc)
        previous = comp.text
