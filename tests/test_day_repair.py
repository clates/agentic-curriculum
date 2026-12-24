"""Day-scoped repair: a problem on one day sends back only that day (AUTHOR_REPAIR_SCOPE=day)."""

# ruff: noqa: F811 - the env fixture is imported, then named as a test argument

from __future__ import annotations

import json

import pytest

from authoring.day_repair import DayUnit, day_unit, swap_day
from authoring.gate import Problem, located_problems
from authoring.page_check import PRINT_HEIGHT_PX, SheetMeasure, check_pages
from authoring.pipeline import BUDGET_EXCEEDED, SUCCESS, WEEK_FAILED, repair_scope_mode
from tests.authoring_fixtures import STANDARDS, good_plan, good_week, mutate, text
from tests.llm_provider_fakes import ScriptedProvider
from tests.test_authoring_pipeline import env, go  # noqa: F401 - the fixture is used by name
from weekdoc import WeekDoc
from weekdoc.render import packet_sheet_labels

FRI = 4


def wrong_answer(day: int):
    """A week whose ``day`` has a wrong sum (a gate problem scoped to that day)."""

    def fn(w):
        w["days"][day]["worksheets"][1]["answers"][0]["answer"] = "8"  # 4 + 3

    return fn


def unit_json(day: int, week: dict | None = None, edit=None) -> str:
    """What a model returns when it repairs ``day``: that day's unit of ``week``."""
    doc = WeekDoc.model_validate(week or good_week())
    unit = day_unit(doc, day).model_dump(mode="json")
    if edit:
        edit(unit)
    return json.dumps(unit)


def unit_parts(week: WeekDoc, day: int) -> str:
    """A day's unit as text, to compare byte for byte."""
    return json.dumps(day_unit(week, day).model_dump(mode="json"), sort_keys=True)


def scopes(res) -> list[str]:
    return [a["scope"] for a in res.run.steps[1].attempts]


@pytest.fixture
def day_mode(monkeypatch):
    monkeypatch.setenv("AUTHOR_REPAIR_SCOPE", "day")


# ── where a problem is ──


def test_gate_problems_carry_the_day_they_are_on_or_the_week():
    week = WeekDoc.model_validate(
        mutate(
            lambda w: (
                wrong_answer(FRI)(w),
                w["teacher_guide"]["days"][1]["blocks"].pop(),  # Tuesday guide: no discuss
                w.__setitem__("prep_checks", w["prep_checks"][:6]),  # too few; none on Thu, Fri
            )
        )
    )
    found = located_problems(week, allowed_standards=set(STANDARDS))
    by_scope = {p.text: p.scope for p in found}
    assert by_scope["teacher_guide Tuesday lacks a 'discuss' callout block"] == 1
    assert by_scope["no prep check on Friday"] == FRI
    assert by_scope["no prep check on Thursday"] == 3
    assert any(s == FRI and "problems.0 answer '8' is wrong" in t for t, s in by_scope.items())
    assert by_scope["only 6 prep checks; need at least 8 (about 10)"] is None


def test_a_placeholder_is_scoped_by_where_it_sits():
    week = WeekDoc.model_validate(
        mutate(
            lambda w: (
                w["days"][2]["worksheets"][0]["data"].__setitem__("passage", "TBD"),
                w.__setitem__("title", "TODO week"),
            )
        )
    )
    found = [p for p in located_problems(week) if p.text.startswith("placeholder")]
    assert [(p.scope, p.text.split(":")[0]) for p in found] == [
        (None, "placeholder text at title"),
        (2, "placeholder text at days.2.worksheets.0.data.passage"),
    ]


def test_page_check_problems_carry_their_day():
    week = WeekDoc.model_validate(good_week())
    labels = packet_sheet_labels(week)
    full = SheetMeasure(0.8 * PRINT_HEIGHT_PX, True, True)
    over = SheetMeasure(1.5 * PRINT_HEIGHT_PX, True, True)
    report = check_pages(week, lambda html: [full] * (len(labels) - 1) + [over])
    assert report.problems and report.located == [Problem(report.problems[0], FRI)]


# ── a day unit ──


def test_a_day_unit_is_the_day_its_guide_day_and_its_prep_checks():
    week = WeekDoc.model_validate(good_week())
    unit = day_unit(week, FRI)
    assert unit.day.day == unit.guide.day == "Friday"
    assert [c.id for c in unit.prep_checks] == ["chk-9", "chk-10"]
    assert swap_day(week, FRI, unit) == week


def test_a_unit_for_another_day_is_not_valid():
    data = json.loads(unit_json(FRI))
    data["guide"]["day"] = "Monday"
    with pytest.raises(ValueError, match="Friday"):
        DayUnit.model_validate(data)


# ── the pipeline ──


