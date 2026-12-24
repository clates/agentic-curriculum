"""Coarse to fine: write a week one day at a time (``AUTHOR_PIPELINE=days``).

The ladder, from the coarsest change to the finest:

1. **Plan** (the ``plan`` task, Sol by default), checked by ``plan_faults`` before any day is
   written. A fault goes back to the plan model first.
2. **Days**, side by side: one author call per day. Every call's messages share one identical
   opening (system, brief, plan with its style sheet, schemas) and differ only in a last short
   message naming the day, so a provider that caches prompts serves the opening from its cache.
   Each reply is a ``DayUnit``, checked on its own against its plan; a day that fails is
   written again alone. One more small call, beside the days, writes the week's own parts
   (title, guide summary); the rest of the week (materials, guide meta and arc) comes from the
   plan and the days by code.
3. **Repairs**, coarsest first, each pass finished before the next starts:
   (a) plan repair: a fault of the plan found in the written week (a standard no day teaches)
       goes to the plan model, and only the days whose plan changed are written again;
   (b) structural repair: gate and page-check problems, day by day (``repair_week``); a
       problem of the whole week that one or more days can fix goes to those days;
   (c) fact repair: a hook (``FactRepair``) that runs only on a structurally clean week.

When the days cannot be written (a day or the week's parts keep failing, the plan stays
faulty, the days do not make a valid week), ``CannotProceed`` says why and the pipeline
writes the whole week in one call instead.
"""

from __future__ import annotations

import json
import os
import threading
from concurrent.futures import FIRST_EXCEPTION, CancelledError, ThreadPoolExecutor, wait
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from llm import LLMClient
from llm.config import structured_mode
from llm.errors import CostCapExceeded, LLMError
from llm.ledger import UsageContext
from llm.structured import (
    StructuredResult,
    full_repair_messages,
    parse_structured,
    response_format_for,
    structured_request,
)
from llm.types import Completion
from weekdoc import WeekDoc
from weekdoc.models import GuideSummary

from .context import ModelStudentContext
from .day_repair import MAX_DAY_ATTEMPTS, DayUnit, repair_week
from .gate import DAYS, Problem, hard
from .plan import PlanDay, WeekPlan, plan_faults
from .prompts_builder import Prompts, day_ask, week_parts_ask

PIPELINES = ("week", "days")
DEFAULT_WORKERS = 6  # five days and the week's parts at once; env AUTHOR_DAY_WORKERS
PREP_CHECKS_PER_DAY = 2


def pipeline_mode(value: str | None) -> str:
    """``value``, else AUTHOR_PIPELINE, as one of PIPELINES; anything else is "week"."""
    mode = (value or os.environ.get("AUTHOR_PIPELINE") or "week").strip().lower()
    return mode if mode in PIPELINES else "week"


def day_workers() -> int:
    try:
        return max(1, int(os.environ.get("AUTHOR_DAY_WORKERS") or DEFAULT_WORKERS))
    except ValueError:
        return DEFAULT_WORKERS


class CannotProceed(Exception):
    """The days cannot be written; the pipeline falls back to writing the whole week."""


class WeekParts(BaseModel):
    """What the one week-level call writes. Everything else of the week is code."""

    model_config = ConfigDict(extra="forbid")

    title: str
    packet_title: str
    theme: str
    subject: str
    guide_title: str
    picture: str | None = None  # the week's topic, from PICTURES
    summary: GuideSummary


class FactRepair(Protocol):
    """Rung (c), to come with the fact bank: given a structurally clean week, return it with
    wrong facts replaced. It is called only when the gate and the page check pass, and its
    week is kept only when they still pass."""

    def __call__(
        self, week: WeekDoc, plan: WeekPlan, *, client: LLMClient, usage: UsageContext
    ) -> WeekDoc: ...


def labelled(usage: UsageContext | None, rung: str) -> UsageContext:
    return replace(usage or UsageContext(), rung=rung)


# ── checking one day against its plan ──


def unit_faults(unit: DayUnit, planned: PlanDay, allowed: set[str]) -> list[str]:
    """Why a day's reply cannot go into the week: another day, other pages than planned,
    standards from outside the list. Empty when it fits."""
    out = []
    if unit.day.day != planned.day:
        return [f"the reply is for {unit.day.day}, not {planned.day}"]
    want = [(w.id, w.kind) for w in planned.worksheets]
    got = [(w.id, w.kind) for w in unit.day.worksheets]
    if got != want:
        out.append(
            "the pages must be exactly the planned ids and kinds, in order: "
            + ", ".join(f"{i} ({k})" for i, k in want)
        )
    bad = sorted({s for s in unit.day.standards if s not in allowed})
    bad += sorted({c.standard_id for c in unit.prep_checks if c.standard_id not in allowed})
    if bad:
        out.append(f"standards not in the STANDARDS list: {', '.join(sorted(set(bad)))}")
    return out


