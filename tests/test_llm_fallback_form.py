"""When the author or plan model is down, the fallback gets a request in a form it handles.

Sol reads its schema from the response format (json_schema mode); GLM ignores that and needs
json_object mode with the schema written in the prompt. Stubbed providers only.
"""

# ruff: noqa: F811 - the env fixture is imported, then named as a test argument

import json

import pytest

from authoring import author_week
from authoring.day_repair import DayUnit
from authoring.ladder import WeekParts
from authoring.pipeline import _writer_model
from authoring.plan import WeekPlan
from llm import Completion, LLMClient, LLMServerError, Usage
from llm.config import structured_mode, task_config
from tests.authoring_fixtures import STANDARDS, good_plan, good_week, text
from tests.test_authoring_ladder import GLM, PARTS, SOL, ladder_plan, unit
from tests.test_authoring_pipeline import STUDENT, TENANT, env  # noqa: F401
from weekdoc import WeekDoc


class SolDown:
    """Sol answers its first ``up`` requests, then fails with a 503. GLM always answers.
    ``answer(request, n)`` writes the n-th successful reply (from 1)."""

    def __init__(self, answer, up=0):
        self.answer, self.up = answer, up
        self.requests, self.replies = [], 0

    def complete(self, request):
        self.requests.append(request)
        if request.model == SOL:
            if self.up <= 0:
                raise LLMServerError("HTTP 503", model=SOL)
            self.up -= 1
        self.replies += 1
        return Completion(
            text=self.answer(request, self.replies),
            model=request.model,
            usage=Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15, cost_usd=0.001),
            latency_s=0.01,
        )

    def to(self, model):
        return [r for r in self.requests if r.model == model]


def go(provider, **kw):
    client = LLMClient(provider, env={}, sleep=lambda _s: None)
    kw = {"repair_scope": "day", **kw}
    return author_week(TENANT, STUDENT, "Weather", STANDARDS, client=client, save=False, **kw)


def assert_glm_form(request, model_cls):
    """json_object mode, the schema in the prompt once, GLM's own sampling and room to reason."""
    schema = json.dumps(model_cls.model_json_schema())
    assert request.model == GLM
    assert request.response_format == {"type": "json_object"}
    assert sum(schema in m["content"] for m in request.messages) == 1
    assert (request.temperature, request.top_p) == (1.0, 0.95)


def assert_sol_form(request, model_cls):
    schema = json.dumps(model_cls.model_json_schema())
    assert request.response_format["type"] == "json_schema"
    assert request.response_format["json_schema"]["schema"] == model_cls.model_json_schema()
    assert not any(schema in m["content"] for m in request.messages)


def scripted(*replies):
    return lambda _request, n: replies[n - 1]


def bad_friday() -> str:
    week = json.loads(text(good_week()))
    week["days"][4]["worksheets"][0]["answers"] = []
    return json.dumps(week)


def test_sol_writes_and_glm_is_the_fallback_with_room_for_its_reasoning():
    cfg = task_config("author", env={})
    assert (cfg.model, cfg.fallback_model) == (SOL, GLM)
    assert structured_mode(SOL, env={}) == "json_schema"
    assert structured_mode(GLM, env={}) == "json_object"
    # GLM weeks have used over 75,000 output tokens, hidden reasoning included.
    assert task_config("author", env={}, model=GLM).max_tokens >= 100_000


def test_the_plan_and_the_draft_reach_glm_in_its_own_form(env):
    provider = SolDown(scripted(text(good_plan()), text(good_week())))
    assert go(provider).ok
    plan, draft = provider.to(GLM)
    assert_glm_form(plan, WeekPlan)
    assert_glm_form(draft, WeekDoc)
    assert draft.max_tokens == task_config("author", env={}, model=GLM).max_tokens
    assert_sol_form(provider.to(SOL)[0], WeekPlan)
    assert_sol_form(provider.to(SOL)[-1], WeekDoc)