def test_a_friday_only_problem_sends_only_friday_and_keeps_monday_to_thursday(env, day_mode):
    draft = mutate(wrong_answer(FRI))
    provider = ScriptedProvider(text(good_plan()), text(draft), unit_json(FRI))
    res = go(provider, env)
    assert res.status == SUCCESS and scopes(res) == ["draft", "repair-day-4"]
    first, repair = provider.requests[1], provider.requests[2]
    assert repair.messages[: len(first.messages)] == first.messages  # same prefix, for caching
    ask = repair.messages[-1]["content"]
    assert len(repair.messages) == len(first.messages) + 1  # no whole previous week
    assert "problems.0 answer '8' is wrong" in ask and '"day": "Friday"' in ask
    assert ask.count('"passage"') == 1  # Friday's reading only; other days are an outline
    assert "Monday: Monday lesson" in ask
    before = WeekDoc.model_validate(draft)
    for day in range(4):
        assert unit_parts(res.week, day) == unit_parts(before, day)
    assert res.week.days[FRI].worksheets[1].answers[0].answer == "7"
    attempt = res.run.steps[1].attempts[1]
    assert attempt["prompt_tokens"] == 10 and attempt["cost_usd"] == pytest.approx(0.001)
    assert "wall_s" in attempt and res.run.repair_scope == "day"


def test_two_failing_days_get_two_scoped_repairs(env, day_mode):
    draft = mutate(lambda w: (wrong_answer(1)(w), wrong_answer(FRI)(w)))
    provider = ScriptedProvider(text(good_plan()), text(draft), unit_json(1), unit_json(FRI))
    res = go(provider, env)
    assert res.ok and scopes(res) == ["draft", "repair-day-1", "repair-day-4"]
    assert '"day": "Tuesday"' in provider.requests[2].messages[-1]["content"]
    assert '"day": "Friday"' in provider.requests[3].messages[-1]["content"]
    assert res.run.steps[1].repairs == 2


def test_a_week_level_problem_gets_a_full_week_repair(env, day_mode):
    # seven checks, one or two on every day: too few for the week, nothing wrong with a day
    short = mutate(
        lambda w: w.__setitem__("prep_checks", [w["prep_checks"][i] for i in (0, 2, 4, 6, 8, 1, 3)])
    )
    provider = ScriptedProvider(text(good_plan()), text(short), text(good_week()))
    res = go(provider, env)
    assert res.ok and scopes(res) == ["draft", "repair-week"]
    repair = provider.requests[2]
    assert repair.messages[-2]["role"] == "assistant"  # the whole previous week, as today
    assert "prep checks" in repair.messages[-1]["content"]


def test_a_schema_failure_of_the_draft_gets_a_full_week_repair(env, day_mode):
    broken = mutate(lambda w: w["days"][FRI].pop("title"))
    provider = ScriptedProvider(text(good_plan()), text(broken), text(good_week()))
    res = go(provider, env)
    assert res.ok and scopes(res) == ["draft", "repair-week"]


def test_a_day_repair_that_breaks_the_week_is_caught_by_the_recheck(env, day_mode):
    def eight_checks(w):  # drop Monday's and Tuesday's second check: exactly the minimum left
        w["prep_checks"] = [c for c in w["prep_checks"] if c["id"] not in ("chk-2", "chk-4")]

    draft = mutate(lambda w: (eight_checks(w), wrong_answer(FRI)(w)))
    # Friday comes back fixed but without its prep checks: Friday alone looks fine, the week
    # now has too few checks and none on Friday.
    lost = unit_json(FRI, edit=lambda u: u.__setitem__("prep_checks", []))
    provider = ScriptedProvider(text(good_plan()), text(draft), lost, text(good_week()))
    res = go(provider, env)
    assert res.ok and scopes(res) == ["draft", "repair-day-4", "repair-week"]
    told = provider.requests[3].messages[-1]["content"]
    assert "only 6 prep checks" in told and "no prep check on Friday" in told
    assert provider.requests[3].messages[-2]["role"] == "assistant"
    assert "chk-9" not in provider.requests[3].messages[-2]["content"]  # the swapped-in week


def test_a_reply_that_clashes_with_another_day_is_rejected_and_retried(env, day_mode):
    clash = unit_json(FRI, edit=lambda u: u["day"]["worksheets"][0].__setitem__("id", "mon-1"))
    provider = ScriptedProvider(
        text(good_plan()), text(mutate(wrong_answer(FRI))), clash, unit_json(FRI)
    )
    res = go(provider, env)
    assert res.ok and scopes(res) == ["draft", "repair-day-4", "repair-day-4"]
    assert "worksheet ids must be unique" in provider.requests[3].messages[-1]["content"]
    assert any("repair-day-4" in e for e in res.run.steps[1].errors)


def test_a_day_whose_repairs_run_out_falls_back_and_the_step_limit_holds(env, day_mode):
    bad = text(mutate(wrong_answer(FRI)))
    still = unit_json(FRI, mutate(wrong_answer(FRI)))
    provider = ScriptedProvider(text(good_plan()), bad, still, still, bad, bad)
    res = go(provider, env)
    assert res.status == WEEK_FAILED and len(provider.requests) == 1 + 5  # draft + 4 repairs
    assert scopes(res) == ["draft", "repair-day-4", "repair-day-4", "repair-week", "repair-week"]
    assert res.run.steps[1].repairs == 4


