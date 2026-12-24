"""AUTHOR_PIPELINE=days: plan on the plan model, then each day on its own, then repairs from
the coarsest (plan) to the finest (facts). Stubbed models only; no network."""

# ruff: noqa: F811 - the env fixture is imported, then named as a test argument

from __future__ import annotations

import copy
import json
import threading

import pytest

from authoring.day_repair import DayUnit, day_unit
from authoring.gate import located_problems
from authoring.ladder import WeekParts, assemble, pipeline_mode, spread_week_problems
from authoring.plan import WeekPlan, plan_faults
from authoring.pipeline import BUDGET_EXCEEDED, SUCCESS
from llm import Completion, CompletionRequest, LLMClient, Usage
from llm.ledger import RunBudget
from llm.openrouter import parse_usage
from tests.authoring_fixtures import DAYS, STANDARDS, good_plan, good_week, mutate, text
from tests.test_authoring_pipeline import ENV, TENANT, env  # noqa: F401
from tests.test_authoring_pipeline import STUDENT as SECOND_GRADER
from authoring import author_week
from weekdoc import WeekDoc

SOL = "openai/gpt-6.2-sol"
GLM = "z-ai/glm-5.3"
STYLE = {
    "voice": "Nova talks in short, warm sentences and asks the child questions.",
    "person_and_tense": "first person, present tense",
    "reading_level": "short sentences, everyday words",
    "recurring_phrases": ["Hoot hoot, sky watcher!"],
    "characters": [{"name": "Nova", "who": "a night owl who loves weather"}],
}
PARTS = {
    "title": "Weather Week",
    "packet_title": "Weather Week for {{student_name}}",
    "theme": "Weather",
    "subject": "Science",
    "guide_title": "Weather Guide",
    "summary": {
        "heading": "By Friday, your child can",
        "intro": "Most children can:",
        "items": ["Name kinds of weather."],
        "closing": "Mark anything shaky.",
    },
}


# The days written here match good_week, which has no picture page: fine for an older child.
STUDENT = {**SECOND_GRADER, "grade": 6}


def ladder_plan(**changes) -> dict:
    plan = good_plan()
    for d in plan["days"]:
        d["worksheets"][1].update(kind="twoOperandWorksheet", pictures=[])
    plan["days"][2]["worksheets"].append(
        {
            "id": "wed-3",
            "kind": "matchingWorksheet",
            "focus": "match weather words",
            "responds_by": "circles or marks",
            "fills": "3 rows to match",
        }
    )
    plan["style"] = copy.deepcopy(STYLE)
    plan["callbacks"] = [{"day": "Friday", "refers_to": "Monday", "what": "the first sunny sky"}]
    plan.update(changes)
    return plan


def unit(i: int, week: dict | None = None, edit=None) -> str:
    u = day_unit(WeekDoc.model_validate(week or good_week()), i).model_dump(mode="json")
    if edit:
        edit(u)
    return json.dumps(u)


def kind(request: CompletionRequest) -> tuple[str, str | None]:
    """What a request asks for: ("plan"|"plan-repair"|"day"|"parts"|"repair-day"|"repair-week",
    the day it names)."""
    last = request.messages[-1]["content"]
    if last.startswith("Write ") and " now:" in last:
        return "day", last.split()[1]
    if "belong to no one day" in last:
        return "parts", None
    if last.startswith("REPAIR ONE DAY"):
        return "repair-day", next(d for d in DAYS if f"and {d} has problems" in last)
    if last.startswith("That output was rejected"):
        return ("plan-repair" if request.model == SOL else "repair-week"), None
    if request.model == GLM:
        return "draft", None  # the one-call week
    return "plan", None