# ── assembling the week ──


def _key(item: str) -> str:
    return " ".join(item.casefold().split())


def assemble(
    plan: WeekPlan, units: dict[str, DayUnit], parts: WeekParts, grade_label: str
) -> WeekDoc:
    """The week from its days and parts. Code, not a model, joins them:

    - a thing two or more days gather moves to the week's ``materials`` and off those days;
      a thing one day needs stays on that day's list;
    - a prep-check id another day already used gets the day's prefix;
    - narrator, arc and the guide's arc are the plan's; the guide's meta names the child, the
      grade and the subjects.

    Raises ValidationError when the result is not a valid week."""
    ordered = [units[d.day] for d in plan.days]
    seen_on: dict[str, set[str]] = {}
    first: dict[str, str] = {}
    for u in ordered:
        for m in u.day.materials:
            seen_on.setdefault(_key(m), set()).add(u.day.day)
            first.setdefault(_key(m), m)
    shared = [k for k in first if len(seen_on[k]) > 1]
    days, guide_days, checks, ids = [], [], [], set()
    for u in ordered:
        day = u.day.model_dump(mode="json")
        day["materials"] = [m for m in u.day.materials if _key(m) not in shared]
        days.append(day)
        guide_days.append(u.guide.model_dump(mode="json"))
        for c in u.prep_checks:
            check = c.model_dump(mode="json")
            if check["id"] in ids:
                check["id"] = f"{u.day.day[:3].lower()}-{check['id']}"[:64]
            ids.add(check["id"])
            checks.append(check)
    doc: dict[str, Any] = {
        "schema_version": 1,
        "title": parts.title,
        "packet_title": parts.packet_title,
        "theme": parts.theme,
        "subject": parts.subject,
        "grade_band": grade_label,
        "narrator": plan.narrator,
        "arc": plan.arc,
        "picture": (parts.picture or "").strip()[:60] or None,
        "materials": [first[k] for k in shared],
        "days": days,
        "prep_checks": checks,
        "teacher_guide": {
            "title": parts.guide_title,
            "meta": [
                ["Child", "{{student_name}}"],
                ["Grade", grade_label],
                ["Subjects", parts.subject],
            ],
            "arc": plan.arc,
            "days": guide_days,
            "summary": parts.summary.model_dump(mode="json"),
        },
    }
    return WeekDoc.model_validate(doc)


def spread_week_problems(find: Callable[[WeekDoc], list[Problem]]):
    """``find`` with the cross-day problems a day can fix sent to the days involved: too few
    prep checks in all goes to each day with fewer than two."""

    def located(week: WeekDoc) -> list[Problem]:
        out = []
        for p in find(week):
            if p.scope is None and p.text.startswith("only ") and "prep checks" in p.text:
                count = {d.day: 0 for d in week.days}
                for c in week.prep_checks:
                    count[c.day] = count.get(c.day, 0) + 1
                short = [i for i, d in enumerate(week.days) if count[d.day] < PREP_CHECKS_PER_DAY]
                if short:
                    for i in short:
                        name = week.days[i].day
                        out.append(
                            Problem(
                                f"{p.text}: {name} has {count[name]}; write "
                                f"{PREP_CHECKS_PER_DAY} prep checks for {name}",
                                i,
                            )
                        )
                    continue
            out.append(p)
        return out

    return located


# ── the ladder ──