def test_a_plan_repair_reaches_glm_in_its_own_form(env):
    bad = good_plan()
    bad["watch_facts"] = []
    provider = SolDown(scripted(text(bad), text(good_plan()), text(good_week())), up=1)
    assert go(provider).ok
    assert_glm_form(provider.to(GLM)[0], WeekPlan)


def test_a_day_repair_reaches_glm_in_its_own_form(env):
    provider = SolDown(scripted(text(good_plan()), bad_friday(), unit(4)), up=2)
    res = go(provider)
    assert res.ok and res.run.steps[1].attempts[-1]["scope"] == "repair-day-4"
    (repair,) = provider.to(GLM)
    assert_glm_form(repair, DayUnit)
    assert repair.max_tokens == task_config("author", env={}, model=GLM).max_tokens


@pytest.mark.parametrize("scope", ["day", "week"])
def test_a_whole_week_repair_reaches_glm_in_its_own_form(env, scope):
    provider = SolDown(scripted(text(good_plan()), "{not json", text(good_week())), up=2)
    assert go(provider, repair_scope=scope).ok
    (repair,) = provider.to(GLM)
    assert_glm_form(repair, WeekDoc)
    assert repair.max_tokens == task_config("author", env={}, model=GLM).max_tokens


def test_days_and_week_parts_reach_glm_in_their_own_form(env):
    def answer(request, _n):
        asks = " ".join(m["content"] for m in request.messages[-2:])
        if "belong to no one day" in asks:
            return json.dumps(PARTS)
        for i, day in enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")):
            if f"Write {day} now:" in asks:
                return unit(i)
        return json.dumps(ladder_plan())

    provider = SolDown(answer)
    res = go(provider, pipeline="days")
    assert res.ok and res.run.fallback == ""
    plan, *writes = provider.to(GLM)
    assert_glm_form(plan, WeekPlan)
    parts = [r for r in writes if any("belong to no one day" in m["content"] for m in r.messages)]
    assert len(writes) == 6 and len(parts) == 1
    assert_glm_form(parts[0], WeekParts)
    for request in writes:
        if request is not parts[0]:
            assert_glm_form(request, DayUnit)


def test_a_fallback_that_reads_a_schema_keeps_the_request_as_it_was(env):
    provider = SolDown(scripted(text(good_plan()), text(good_week())))
    env_vars = {"LLM_FALLBACK_MODEL_AUTHOR": "openai/other", "LLM_FALLBACK_MODEL_PLAN": GLM}
    client = LLMClient(provider, env=env_vars, sleep=lambda _s: None)
    assert author_week(TENANT, STUDENT, "Weather", STANDARDS, client=client, save=False).ok
    (draft,) = provider.to("openai/other")
    assert_sol_form(draft, WeekDoc)


# ── the run record names the model that wrote the week ──


def test_the_run_names_the_fallback_when_it_wrote_the_week(env):
    res = go(SolDown(scripted(text(good_plan()), text(good_week())), up=1))
    assert res.ok and (res.run.plan_model, res.run.model) == (SOL, GLM)


def test_the_run_names_the_author_when_the_fallback_only_repaired_a_day(env):
    res = go(SolDown(scripted(text(good_plan()), bad_friday(), unit(4)), up=2))
    assert res.ok and res.run.model == SOL


def test_the_run_names_the_model_that_rewrote_the_whole_week(env):
    res = go(SolDown(scripted(text(good_plan()), "{not json", text(good_week())), up=2))
    assert res.ok and res.run.model == GLM


@pytest.mark.parametrize(
    "calls, name",
    [
        ([("plan", SOL)], None),
        ([("draft", "openai/gpt-6.2-sol-20261101")], SOL),
        ([("draft", "z-ai/glm-5.3-flash-1201")], "z-ai/glm-5.3-flash"),
        ([("day-0", SOL), ("day-1", GLM), ("day-2", GLM), ("week-parts", SOL)], GLM),
        ([("draft", "other/model")], "other/model"),
    ],
)
def test_the_writer_is_read_from_the_calls(calls, name):
    made = [{"rung": rung, "model": model} for rung, model in calls]
    assert _writer_model(made, [SOL, GLM, "z-ai/glm-5.3-flash"]) == name