def test_more_failing_days_than_repairs_left_get_one_full_repair(env, day_mode):
    draft = mutate(lambda w: [wrong_answer(d)(w) for d in range(5)])
    provider = ScriptedProvider(text(good_plan()), text(draft), text(good_week()))
    res = go(provider, env, max_repairs=3)
    assert res.ok and scopes(res) == ["draft", "repair-week"]


def test_the_run_budget_stops_day_repairs(env, day_mode):
    still = unit_json(FRI, mutate(wrong_answer(FRI)))
    provider = ScriptedProvider(
        text(good_plan()), text(mutate(wrong_answer(FRI))), still, still, cost=0.01
    )
    res = go(provider, env, max_cost_usd=0.025)
    assert res.status == BUDGET_EXCEEDED and len(provider.requests) == 3
    assert scopes(res) == ["draft", "repair-day-4"]


# ── the switch ──


def test_week_mode_repairs_the_whole_week_as_before(env, monkeypatch):
    monkeypatch.setenv("AUTHOR_REPAIR_SCOPE", "week")
    provider = ScriptedProvider(
        text(good_plan()), text(mutate(wrong_answer(FRI))), text(good_week())
    )
    res = go(provider, env)
    assert res.ok and scopes(res) == ["draft", "repair-week"] and res.run.repair_scope == "week"
    repair = provider.requests[2]
    assert repair.messages[-2] == {"role": "assistant", "content": text(mutate(wrong_answer(FRI)))}
    assert repair.messages[-1]["content"].startswith(
        "That output was rejected. Problem: incomplete:"
    )


def test_day_is_the_default_and_unknown_values_fall_back_to_it(monkeypatch):
    monkeypatch.delenv("AUTHOR_REPAIR_SCOPE", raising=False)
    assert repair_scope_mode(None) == "day"
    assert repair_scope_mode("WEEK") == "week"
    assert repair_scope_mode("sideways") == "day"


# ── a counting clash is worth a repair, but never the week ──


def clash(w):
    """Monday counts owls beside birds. The page already prints the owls as word cards."""
    w["days"][0]["worksheets"].append(
        {
            "id": "mon-9",
            "kind": "sceneCountWorksheet",
            "data": {
                "title": "Count the Birds",
                "place": "garden",
                "things": [
                    {"picture": "bird", "name": "birds", "count": 4},
                    {"picture": "owl", "name": "owls", "count": 2},
                ],
                "questions": [{"ask": "most"}],
            },
        }
    )


def test_a_clash_is_softer_than_other_problems():
    week = WeekDoc.model_validate(mutate(clash))
    found = located_problems(week, allowed_standards=set(STANDARDS))
    assert [(p.scope, p.soft) for p in found] == [(0, True)]


def test_a_clash_the_author_never_fixes_ends_as_a_warning(env, day_mode):  # noqa: F811
    bad = mutate(clash)
    again = unit_json(0, bad)
    p = ScriptedProvider(text(good_plan()), text(bad), again, again, again, again)
    res = go(p, env)
    assert res.status == SUCCESS
    assert res.week.days[0].worksheets[-1].id == "mon-9"
    assert [s for s in scopes(res) if s == "repair-week"] == []  # never the whole week for this
    assert scopes(res).count("repair-day-0") >= 1
    assert any("Count the Birds" in w and "owl" in w for w in res.run.warnings)


def test_a_clash_the_author_fixes_leaves_no_warning(env, day_mode):  # noqa: F811
    p = ScriptedProvider(text(good_plan()), text(mutate(clash)), unit_json(0))
    res = go(p, env)
    assert res.status == SUCCESS and len(res.week.days[0].worksheets) == 2
    assert not any("Count the Birds" in w for w in res.run.warnings)


def test_a_repair_that_makes_things_worse_falls_back_to_the_week_with_the_clash(
    env, day_mode
):  # noqa: F811
    bad = mutate(clash)

    def wrong(unit):
        unit["day"]["worksheets"][1]["answers"][0]["answer"] = "8"

    worse = unit_json(0, bad, wrong)
    whole = text(mutate(wrong_answer(FRI)))
    p = ScriptedProvider(text(good_plan()), text(bad), worse, worse, whole, whole, whole)
    res = go(p, env)
    assert res.status == SUCCESS
    assert res.week.days[0].worksheets[1].answers[0].answer == "7"
    assert res.errors == []


def test_a_clash_never_fails_a_week_that_is_repaired_as_a_whole(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AUTHOR_REPAIR_SCOPE", "week")
    bad = text(mutate(clash))
    res = go(ScriptedProvider(text(good_plan()), *[bad] * 6), env)
    assert res.status == SUCCESS and any("Count the Birds" in w for w in res.run.warnings)


def test_other_problems_still_fail_the_week(env, day_mode):  # noqa: F811
    def both(w):
        clash(w)
        wrong_answer(0)(w)

    again = unit_json(0, mutate(both))
    p = ScriptedProvider(
        text(good_plan()), text(mutate(both)), again, again, *[text(mutate(both))] * 4
    )
    assert go(p, env).status == WEEK_FAILED