class Router:
    """A thread-safe stub provider: ``answer(kind, day, n)`` gives the reply to the n-th
    request (from 1) of that kind and day. Records every request and the most calls in flight.
    ``together`` makes the first writes wait for each other, so that many really overlap however
    busy the machine is."""

    def __init__(self, answer, cost=0.001, cached=0, together=0):
        self.answer, self.cost, self.cached = answer, cost, cached
        self.meet = threading.Barrier(together) if together else None
        self.requests: list[CompletionRequest] = []
        self.seen: dict[tuple, int] = {}
        self.lock = threading.Lock()
        self.in_flight = self.peak = 0

    def complete(self, request: CompletionRequest) -> Completion:
        k = kind(request)
        with self.lock:
            self.requests.append(request)
            self.seen[k] = n = self.seen.get(k, 0) + 1
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
        try:
            if self.meet and k[0] in ("day", "parts") and n == 1:
                self.meet.wait(timeout=30)
            reply = self.answer(k[0], k[1], n)
        finally:
            with self.lock:
                self.in_flight -= 1
        if isinstance(reply, BaseException):
            raise reply
        return Completion(
            text=reply,
            model=request.model,
            usage=Usage(
                prompt_tokens=10,
                completion_tokens=5,
                total_tokens=15,
                cost_usd=self.cost,
                cached_tokens=self.cached,
            ),
            latency_s=0.01,
        )

    def kinds(self) -> list[tuple[str, str | None]]:
        return [kind(r) for r in self.requests]


def standard(kind_, day, n, *, plan=None, days=None, week=None, extra=None):
    """The happy answers, with ``days`` {name: fn(n) -> reply} and ``extra`` overriding."""
    if extra and kind_ in extra:
        return extra[kind_](day, n)
    if kind_ == "plan":
        return text(plan or ladder_plan())
    if kind_ == "parts":
        return json.dumps(PARTS)
    if kind_ in ("day", "repair-day"):
        if days and day in days and kind_ == "day":
            return days[day](n)
        return unit(DAYS.index(day), week)
    if kind_ in ("repair-week", "draft"):
        return text(good_week())
    raise AssertionError(f"unexpected {kind_}")


def go(provider, monkeypatch, *, workers=None, **kw):
    monkeypatch.setenv("AUTHOR_PIPELINE", "days")
    monkeypatch.setenv("AUTHOR_REPAIR_SCOPE", "day")  # conftest pins "week"; days repair by day
    if workers:
        monkeypatch.setenv("AUTHOR_DAY_WORKERS", str(workers))
    client = LLMClient(provider, env=ENV, sleep=lambda _s: None)
    args = dict(student_id="stu_1", client=client, save=False)
    args.update(kw)
    return author_week(TENANT, STUDENT, "Weather", STANDARDS, **args)


def rungs(res) -> list[str]:
    return [c["scope"] for c in res.run.calls]


# ── the switch ──


def test_week_is_the_default_pipeline_and_unknown_values_fall_back_to_it(monkeypatch):
    monkeypatch.delenv("AUTHOR_PIPELINE", raising=False)
    assert pipeline_mode(None) == "week"
    assert pipeline_mode("DAYS") == "days"
    assert pipeline_mode("sideways") == "week"


def test_week_mode_is_unchanged_but_plans_on_the_plan_model(env, monkeypatch):
    from tests.llm_provider_fakes import ScriptedProvider

    monkeypatch.delenv("AUTHOR_PIPELINE", raising=False)
    provider = ScriptedProvider(text(good_plan()), text(good_week()))
    client = LLMClient(provider, env=ENV, sleep=lambda _s: None)
    res = author_week(TENANT, STUDENT, "Weather", STANDARDS, client=client, save=False)
    assert (
        res.ok
        and res.run.pipeline == "week"
        and [s.name for s in res.run.steps]
        == [
            "plan",
            "week",
        ]
    )
    plan_req, week_req = provider.requests
    assert plan_req.model == SOL and plan_req.temperature is None  # Sol takes no temperature
    assert plan_req.response_format["type"] == "json_schema"
    assert "callbacks" not in plan_req.messages[1]["content"]  # no day-writer asks
    assert week_req.model == GLM and res.run.plan_model == SOL
    assert rungs(res) == ["plan", "draft"] and res.run.fallback == ""


# ── writing the days ──