@dataclass
class Ladder:
    """One day-by-day week. ``write`` returns a checked week or raises: CannotProceed (fall
    back to the whole week), StructuredOutputError (repairs ran out) or whatever the client
    raises (the run budget's CostCapExceeded among them)."""

    prompts: Prompts
    student: ModelStudentContext
    plan: WeekPlan
    allowed: set[str]
    client: LLMClient
    usage: UsageContext
    find_problems: Callable[[WeekDoc], list[Problem]]
    max_repairs: int
    workers: int = DEFAULT_WORKERS
    max_day_attempts: int = MAX_DAY_ATTEMPTS
    fact_repair: FactRepair | None = None
    by_day: bool = True  # False: structural repairs are whole-week (AUTHOR_REPAIR_SCOPE=week)
    notes: list[str] = field(default_factory=list)  # what happened, for the run record
    warnings: list[str] = field(default_factory=list)  # for the run record's warnings
    completions: list[Completion] = field(default_factory=list)  # every write, in finish order
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    fact_repair_status: str = "none"  # "none" (no hook), "ran" or "rejected"
    repairs_used: int = 0

    # the shared opening of every day's call
    def _prefix(self) -> list[dict[str, Any]]:
        plan_json = json.dumps(self.plan.model_dump(mode="json"), ensure_ascii=False)
        msgs = self.prompts.day_messages(plan_json, self.plan.kinds(), self.student)
        prefix, _fmt = structured_request("author", msgs, DayUnit, self.client)
        return prefix

    def _week_msgs(self) -> list[dict[str, Any]]:
        plan_json = json.dumps(self.plan.model_dump(mode="json"), ensure_ascii=False)
        msgs = self.prompts.week_messages(plan_json, self.plan.kinds(), self.student)
        return structured_request("author", msgs, WeekDoc, self.client)[0]

    def _call(self, rung: str, messages, fmt) -> Completion:
        comp = self.client.complete(
            "author", messages, response_format=fmt, usage=labelled(self.usage, rung)
        )
        with self._lock:
            self.completions.append(comp)
        return comp

    def write_day(self, prefix: list[dict[str, Any]], name: str, rung: str) -> DayUnit:
        """One day, written again alone (with why) until it fits its plan."""
        planned = next(d for d in self.plan.days if d.day == name)
        fmt = response_format_for("author", DayUnit, self.client)
        note = None
        for _ in range(1 + self.max_day_attempts):
            comp = self._call(rung, [*prefix, day_ask(name, note)], fmt)
            unit, why = parse_structured(comp.text, DayUnit)
            if unit is not None:
                faults = unit_faults(unit, planned, self.allowed)
                if not faults:
                    return unit
                why = "; ".join(faults)
            note = why
            self.notes.append(f"{rung}: {why}")
        raise CannotProceed(
            f"{name} did not come back valid after {1 + self.max_day_attempts} tries"
        )

    def write_parts(self, prefix: list[dict[str, Any]]) -> WeekParts:
        hint = None
        if structured_mode(self.client.config("author").model, self.client._env) == "json_object":
            hint = json.dumps(WeekParts.model_json_schema())
        fmt = response_format_for("author", WeekParts, self.client)
        for _ in range(1 + self.max_day_attempts):
            comp = self._call("week-parts", [*prefix, week_parts_ask(hint)], fmt)
            parts, why = parse_structured(comp.text, WeekParts)
            if parts is not None:
                return parts
            self.notes.append(f"week-parts: {why}")
        raise CannotProceed("the week's parts did not come back valid")

    def write_days(
        self, names: list[str], *, with_parts: bool
    ) -> tuple[dict[str, DayUnit], WeekParts | None]:
        """``names`` written side by side (and the week's parts beside them); each call's
        rung is "day-<index into days>" or "week-parts"."""
        prefix = self._prefix()
        index = {d.day: i for i, d in enumerate(self.plan.days)}
        stop = threading.Event()

        def unless_stopped(write: Callable[..., Any], *args: Any) -> Any:
            """The worker that fails says so itself, so it cannot take up the next queued day
            before the thread waiting here has woken to cancel it."""
            if stop.is_set():
                raise CancelledError
            try:
                return write(*args)
            except BaseException:
                stop.set()
                raise

        pool = ThreadPoolExecutor(max_workers=self.workers)
        try:
            futures = {
                n: pool.submit(unless_stopped, self.write_day, prefix, n, f"day-{index[n]}")
                for n in names
            }
            parts_f = pool.submit(unless_stopped, self.write_parts, prefix) if with_parts else None
            every = [*futures.values(), *([parts_f] if parts_f else [])]
            wait(every, return_when=FIRST_EXCEPTION)
        finally:
            # After a failure the days still queued are cancelled; the calls already running
            # finish, so none is still spending once this returns.
            pool.shutdown(wait=True, cancel_futures=True)
        errors = [f.exception() for f in every if not f.cancelled()]
        failed = [e for e in errors if e and not isinstance(e, CancelledError)]
        # A budget or provider error wins over a day that could not be written.
        for exc in sorted(failed, key=lambda e: isinstance(e, CannotProceed)):
            raise exc
        return {n: f.result() for n, f in futures.items()}, (parts_f.result() if parts_f else None)

    # (a) plan repair
    def plan_pass(self, week: WeekDoc, units: dict[str, DayUnit], parts: WeekParts) -> WeekDoc:
        """A standard no written day teaches is a fault of the plan: the day it was put on
        did not take it. The plan model revises the plan, and the days whose plan changed (and
        the days now carrying the standard) are written again. Once per run.

        When the revision or the rewrite fails (a provider error, a reply that is not a valid
        plan, a day that cannot be written again), the written week is kept and the standard
        stays uncovered, as in the week pipeline. A budget stop still ends the run."""
        used = {s for d in week.days for s in d.standards}
        uncovered = sorted(self.allowed - used)
        if not uncovered or self.repairs_used >= self.max_repairs:
            return week
        where = {s: [d.day for d in self.plan.days if s in d.standards] for s in uncovered}
        old_plan = self.plan
        old = {d.day: d.model_dump(mode="json") for d in old_plan.days}

        def keep(why: str) -> WeekDoc:
            self.plan = old_plan
            self.notes.append(f"plan pass: kept the written week ({why})")
            self.warnings.append(
                f"no day teaches {', '.join(uncovered)}; the plan repair did not succeed ({why})"
            )
            return week

        try:
            revised = self._revise_plan(
                "the days written from this plan do not teach "
                + "; ".join(
                    f"{s} (planned on {', '.join(days) or 'no day'})" for s, days in where.items()
                )
                + ". Revise the plan so a day clearly teaches each one: put it in that day's "
                "standards and in a page's focus. Change only what that needs"
            )
        except CostCapExceeded:
            raise
        except LLMError as exc:
            return keep(f"{type(exc).__name__}: {exc}")
        if revised is None:
            return keep("the revised plan was not valid")
        self.plan = revised
        changed = {d.day for d in revised.days if d.model_dump(mode="json") != old.get(d.day)}
        carrying = {d.day for d in revised.days if set(d.standards) & set(uncovered)}
        names = [d.day for d in revised.days if d.day in changed | carrying]
        self.notes.append(f"plan pass: wrote {', '.join(names)} again for {', '.join(uncovered)}")
        try:
            fresh, _ = self.write_days(names, with_parts=False)
            return assemble(self.plan, {**units, **fresh}, parts, self.student.grade_label)
        except CostCapExceeded:
            raise
        except (LLMError, CannotProceed, ValidationError) as exc:
            return keep(f"the days could not be written again: {exc}")

    def _revise_plan(self, fault: str) -> WeekPlan | None:
        """One plan-repair call: the plan model sees the plan brief, its plan and the fault."""
        self.repairs_used += 1
        msgs, fmt = structured_request(
            "plan", self.prompts.plan_messages(by_day=True), WeekPlan, self.client
        )
        previous = json.dumps(self.plan.model_dump(mode="json"), ensure_ascii=False)
        comp = self.client.complete(
            "repair",
            full_repair_messages(msgs, previous, f"incomplete: {fault}", False),
            config_task="plan",
            response_format=fmt,
            usage=labelled(self.usage, "plan-repair"),
        )
        with self._lock:
            self.completions.append(comp)
        plan, why = parse_structured(comp.text, WeekPlan)
        if plan is not None:
            faults = plan_faults(plan, self.allowed)
            if [d.day for d in plan.days] != DAYS or faults:
                why = "; ".join(faults) or "days out of order"
                plan = None
        if plan is None:
            self.notes.append(f"plan-repair rejected: {why}")
        return plan

    def write(self) -> StructuredResult[WeekDoc]:
        names = [d.day for d in self.plan.days]
        units, parts = self.write_days(names, with_parts=True)
        assert parts is not None
        try:
            week = assemble(self.plan, units, parts, self.student.grade_label)
        except ValidationError as exc:
            raise CannotProceed(
                f"the days do not make a valid week: {exc.errors()[0]['msg']}"
            ) from exc
        # (a) plan, then (b) structure, then (c) facts
        week = self.plan_pass(week, units, parts)
        res = repair_week(
            week,
            None,
            json.dumps(week.model_dump(mode="json"), ensure_ascii=False),
            day_prefix=self._prefix(),
            week_msgs=self._week_msgs(),
            plan=self.plan,
            find_problems=spread_week_problems(self.find_problems),
            client=self.client,
            usage=self.usage,
            max_repairs=self.max_repairs - self.repairs_used,
            unit_schema_in_prefix=True,
            max_day_attempts=self.max_day_attempts,
            workers=self.workers,
            by_day=self.by_day,
        )
        week = res.parsed
        if self.fact_repair is None:
            self.fact_repair_status = "none"
        else:
            fixed = self.fact_repair(
                week, self.plan, client=self.client, usage=labelled(self.usage, "fact-repair")
            )
            if hard(self.find_problems(fixed)):
                self.fact_repair_status = "rejected"  # it broke the structure: keep the week
            else:
                week, self.fact_repair_status = fixed, "ran"
        return StructuredResult(
            parsed=week, completions=[*self.completions, *res.completions], errors=res.errors
        )
