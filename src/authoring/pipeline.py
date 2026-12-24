"""The production week author (M3.3, M3.5-M3.7): plan, then the full WeekDoc, then save.

Two steps, as the quality check proved: (1) plan (narrator, arc, days, worksheet kinds + focus,
chosen from the kind menu); (2) the full WeekDoc with schemas only for the planned kinds. Both go
through ``generate_structured`` (repair keeps the original brief and the author's model and
sampling), step 2 with the completeness gate as its ``check`` hook. The outcome is always an
``AuthorResult``: a validated week and a run record, or a failure with the last errors. Nothing
is swallowed. No migration: the run record is returned and also written as a JSON file next to
the database (``AUTHORING_RUNS_DIR`` overrides).
"""

from __future__ import annotations

import json
import os
import time
import uuid
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from db_utils import get_db_path
from llm import LLMClient, default_client
from llm.errors import CostCapExceeded, LLMError, StructuredOutputError
from llm.ledger import RunBudget, UsageContext
from llm.structured import generate_structured, parse_structured, structured_request
from weekdoc import WeekDoc

from .audit import RESERVE_SHARE, AuditStage, audit_mode
from .context import ModelStudentContext, Tenant
from .day_repair import repair_week, write_week
from .ladder import CannotProceed, FactRepair, Ladder, day_workers, pipeline_mode
from .gate import Problem, completeness_warnings, describe, hard, located_problems
from .page_check import PageReport, check_pages, chromium_measurer, chromium_screenshotter
from .review import review_mode, review_week
from .plan import WeekPlan, make_ladder_plan_check, make_plan_check, picture_fault
from .prompts_builder import build_prompts
from .standards import Standard, UnknownStandardsError, load_standards

MAX_REPAIRS = 4  # per step
MAX_AUDIT_STRUCTURE_REPAIRS = 2  # day repairs after a fact fix broke a page, per round
# Render-and-measure check (page_check.py): "auto" runs it when Playwright and Chromium are
# installed and records "unavailable" otherwise; "off" skips it. Env: AUTHOR_PAGE_CHECK.
PAGE_CHECK_MODES = ("auto", "off")
# How a rejected week is repaired: "day" sends back only the days with problems when every
# problem is on a day (day_repair.py), else the whole week; "week" always sends back the whole
# week. Env: AUTHOR_REPAIR_SCOPE.
REPAIR_SCOPES = ("day", "week")
DEFAULT_MAX_RUN_USD = 1.5  # a week costs about $0.18-0.30; override with AUTHOR_MAX_RUN_USD

SUCCESS = "success"
INVALID_INPUT = "invalid_input"
PLAN_FAILED = "plan_failed"
WEEK_FAILED = "week_failed"
BUDGET_EXCEEDED = "budget_exceeded"
PROVIDER_ERROR = "provider_error"
SAVE_FAILED = "save_failed"


@dataclass
class StepRecord:
    name: str
    ok: bool
    calls: int = 0
    repairs: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    wall_s: float = 0.0
    models: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # what each rejected attempt was told
    finish_reasons: list[str | None] = field(default_factory=list)
    # One entry per call: its scope ("draft", "repair-day-<index into days>", "repair-week"),
    # tokens, cost and seconds. Only the week step has scopes.
    attempts: list[dict] = field(default_factory=list)