def test_days_share_one_identical_opening_and_differ_only_in_the_last_message(env, monkeypatch):
    provider = Router(lambda k, d, n: standard(k, d, n), cached=8)
    res = go(provider, monkeypatch)
    assert res.status == SUCCESS and res.run.pipeline == "days"
    assert [s.name for s in res.run.steps] == ["plan", "days"]
    writes = [r for r in provider.requests if kind(r)[0] in ("day", "parts")]
    assert len(writes) == 6 and len(provider.requests) == 7
    openings = {json.dumps(r.messages[:-1]) for r in writes}
    assert len(openings) == 1  # byte for byte the same prefix: system, brief, plan, schemas
    opening = writes[0].messages[:-1]
    assert opening[0]["role"] == "system" and '"style"' in opening[1]["content"]
    assert "Hoot hoot, sky watcher!" in opening[1]["content"]  # the style sheet is in it
    asks = sorted(r.messages[-1]["content"].split()[1] for r in writes if kind(r)[0] == "day")
    assert asks == sorted(DAYS)
    assert all(len(r.messages[-1]["content"]) < 2000 for r in writes)
    assert {r.model for r in writes} == {GLM}
    assert sorted(rungs(res)) == sorted(["plan", "week-parts"] + [f"day-{i}" for i in range(5)])
    assert res.run.cached_tokens == 8 * 7 and all("cached_tokens" in c for c in res.run.calls)


def test_days_are_written_side_by_side(env, monkeypatch):
    provider = Router(lambda k, d, n: standard(k, d, n), together=6)
    res = go(provider, monkeypatch)
    assert res.ok and provider.peak == 6


def test_a_day_that_fails_its_own_check_is_written_again_alone(env, monkeypatch):
    def wrong_ids(n):
        if n > 1:
            return unit(1)
        return unit(1, edit=lambda u: u["day"]["worksheets"][0].__setitem__("id", "tue-9"))

    provider = Router(lambda k, d, n: standard(k, d, n, days={"Tuesday": wrong_ids}))
    res = go(provider, monkeypatch)
    assert res.ok
    days = [d for k, d in provider.kinds() if k == "day"]
    assert days.count("Tuesday") == 2 and all(days.count(d) == 1 for d in DAYS if d != "Tuesday")
    again = [r for r in provider.requests if kind(r) == ("day", "Tuesday")][1]
    assert "rejected" in again.messages[-1]["content"] and "tue-1" in again.messages[-1]["content"]
    first = [r for r in provider.requests if kind(r)[0] == "day"][0]
    assert again.messages[:-1] == first.messages[:-1]  # the retry keeps the shared opening
    assert any("day-1" in n for n in res.run.ladder_notes)


def test_a_day_that_is_not_valid_json_is_written_again_alone(env, monkeypatch):
    provider = Router(
        lambda k, d, n: standard(k, d, n, days={"Friday": lambda n: "{" if n == 1 else unit(4)})
    )
    res = go(provider, monkeypatch)
    assert res.ok and rungs(res).count("day-4") == 2 and rungs(res).count("day-0") == 1


# ── the plan rung ──


def test_a_plan_fault_goes_back_to_the_plan_model_before_any_day_is_written(env, monkeypatch):
    no_style = ladder_plan(style=None)
    extra = {
        "plan": lambda d, n: text(no_style),
        "plan-repair": lambda d, n: text(ladder_plan()),
    }
    provider = Router(lambda k, d, n: standard(k, d, n, extra=extra))
    res = go(provider, monkeypatch)
    assert res.ok
    order = [k for k, _ in provider.kinds()]
    assert order[:2] == ["plan", "plan-repair"] and set(order[2:]) == {"day", "parts"}
    repair = provider.requests[1]
    assert repair.model == SOL and "style sheet" in repair.messages[-1]["content"]
    assert rungs(res)[:2] == ["plan", "plan-repair"] and res.run.steps[0].repairs == 1


def test_plan_faults_name_what_a_day_writer_needs():
    plan = WeekPlan.model_validate(ladder_plan())
    assert plan_faults(plan, set(STANDARDS)) == []
    old = WeekPlan.model_validate(good_plan())  # a stored plan from before the style sheet
    assert old.style is None and old.callbacks == []
    assert any("style sheet" in f for f in plan_faults(old, set(STANDARDS)))
    assert any("no day teaches X.Y.1" in f for f in plan_faults(plan, set(STANDARDS) | {"X.Y.1"}))

    def two_cards_and_big_frames(p):
        p["days"][0]["worksheets"] += [
            {
                "id": f"mon-c{i}",
                "kind": "doingCard",
                "focus": "go outside",
                "responds_by": "does off the page",
                "fills": "one task",
            }
            for i in (1, 2)
        ]
        p["days"][1]["worksheets"][1].update(kind="tenFrameWorksheet", fills="6 ten-frame problems")
        p["callbacks"] = [{"day": "Monday", "refers_to": "Friday", "what": "backwards"}]

    bad = ladder_plan()
    two_cards_and_big_frames(bad)
    faults = plan_faults(WeekPlan.model_validate(bad), set(STANDARDS))
    assert any("plans 2 cards" in f for f in faults)
    assert any("6 ten-frame problems" in f for f in faults)
    assert any("from a later day back" in f for f in faults)


