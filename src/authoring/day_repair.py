"""Day-scoped repair of a written week (``AUTHOR_REPAIR_SCOPE=day``, the default).

``write_week`` writes the whole week in one call, then ``repair_week`` repairs it; the
day-by-day pipeline (``ladder.py``) calls ``repair_week`` on the week it assembled, with the
days' shared opening as the prefix. When the gate or the page check rejects a week,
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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from llm import LLMClient
from llm.config import structured_mode
from llm.errors import LLMError
from llm.ledger import UsageContext
from llm.structured import (
    StructuredResult,
    exhausted,
    full_repair_messages,
    parse_structured,
    response_format_for,
    structured_request,
)
from llm.types import Completion, Usage
from weekdoc import WeekDoc
from weekdoc.models import Day, GuideDay, PrepCheck

from .gate import Problem, describe, hard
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
    schema_hint: str | None = None,
) -> list[dict[str, Any]]:
    """The messages the day was written from (``prefix``, unchanged: the whole-week brief or the
    shared per-day brief) and one message asking for day ``i`` alone. ``schema_hint`` is the
    DayUnit schema, for a model in json_object mode whose prefix does not carry it."""
    name = week.days[i].day
    planned = next((d for d in plan.days if d.day == name), None)
    dumps = lambda x: json.dumps(x, ensure_ascii=False)  # noqa: E731
    unit = day_unit(week, i).model_dump(mode="json")
    ask = (
        f"REPAIR ONE DAY. The week was written and checked, and {name} has problems. "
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
        + (f"\n\nThe reply matches this JSON Schema:\n{schema_hint}" if schema_hint else "")
    )
    return [*prefix, {"role": "user", "content": ask}]


def _labelled(usage: UsageContext | None, rung: str) -> UsageContext:
    return replace(usage or UsageContext(), rung=rung)


def _repair(
    week: WeekDoc | None,
    error: str | None,
    previous: str,
    *,
    day_prefix: list[dict[str, Any]],
    week_msgs: list[dict[str, Any]],
    plan: WeekPlan,
    find_problems: Callable[[WeekDoc], list[Problem]],
    client: LLMClient,
    usage: UsageContext | None,
    max_repairs: int,
    completions: list[Completion],
    cut_off: bool = False,
    unit_schema_in_prefix: bool = False,
    max_day_attempts: int = MAX_DAY_ATTEMPTS,
    workers: int = 1,
    by_day: bool = True,
    whole_week: bool = True,
    keep: list[WeekDoc],
) -> StructuredResult[WeekDoc]:
    """Repair a week that exists (or a draft that did not parse: ``week`` None and ``error``),
    day by day where it can, else as a whole. Every call's ``rung`` on the run budget is
    "repair-day-<index into days>" or "repair-week".

    ``day_prefix`` starts each day repair (the brief the day was written from); ``week_msgs``
    starts a whole-week repair, with ``previous`` (the last whole week as text) as the model's
    earlier answer. ``completions`` are earlier calls that count toward the error report but
    not toward ``max_repairs``. ``workers`` > 1 asks for the failing days side by side; they
    are swapped in one at a time, in day order. ``by_day`` False makes every repair a
    whole-week one (``AUTHOR_REPAIR_SCOPE=week``); ``whole_week`` False never makes one, and
    gives up where one would be needed. Raises StructuredOutputError when the repairs run out, and whatever the client raises (the run budget's CostCapExceeded among them).
    """
    task = "author"
    week_format = response_format_for(task, WeekDoc, client)
    unit_format = response_format_for(task, DayUnit, client)
    hint = None
    if (
        structured_mode(client.config(task).model, client._env) == "json_object"
        and not unit_schema_in_prefix
    ):
        hint = json.dumps(DayUnit.model_json_schema())
    calls = completions
    made = 0  # repair calls made here
    errors: list[str] = []
    tries: Counter[int] = Counter()
    notes: dict[int, list[str]] = {}  # why a day's last reply was rejected

    def call(rung: str, request: list[dict[str, Any]], fmt: dict[str, Any]) -> Completion:
        """One repair call. Safe in a worker thread: the caller does the counting."""
        return client.complete(
            "repair",
            request,
            config_task=task,  # same model and sampling as the author call it repairs
            response_format=fmt,
            usage=_labelled(usage, rung),
        )

    def counted(comp: Completion) -> Completion:
        nonlocal made
        made += 1
        calls.append(comp)
        return comp

    while True:
        located: list[Problem] = []
        if week is not None:
            located = find_problems(week)
            if not located:
                return StructuredResult(parsed=week, completions=calls, errors=errors)
            if not hard(located):
                keep[:] = [week]  # good enough to hand over if nothing better comes
            error = f"incomplete: {describe(located)}"
        errors.append(error or "unknown")
        left = max_repairs - made
        only_soft = week is not None and not hard(located)
        if only_soft and left <= 0:
            return StructuredResult(parsed=week, completions=calls, errors=errors)
        if left <= 0:
            raise exhausted(task, WeekDoc, calls or [_EMPTY], errors)
        days = sorted({p.scope for p in located if p.scope is not None})
        scoped = (
            by_day
            and week is not None
            and all(p.scope is not None for p in located)
            and len(days) <= left
            and all(tries[i] < max_day_attempts for i in days)
            and all(_guide_index(week, week.days[i].day) is not None for i in days)
        )
        if scoped:
            requests = {}
            for i in days:
                tries[i] += 1
                mine = [p.text for p in located if p.scope == i] + notes.pop(i, [])
                requests[i] = day_repair_messages(day_prefix, plan, week, i, mine, hint)
            if workers > 1 and len(days) > 1:
                with ThreadPoolExecutor(max_workers=min(workers, len(days))) as pool:
                    futures = {
                        i: pool.submit(call, f"repair-day-{i}", requests[i], unit_format)
                        for i in days
                    }
                    replies = {i: counted(f.result()) for i, f in futures.items()}
            else:
                replies = {
                    i: counted(call(f"repair-day-{i}", requests[i], unit_format)) for i in days
                }
            for i in days:
                unit, why = parse_structured(replies[i].text, DayUnit)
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
            cut_off = False
            continue
        if only_soft and by_day:  # not worth writing the whole week again
            return StructuredResult(parsed=week, completions=calls, errors=errors)
        if not whole_week:
            raise exhausted(task, WeekDoc, calls or [_EMPTY], errors)
        comp = counted(
            call(
                "repair-week",
                full_repair_messages(week_msgs, previous, error or "unknown", cut_off),
                week_format,
            )
        )
        week, error = parse_structured(comp.text, WeekDoc)
        previous = comp.text
        cut_off = comp.finish_reason == "length"


def repair_week(
    week: WeekDoc | None,
    error: str | None,
    previous: str,
    *,
    completions: list[Completion] | None = None,
    **how: Any,
) -> StructuredResult[WeekDoc]:
    """``_repair``, which says what each argument is, without ever losing a week over a soft
    problem (``gate.Problem.soft``): when the repairs run out, or a call fails, the last week
    that had only soft problems left is the result."""
    calls, keep = list(completions or []), []
    try:
        return _repair(week, error, previous, completions=calls, keep=keep, **how)
    except LLMError as exc:
        if not keep:
            raise
        errors = list(getattr(exc, "errors", None) or [str(exc)])
        return StructuredResult(parsed=keep[0], completions=calls, errors=errors)


_EMPTY = Completion(text="", model="", usage=Usage(), latency_s=0.0)


def write_week(
    messages: list[dict[str, Any]],
    plan: WeekPlan,
    find_problems: Callable[[WeekDoc], list[Problem]],
    *,
    client: LLMClient,
    usage: UsageContext | None,
    max_repairs: int,
) -> StructuredResult[WeekDoc]:
    """Write the whole week in one call (rung "draft"), then ``repair_week`` it."""
    task = "author"
    msgs, week_format = structured_request(task, messages, WeekDoc, client)
    comp = client.complete(task, msgs, response_format=week_format, usage=_labelled(usage, "draft"))
    week, error = parse_structured(comp.text, WeekDoc)
    return repair_week(
        week,
        error,
        comp.text,
        day_prefix=msgs,
        week_msgs=msgs,
        plan=plan,
        find_problems=find_problems,
        client=client,
        usage=usage,
        max_repairs=max_repairs,
        completions=[comp],
        cut_off=comp.finish_reason == "length",
    )