@dataclass
class RunRecord:
    run_id: str
    prompt_version: str
    prompt_hash: str
    status: str = ""
    model: str = ""  # the model that wrote the week; the configured author when none did
    standards: list[str] = field(default_factory=list)
    topic: str = ""
    steps: list[StepRecord] = field(default_factory=list)
    started_at: str = ""
    wall_s: float = 0.0
    packet_id: str | None = None
    uncovered_standards: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)  # gate warnings; never fail the week
    page_check: str = ""  # "ran", "unavailable" or "off" (see PAGE_CHECK_MODES)
    repair_scope: str = ""  # "day" or "week" (see REPAIR_SCOPES)
    pipeline: str = ""  # "week" (one call writes the week) or "days" (ladder.py)
    plan_model: str = ""
    fallback: str = ""  # why a "days" run wrote the whole week instead; empty when it did not
    fact_repair: str = ""  # "days" only: "none" (no hook), "ran" or "rejected" (ladder.py)
    ladder_notes: list[str] = field(default_factory=list)  # "days" only: retries and passes
    # Every call of the run, in the order they finished: rung, model, tokens, cached tokens,
    # cost and seconds (see call_entry).
    calls: list[dict] = field(default_factory=list)
    # The fact audit: mode, status, held, rounds, findings with their changes, cost and seconds
    # (audit.py).
    audit: dict[str, Any] = field(default_factory=dict)
    review: str = ""  # page review: "ran", "partial", "failed" or "off" (review.py)
    review_errors: list[str] = field(default_factory=list)
    sheets: list[dict] = field(default_factory=list)  # per printed sheet: label and share filled
    final_errors: list[str] = field(default_factory=list)

    @property
    def repairs(self) -> int:
        return sum(s.repairs for s in self.steps)

    @property
    def cost_usd(self) -> float:
        return round(sum(s.cost_usd for s in self.steps), 6)

    @property
    def prompt_tokens(self) -> int:
        return sum(s.prompt_tokens for s in self.steps)

    @property
    def completion_tokens(self) -> int:
        return sum(s.completion_tokens for s in self.steps)

    @property
    def cached_tokens(self) -> int:
        return sum(c.get("cached_tokens", 0) for c in self.calls)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.update(
            repairs=self.repairs,
            cost_usd=self.cost_usd,
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            cached_tokens=self.cached_tokens,
        )
        return d


@dataclass
class AuthorResult:
    """Success carries the week; failure carries ``errors`` (the last validation errors)."""

    status: str
    run: RunRecord
    week: WeekDoc | None = None
    plan: WeekPlan | None = None
    errors: list[str] = field(default_factory=list)
    packet_id: str | None = None
    saved: bool = False

    @property
    def ok(self) -> bool:
        return self.status == SUCCESS and self.week is not None


def runs_dir() -> Path:
    env = os.environ.get("AUTHORING_RUNS_DIR")
    return Path(env) if env else Path(get_db_path()).resolve().parent / "authoring_runs"


def _step_from_budget(name: str, budget: RunBudget, start: int, wall: float) -> StepRecord:
    calls = budget.calls[start:]
    return StepRecord(
        name=name,
        ok=False,
        calls=len(calls),
        repairs=max(0, len(calls) - 1),
        prompt_tokens=sum(c["prompt_tokens"] for c in calls),
        completion_tokens=sum(c["completion_tokens"] for c in calls),
        cost_usd=round(sum(c["cost_usd"] or 0.0 for c in calls), 6),
        wall_s=round(wall, 2),
        models=sorted({c["model"] for c in calls}),
    )


def repair_scope_mode(value: str | None) -> str:
    """``value``, else AUTHOR_REPAIR_SCOPE, as one of REPAIR_SCOPES; anything else is "day"."""
    mode = (value or os.environ.get("AUTHOR_REPAIR_SCOPE") or "day").strip().lower()
    return mode if mode in REPAIR_SCOPES else "day"


def call_entry(c: dict) -> dict:
    """One call of the run budget as the run record lists it: its rung (where in the run it was
    made), tokens, cached tokens, cost and seconds."""
    return {
        "scope": c["rung"],
        "model": c["model"],
        "prompt_tokens": c["prompt_tokens"],
        "completion_tokens": c["completion_tokens"],
        "cached_tokens": c.get("cached_tokens", 0),
        "cost_usd": c["cost_usd"],
        "wall_s": round(c["latency_s"] or 0.0, 2),
    }


def _attempts(budget: RunBudget, start: int) -> list[dict]:
    """Each call of a step with its scope: the rung its call was labelled with."""
    return [call_entry(c) for c in budget.calls[start:]]