def test_a_plan_that_stays_faulty_falls_back_to_the_whole_week(env, monkeypatch):
    faulty = lambda d, n: text(ladder_plan(style=None))  # noqa: E731
    provider = Router(
        lambda k, d, n: standard(k, d, n, extra={"plan": faulty, "plan-repair": faulty})
    )
    res = go(provider, monkeypatch)
    assert res.ok and "plan kept faults" in res.run.fallback
    assert [s.name for s in res.run.steps] == ["plan", "week"]
    assert [k for k, _ in provider.kinds()] == ["plan"] + ["plan-repair"] * 4 + ["draft"]


# ── assembling ──


def test_assembly_joins_the_days_with_code():
    week = good_week()
    for i, d in enumerate(week["days"]):
        d["materials"] = ["a cup", f"thing for {d['day']}"] if i < 2 else [f"thing for {d['day']}"]
    doc = WeekDoc.model_validate(week)
    units = {d.day: day_unit(doc, i) for i, d in enumerate(doc.days)}
    tue = units["Tuesday"].model_dump(mode="json")
    tue["prep_checks"][0]["id"] = "chk-1"  # Monday already uses it
    units["Tuesday"] = DayUnit.model_validate(tue)
    plan = WeekPlan.model_validate(ladder_plan())
    out = assemble(plan, units, WeekParts.model_validate(PARTS), "Grade 2")
    assert [d.day for d in out.days] == DAYS == [g.day for g in out.teacher_guide.days]
    assert out.materials == ["a cup"]  # on two days: gathered once for the week
    assert out.days[0].materials == ["thing for Monday"] and out.days[4].materials == [
        "thing for Friday"
    ]
    ids = [c.id for c in out.prep_checks]
    assert len(ids) == len(set(ids)) == 10 and "tue-chk-1" in ids
    assert out.narrator == plan.narrator and out.arc == out.teacher_guide.arc == plan.arc
    assert out.grade_band == "Grade 2" and ("Grade", "Grade 2") in out.teacher_guide.meta
    assert out.title == "Weather Week" and out.teacher_guide.summary.items == [
        "Name kinds of weather."
    ]
    assert located_problems(out, allowed_standards=set(STANDARDS)) == []


# ── repairs, coarsest first ──


def wrong_sum(day: int):
    def fn(w):
        w["days"][day]["worksheets"][1]["answers"][0]["answer"] = "8"

    return fn


def test_plan_repair_comes_before_structural_repair(env, monkeypatch):
    # Tuesday and Thursday (planned on standard b) come back teaching only a: no day teaches
    # b. Friday also has a wrong sum. The plan pass runs first, then the day repair.
    def only_a(i):
        return lambda n: (
            unit(
                i,
                edit=lambda u: (
                    u["day"].__setitem__("standards", [STANDARDS[0]]),
                    [c.__setitem__("standard_id", STANDARDS[0]) for c in u["prep_checks"]],
                ),
            )
            if n == 1
            else unit(i)
        )

    bad_friday = mutate(wrong_sum(4))
    days = {"Tuesday": only_a(1), "Thursday": only_a(3), "Friday": lambda n: unit(4, bad_friday)}
    extra = {"plan-repair": lambda d, n: text(ladder_plan())}
    provider = Router(lambda k, d, n: standard(k, d, n, days=days, extra=extra))
    res = go(provider, monkeypatch)
    assert res.ok, res.errors
    order = rungs(res)
    pr, first_repair = order.index("plan-repair"), order.index("repair-day-4")
    assert pr < first_repair
    rewritten = order[pr + 1 : first_repair]
    assert sorted(rewritten) == ["day-1", "day-3"]  # only the days carrying the standard
    assert (
        provider.requests[[kind(r)[0] for r in provider.requests].index("plan-repair")].model == SOL
    )
    assert res.run.uncovered_standards == []
    assert res.week.days[4].worksheets[1].answers[0].answer == "7"


def test_a_cross_day_problem_goes_to_the_days_involved(env, monkeypatch):
    # Monday, Tuesday and Wednesday each write one prep check: seven in all, too few for the
    # week, though no day alone breaks a rule. Those three days are sent back, not the week.
    def one_check(i):
        return lambda n: unit(i, edit=lambda u: u.__setitem__("prep_checks", u["prep_checks"][:1]))

    days = {DAYS[i]: one_check(i) for i in range(3)}
    provider = Router(lambda k, d, n: standard(k, d, n, days=days))
    res = go(provider, monkeypatch)
    assert res.ok, res.errors
    repairs = sorted(r for r in rungs(res) if r.startswith("repair"))
    assert repairs == ["repair-day-0", "repair-day-1", "repair-day-2"]
    ask = next(r for r in provider.requests if kind(r) == ("repair-day", "Monday"))
    assert "only 7 prep checks" in ask.messages[-1]["content"]
    assert len(res.week.prep_checks) == 10


def test_spread_leaves_a_week_problem_no_day_can_fix():
    week = WeekDoc.model_validate(mutate(lambda w: w.__setitem__("title", "TODO week")))
    found = spread_week_problems(lambda wk: located_problems(wk))(week)
    assert [p.scope for p in found] == [None]


def test_day_repairs_reuse_the_days_opening(env, monkeypatch):
    bad_friday = mutate(wrong_sum(4))
    provider = Router(
        lambda k, d, n: standard(k, d, n, days={"Friday": lambda n: unit(4, bad_friday)})
    )
    res = go(provider, monkeypatch)
    assert res.ok
    day = next(r for r in provider.requests if kind(r)[0] == "day")
    repair = next(r for r in provider.requests if kind(r)[0] == "repair-day")
    assert repair.messages[:-1] == day.messages[:-1]
    assert "You wrote the whole week" not in repair.messages[-1]["content"]


# ── fact repair hook ──


def test_the_fact_hook_runs_only_on_a_structurally_clean_week(env, monkeypatch):
    bad_friday = mutate(wrong_sum(4))
    provider = Router(
        lambda k, d, n: standard(k, d, n, days={"Friday": lambda n: unit(4, bad_friday)})
    )
    seen = []

    def hook(week, plan, *, client, usage):
        seen.append(
            (located_problems(week, allowed_standards=set(STANDARDS)), len(provider.requests))
        )
        assert usage.rung == "fact-repair"
        return week

    res = go(provider, monkeypatch, fact_repair=hook)
    assert res.ok and res.run.fact_repair == "ran"
    assert seen == [([], len(provider.requests))]  # after the repair, on a clean week


def test_a_fact_repair_that_breaks_the_structure_is_not_kept(env, monkeypatch):
    provider = Router(lambda k, d, n: standard(k, d, n))

    def hook(week, plan, *, client, usage):
        return WeekDoc.model_validate(mutate(wrong_sum(0)))

    res = go(provider, monkeypatch, fact_repair=hook)
    assert res.ok and res.run.fact_repair == "rejected"
    assert res.week.days[0].worksheets[1].answers[0].answer == "7"


# ── limits ──


def test_the_run_budget_holds_while_days_are_written_side_by_side(env, monkeypatch):
    provider = Router(lambda k, d, n: standard(k, d, n), cost=0.01)
    res = go(provider, monkeypatch, workers=2, max_cost_usd=0.025)
    assert res.status == BUDGET_EXCEEDED
    # The plan, then days two at a time: once the cap is reached no new call starts, so the
    # spend is the cap plus at most the two calls in flight, and nothing goes unrecorded.
    assert 3 <= len(provider.requests) <= 4 < 7
    assert res.run.cost_usd <= 0.025 + 2 * 0.01 + 1e-9
    assert len(res.run.calls) == len(provider.requests)


def test_side_by_side_calls_overshoot_the_budget_by_at_most_the_calls_in_flight(env, monkeypatch):
    provider = Router(lambda k, d, n: standard(k, d, n), cost=0.01, together=6)
    res = go(provider, monkeypatch, workers=6, max_cost_usd=0.015)
    # All six calls passed the check before any finished, so the run may finish; nothing
    # after them starts, and the spend is the cap plus at most the calls that were in flight.
    assert res.status in (SUCCESS, BUDGET_EXCEEDED) and len(res.run.calls) == 7
    assert res.run.cost_usd <= 0.015 + 6 * 0.01 + 1e-9