def _writer_model(calls: list[dict], configured: list[str | None]) -> str | None:
    """The model that wrote the week as it stands: the one behind the last call that wrote the
    whole week, else the one that wrote most of its days. Repairs of single days don't count.
    A provider's dated name for a model is given as the id in the config. None: nothing written.
    """
    whole = [c for c in calls if c["rung"] in ("draft", "repair-week")]
    if whole:
        wrote = whole[-1]["model"]
    else:
        days = Counter(c["model"] for c in calls if c["rung"].startswith("day-"))
        if not days:
            return None
        wrote = days.most_common(1)[0][0]
    known = [m for m in configured if m and wrote.startswith(m)]
    return max(known, key=len) if known else wrote


def _ladder_repairs(attempts: list[dict]) -> int:
    """The repairs of a days step: every repair call, and every write of a day (or of the
    week's parts) after its first."""
    seen: set[str] = set()
    repairs = 0
    for a in attempts:
        rung = a["scope"]
        if rung.startswith(("repair", "plan-repair")) or rung in seen:
            repairs += 1
        seen.add(rung)
    return repairs


def author_week(
    tenant: Tenant,
    student_context: ModelStudentContext | dict[str, Any],
    topic: str,
    standards: list[str] | list[Standard],
    *,
    student_id: str | None = None,
    packet_id: str | None = None,
    week_of: str | None = None,
    client: LLMClient | None = None,
    max_repairs: int = MAX_REPAIRS,
    max_cost_usd: float | None = None,
    db_path: str | None = None,
    persist_run: bool = True,
    save: bool = True,
    new_student: bool = True,
    page_check: str | None = None,
    page_measurer: Any = None,
    review: str | None = None,
    review_screenshotter: Any = None,
    repair_scope: str | None = None,
    pipeline: str | None = None,
    fact_repair: FactRepair | None = None,
    audit: str | None = None,
) -> AuthorResult:
    """Author, validate and (given a ``student_id``) save one week. Never raises for model or
    validation failures; those come back as ``AuthorResult(status=..., errors=[...])``.

    ``page_check`` ("auto" or "off", default from AUTHOR_PAGE_CHECK) controls the
    render-and-measure check; ``page_measurer`` replaces Chromium (tests). ``audit`` ("repair",
    "flag" or "off", default from AUTHOR_AUDIT) controls the fact audit (``audit.py``); a week
    with a wrong statement left (``audit_findings.holds_week``) is saved with the status "held";
    part of the spending cap is kept for the audit. ``review`` ("flag" or "off",
    default from AUTHOR_REVIEW) controls the review of the printed pages, whose findings are
    warnings only; ``review_screenshotter`` replaces Chromium's page pictures.
    ``repair_scope`` ("day" or "week", default from AUTHOR_REPAIR_SCOPE) says whether a rejected
    week is repaired day by day where it can, or always as a whole. ``pipeline`` ("week" or
    "days", default from AUTHOR_PIPELINE) says whether one call writes the week or each day is
    written on its own (``ladder.py``); ``fact_repair`` is the days pipeline's fact-repair hook."""
    started = time.monotonic()
    run = RunRecord(
        run_id="run_" + uuid.uuid4().hex[:12],
        prompt_version="",
        prompt_hash="",
        topic=topic.strip(),
        started_at=datetime.now(UTC).isoformat(),
    )

    budget: RunBudget | None = None

    def finish(status: str, **kw: Any) -> AuthorResult:
        run.status = status
        if budget is not None:
            run.calls = [call_entry(c) for c in budget.calls]
            author = client.config("author")
            wrote = _writer_model(budget.calls, [author.model, author.fallback_model])
            run.model = wrote or run.model  # the fallback, when it wrote the week
        run.wall_s = round(time.monotonic() - started, 2)
        result = AuthorResult(status=status, run=run, errors=run.final_errors, **kw)
        if persist_run:
            _write_run(result, packet_id)
        return result

    # ── input ──
    try:
        student = (
            student_context
            if isinstance(student_context, ModelStudentContext)
            else ModelStudentContext.from_profile(student_context)
        )
        if not topic.strip():
            raise ValueError("topic is empty")
        std_list = (
            [s for s in standards if isinstance(s, Standard)]
            if standards and all(isinstance(s, Standard) for s in standards)
            else load_standards([str(s) for s in standards], db_path)
        )
        if not std_list:
            raise ValueError("at least one standard is required")
    except (ValueError, UnknownStandardsError) as exc:
        run.final_errors = [str(exc)]
        return finish(INVALID_INPUT)

    prompts = build_prompts(student, topic, std_list)
    run.prompt_version, run.prompt_hash = prompts.version, prompts.hash
    run.standards = [s.standard_id for s in std_list]
    allowed = set(run.standards)
    client = client or default_client()
    run.model = client.config("author").model
    run.plan_model = client.config("plan").model
    run.pipeline = pipeline_mode(pipeline)
    by_day = run.pipeline == "days"
    budget = RunBudget(
        max_cost_usd
        if max_cost_usd is not None
        else float(os.environ.get("AUTHOR_MAX_RUN_USD") or DEFAULT_MAX_RUN_USD)
    )
    audit_as = audit_mode(audit)
    if audit_as != "off" and budget.limit_usd:  # a much-repaired week must still get its audit
        budget.reserved_usd = budget.limit_usd * RESERVE_SHARE
    usage = UsageContext(family_id=tenant.family_id, student_id=student_id, budget=budget)

    def run_step(name, messages, model_cls, check, write=None, task="author", rungs=None):
        """One step. ``write`` replaces generate_structured; ``rungs`` labels the first call
        and its repairs, and puts each call on the step's ``attempts``."""
        start, t0 = len(budget.calls), time.monotonic()
        try:
            if write is not None:
                res = write()
            else:
                res = generate_structured(
                    task,
                    messages,
                    model_cls,
                    client=client,
                    max_repairs=max_repairs,
                    usage=usage,
                    check=check,
                    rungs=rungs,
                )
        except (LLMError, CannotProceed) as exc:
            step = _step_from_budget(name, budget, start, time.monotonic() - t0)
            if rungs is not None:
                step.attempts = _attempts(budget, start)
            run.steps.append(step)
            if isinstance(exc, CannotProceed):
                step.errors = [str(exc)]
                return None, "cannot_proceed"
            if isinstance(exc, StructuredOutputError):
                failed_raw[:] = [exc.raw]
                step.errors = list(exc.errors)
                run.final_errors = list(exc.errors)
                return None, "validation"
            if isinstance(exc, CostCapExceeded):
                run.final_errors = [str(exc)]
                return None, BUDGET_EXCEEDED
            run.final_errors = [f"{type(exc).__name__}: {exc}"]
            return None, PROVIDER_ERROR
        step = _step_from_budget(name, budget, start, time.monotonic() - t0)
        step.ok = True
        step.errors = list(res.errors)
        step.finish_reasons = [c.finish_reason for c in res.completions]
        if rungs is not None:
            step.attempts = _attempts(budget, start)
        run.steps.append(step)
        return res.parsed, None

    failed_raw: list[str] = []  # the last reply of a step whose repairs ran out

    # ── step 1: plan (the "plan" task) ──
    weak_check = make_plan_check(allowed)
    if by_day:  # every fault a day writer cannot work around goes back to the plan model now
        strong = make_ladder_plan_check(allowed)
        plan_check = lambda p: weak_check(p) or strong(p)  # noqa: E731
    else:
        plan_check = weak_check
    # A plan that lacks only picture pages goes back once. It is kept, and used if nothing better
    # comes back: a plain week beats no week.
    plain: list[WeekPlan] = []

    def check_plan(p: WeekPlan) -> str | None:
        why = plan_check(p)
        if why or plain:
            return why
        if fault := picture_fault(p, student.grade):
            plain.append(p)
        return fault

    plan, fail = run_step(
        "plan",
        prompts.plan_messages(by_day=by_day),
        WeekPlan,
        check_plan,
        task="plan",
        rungs=("plan", "plan-repair"),
    )
    if plan is None and plain:
        plan, run.final_errors = plain[0], []
    if plan is None and by_day and fail == "validation" and failed_raw:
        # The plan never met the day writer's needs, but may still do for the whole week.
        fallback_plan, _why = parse_structured(failed_raw[0], WeekPlan, weak_check)
        if fallback_plan is not None:
            plan, run.fallback, run.final_errors = (
                fallback_plan,
                "the plan kept faults the days cannot work around: " + run.steps[-1].errors[-1],
                [],
            )
            by_day = False
    if plan is None:
        return finish({"validation": PLAN_FAILED}.get(fail, fail))

    measurer = None
    mode = (page_check or os.environ.get("AUTHOR_PAGE_CHECK") or "auto").strip().lower()
    if mode not in PAGE_CHECK_MODES:
        mode = "auto"
    if mode == "auto":
        measurer = page_measurer if page_measurer is not None else chromium_measurer()
    run.page_check = "off" if mode == "off" else ("ran" if measurer else "unavailable")
    last_report: list[PageReport] = []
    only_soft: list[WeekDoc] = []  # the last whole-week draft with nothing but soft problems

    def week_check(candidate: WeekDoc) -> str | None:
        problems = week_problems(candidate)
        if problems and not hard(problems):
            only_soft[:] = [candidate]
        return describe(problems) if problems else None

    def week_problems(candidate: WeekDoc) -> list[Problem]:
        """The same checks as ``week_check``, each problem with the day it is on."""
        problems = located_problems(candidate, allowed_standards=allowed)
        if hard(problems) or measurer is None:
            return problems  # the page check runs on a week the gate already accepts
        report = check_pages(candidate, measurer)
        last_report[:] = [report]
        return problems + report.located

    def hard_problems(candidate: WeekDoc) -> list[Problem]:
        return hard(week_problems(candidate))

    week: WeekDoc | None = None
    run.repair_scope = repair_scope_mode(repair_scope)
    ladder_warnings: list[str] = []
    if by_day:
        ladder = Ladder(
            prompts=prompts,
            student=student,
            plan=plan,
            allowed=allowed,
            client=client,
            usage=usage,
            find_problems=week_problems,
            max_repairs=max_repairs,
            workers=day_workers(),
            fact_repair=fact_repair,
            by_day=run.repair_scope == "day",
        )
        week, fail = run_step("days", None, WeekDoc, None, write=ladder.write, rungs=())
        step = run.steps[-1]
        step.repairs = _ladder_repairs(step.attempts)
        if week is None:  # the step failed: still list every call it made
            step.finish_reasons = [c.finish_reason for c in ladder.completions]
        plan, run.ladder_notes, ladder_warnings = ladder.plan, ladder.notes, ladder.warnings
        run.fact_repair = ladder.fact_repair_status
        if week is None and fail == "cannot_proceed":
            run.fallback = step.errors[-1]
        elif week is None:
            return finish({"validation": WEEK_FAILED}.get(fail, fail), plan=plan)

    # ── step 2: the week in one call (the "week" pipeline, or a "days" run's fallback) ──
    week_msgs = prompts.week_messages(
        json.dumps(plan.model_dump(mode="json"), ensure_ascii=False), plan.kinds(), student
    )
    if week is not None:
        pass  # the days pipeline wrote it
    elif run.repair_scope == "day":
        write = lambda: write_week(  # noqa: E731
            week_msgs,
            plan,
            week_problems,
            client=client,
            usage=usage,
            max_repairs=max_repairs,
        )
    else:
        write = None  # generate_structured: every repair is the whole week
    if week is None:
        week, fail = run_step(
            "week", week_msgs, WeekDoc, week_check, write=write, rungs=("draft", "repair-week")
        )
    if week is None and only_soft:  # repairs ran out over something a warning will do for
        week, run.final_errors, run.steps[-1].ok = only_soft[0], [], True
        week_problems(week)  # the page figures below are this week's
    if week is None:
        return finish({"validation": WEEK_FAILED}.get(fail, fail), plan=plan)

    # ── fact audit: a strong model reads the week; false statements go back to the writer ──
    def repair_structure(broken: WeekDoc) -> WeekDoc | None:
        """The day-scoped repair, for a day a fact fix broke. Never the whole week: that would
        write every audited sentence again."""
        brief = structured_request("author", week_msgs, WeekDoc, client)[0]
        try:
            return repair_week(
                broken,
                None,
                broken.model_dump_json(),
                day_prefix=brief,
                week_msgs=brief,
                plan=plan,
                find_problems=hard_problems,
                client=client,
                usage=usage,
                max_repairs=MAX_AUDIT_STRUCTURE_REPAIRS,
                whole_week=False,
            ).parsed
        except StructuredOutputError:
            return None

    stage = AuditStage(
        audit_as,
        grade="kindergarten" if student.grade == 0 else f"grade {student.grade_label}",
        client=client,
        usage=usage,
        find_problems=hard_problems,
        repair_structure=repair_structure,
        first_name=student.first_name,
    )
    budget.reserved_usd = 0.0
    start, t0 = len(budget.calls), time.monotonic()
    week = stage.run(week)
    step = _step_from_budget("audit", budget, start, time.monotonic() - t0)
    step.ok = stage.status in ("passed", "unresolved")
    step.repairs = 0  # audits and sentence fixes, not rewrites
    step.errors = list(stage.errors)
    step.attempts = _attempts(budget, start)
    if step.calls:
        run.steps.append(step)
    run.audit = {
        **stage.record(),
        "models": step.models,
        "cost_usd": step.cost_usd,
        "wall_s": step.wall_s,
    }
    if stage.rounds:  # the sheets and warnings below are the final week's
        try:
            week_problems(week)
        except Exception as exc:  # it passed before: only the page figures are lost
            run.audit["errors"].append(f"page check after the audit: {type(exc).__name__}: {exc}")

    used = {s for d in week.days for s in d.standards} | {c.standard_id for c in week.prep_checks}
    run.uncovered_standards = sorted(allowed - used)
    run.warnings = stage.warnings() + ladder_warnings + completeness_warnings(week)
    if last_report:
        run.warnings += last_report[0].warnings
        run.sheets = last_report[0].sheets

    # ── page review: flags on the run record, never a failure ──
    rmode = review_mode(review or os.environ.get("AUTHOR_REVIEW"))
    if rmode == "off":
        run.review = "off"
    else:
        shooter = review_screenshotter or chromium_screenshotter()
        start, t0 = len(budget.calls), time.monotonic()
        outcome = review_week(
            week,
            grade=student.grade_label,
            client=client,
            usage=usage,
            screenshotter=shooter,
        )
        run.review, run.review_errors = outcome.status, outcome.errors
        run.warnings += outcome.flags
        step = _step_from_budget("review", budget, start, time.monotonic() - t0)
        step.ok = outcome.status == "ran"
        step.repairs = 0  # one call per day by design, not repairs
        step.errors = list(outcome.errors)
        if step.calls:
            run.steps.append(step)

    # ── save ──
    saved = False
    if save and student_id:
        import week_store
        from packet_store import HELD_STATUS, READY_STATUS

        run.packet_id = packet_id or "pk_" + uuid.uuid4().hex[:12]
        try:
            week_store.save_week(
                student_id,
                run.packet_id,
                week,
                grade_level=student.grade,
                week_of=week_of or date.today().isoformat(),
                family_id=tenant.family_id,
                status=HELD_STATUS if stage.held else READY_STATUS,
                new_student=new_student,
            )
            saved = True
        except week_store.StudentGone:  # removed meanwhile: keep nothing, not even the run record
            persist_run = False
            return finish(SAVE_FAILED, plan=plan, packet_id=run.packet_id)
        except Exception as exc:  # reported, not swallowed: the week is still in the result
            run.final_errors = [f"save failed: {type(exc).__name__}: {exc}"]
            return finish(SAVE_FAILED, week=week, plan=plan, packet_id=run.packet_id)
    return finish(SUCCESS, week=week, plan=plan, packet_id=run.packet_id, saved=saved)


def _write_run(result: AuthorResult, packet_id: str | None) -> None:
    """Best effort: a run-record write failure must not lose a good week. A failed run is named
    after the packet id it was given, so erasing the child finds it (``erasure.py``)."""
    try:
        folder = runs_dir()
        folder.mkdir(parents=True, exist_ok=True)
        name = result.run.packet_id or packet_id or result.run.run_id
        (folder / f"{name}.json").write_text(
            json.dumps(result.run.to_dict(), indent=1, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        pass