def test_the_run_budget_counts_exactly_under_threads():
    budget = RunBudget(limit_usd=None)
    usage = Usage(prompt_tokens=1, completion_tokens=1, cost_usd=0.001, cached_tokens=1)

    def add():
        for _ in range(200):
            budget.add("author", GLM, usage, 0.0, rung="day-0")

    threads = [threading.Thread(target=add) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(budget.calls) == 1600 and budget.spent_usd == pytest.approx(1.6)


def test_the_family_cap_applies_to_every_day(env, monkeypatch):
    from llm.ledger import CostCaps, InMemoryLedger

    ledger = InMemoryLedger()
    provider = Router(lambda k, d, n: standard(k, d, n), cost=0.01)
    monkeypatch.setenv("AUTHOR_PIPELINE", "days")
    monkeypatch.setenv("AUTHOR_DAY_WORKERS", "1")
    client = LLMClient(
        provider,
        env=ENV,
        sleep=lambda _s: None,
        ledger=ledger,
        caps=CostCaps(family_month_usd=0.025),
    )
    res = author_week(TENANT, STUDENT, "Weather", STANDARDS, client=client, save=False)
    assert res.status == BUDGET_EXCEEDED and len(provider.requests) == 3


def test_a_day_that_cannot_be_written_falls_back_to_the_whole_week(env, monkeypatch):
    provider = Router(lambda k, d, n: standard(k, d, n, days={"Friday": lambda n: "not json"}))
    res = go(provider, monkeypatch)
    assert res.ok and "Friday" in res.run.fallback
    assert [s.name for s in res.run.steps] == ["plan", "days", "week"]
    assert rungs(res).count("day-4") == 3 and rungs(res)[-1] == "draft"


# ── what the provider reports ──


def test_cached_tokens_are_read_from_openrouter_usage():
    u = parse_usage(
        {
            "prompt_tokens": 100,
            "completion_tokens": 5,
            "cost": 0.01,
            "prompt_tokens_details": {"cached_tokens": 80},
        }
    )
    assert u.cached_tokens == 80
    assert parse_usage({"prompt_tokens": 3}).cached_tokens == 0


# ── review fixes ──


def test_the_plan_fails_over_from_sol_to_glm_on_a_retryable_error(env, monkeypatch):
    from llm.errors import LLMServerError
    from tests.llm_provider_fakes import ScriptedProvider

    monkeypatch.delenv("AUTHOR_PIPELINE", raising=False)
    down = [LLMServerError("HTTP 503", model=SOL) for _ in range(3)]  # every retry of Sol
    provider = ScriptedProvider(*down, text(good_plan()), text(good_week()))
    client = LLMClient(provider, env=ENV, sleep=lambda _s: None)
    res = author_week(TENANT, STUDENT, "Weather", STANDARDS, client=client, save=False)
    assert res.ok
    sol, glm = provider.requests[0], provider.requests[3]
    assert [r.model for r in provider.requests[:4]] == [SOL, SOL, SOL, GLM]
    assert glm.max_tokens == 65536  # room for a GLM plan's reasoning (one used 38,602)
    assert (glm.temperature, glm.top_p) == (1.0, 0.95)  # GLM's own sampling, not Sol's
    assert sol.max_tokens == 65536 and sol.temperature is None


def test_a_bad_request_to_sol_does_not_fall_back(env, monkeypatch):
    from llm.errors import LLMBadRequest
    from tests.llm_provider_fakes import ScriptedProvider

    monkeypatch.delenv("AUTHOR_PIPELINE", raising=False)
    provider = ScriptedProvider(LLMBadRequest("HTTP 400", model=SOL))
    client = LLMClient(provider, env=ENV, sleep=lambda _s: None)
    res = author_week(TENANT, STUDENT, "Weather", STANDARDS, client=client, save=False)
    assert res.status == "provider_error" and len(provider.requests) == 1


def only_a(i):
    """Day ``i`` as written the first time, teaching only standard a."""

    def reply(n):
        if n > 1:
            return unit(i)
        return unit(
            i,
            edit=lambda u: (
                u["day"].__setitem__("standards", [STANDARDS[0]]),
                [c.__setitem__("standard_id", STANDARDS[0]) for c in u["prep_checks"]],
            ),
        )

    return reply


def test_a_failed_plan_repair_keeps_the_written_week(env, monkeypatch):
    from llm.errors import LLMBadRequest

    bad_friday = mutate(wrong_sum(4))
    days = {"Tuesday": only_a(1), "Thursday": only_a(3), "Friday": lambda n: unit(4, bad_friday)}
    extra = {"plan-repair": lambda d, n: LLMBadRequest("HTTP 400", model=SOL)}
    provider = Router(lambda k, d, n: standard(k, d, n, days=days, extra=extra))
    res = go(provider, monkeypatch)
    assert res.ok and res.run.fallback == ""
    assert res.run.uncovered_standards == [STANDARDS[1]]  # recorded, as in week mode
    assert any(STANDARDS[1] in w for w in res.run.warnings)
    order = rungs(res)
    assert order.count("day-1") == 1 and order.count("day-3") == 1  # not written again
    assert "repair-day-4" in order and res.week.days[4].worksheets[1].answers[0].answer == "7"


def test_a_plan_repair_that_is_not_valid_keeps_the_written_week(env, monkeypatch):
    days = {"Tuesday": only_a(1), "Thursday": only_a(3)}
    extra = {"plan-repair": lambda d, n: "{"}
    provider = Router(lambda k, d, n: standard(k, d, n, days=days, extra=extra))
    res = go(provider, monkeypatch)
    assert res.ok and res.run.fallback == "" and res.run.uncovered_standards == [STANDARDS[1]]
    assert rungs(res).count("day-1") == 1


def test_a_budget_stop_in_the_plan_repair_ends_the_run(env, monkeypatch):
    days = {"Tuesday": only_a(1), "Thursday": only_a(3)}
    provider = Router(lambda k, d, n: standard(k, d, n, days=days), cost=0.01)
    res = go(provider, monkeypatch, workers=6, max_cost_usd=0.07)  # plan + 6 writes = 0.07
    assert res.status == BUDGET_EXCEEDED and "plan-repair" not in rungs(res)


def test_the_ten_frame_check_reads_the_number_of_problems():
    def frames(fills):
        p = ladder_plan()
        p["days"][1]["worksheets"][1].update(kind="tenFrameWorksheet", fills=fills)
        return [f for f in plan_faults(WeekPlan.model_validate(p), set(STANDARDS)) if "ten" in f]

    assert frames("Ten frames showing 6 to 10, 3 problems") == []
    assert frames("10-frame sums, 4 problems") == []
    assert frames("6 ten-frame problems") and frames("Ten frames to 20, 5 problems")


def test_whole_week_repair_scope_is_honoured_in_days_mode(env, monkeypatch):
    bad_friday = mutate(wrong_sum(4))
    provider = Router(
        lambda k, d, n: standard(k, d, n, days={"Friday": lambda n: unit(4, bad_friday)})
    )
    res = go(provider, monkeypatch, repair_scope="week")
    assert res.ok and res.run.repair_scope == "week"
    assert [r for r in rungs(res) if r.startswith("repair")] == ["repair-week"]


def test_the_days_step_counts_every_call_and_each_retry(env, monkeypatch):
    provider = Router(
        lambda k, d, n: standard(k, d, n, days={"Friday": lambda n: "{" if n == 1 else unit(4)})
    )
    res = go(provider, monkeypatch)
    step = res.run.steps[1]
    assert step.name == "days" and step.calls == 7 and len(step.finish_reasons) == 7
    assert step.repairs == 1  # Friday written a second time


def test_queued_days_are_cancelled_after_a_fatal_error(env, monkeypatch):
    from llm.errors import LLMAuthError

    provider = Router(lambda k, d, n: LLMAuthError("HTTP 401") if k == "day" else standard(k, d, n))
    res = go(provider, monkeypatch, workers=1)
    assert res.status == "provider_error"
    # One worker: only the failing day is sent, however fast the machine is.
    assert sum(1 for k, _ in provider.kinds() if k in ("day", "parts")) == 1
