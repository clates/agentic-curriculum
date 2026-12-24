"""The plan names the pages a young child works on with pictures, before any page is written."""

from __future__ import annotations

from authoring.plan import WeekPlan, picture_fault
from tests.authoring_fixtures import good_plan, good_week, text
from tests.llm_provider_fakes import ScriptedProvider
from tests.test_authoring_pipeline import env, go  # noqa: F401 - the fixture is used by name


def plan_with(days: int, kind: str = "sceneCountWorksheet", pictures=()) -> WeekPlan:
    raw = good_plan()
    for d in raw["days"]:
        d["worksheets"][1].update(kind="taskList", pictures=[])
    for d in raw["days"][:days]:
        d["worksheets"][1].update(kind=kind, pictures=list(pictures))
    return WeekPlan.model_validate(raw)


def test_every_day_has_a_picture_page_up_to_grade_2():
    assert picture_fault(plan_with(5), 0) is None
    fault = picture_fault(plan_with(3), 2)
    assert "Thursday, Friday" in fault and "Monday" not in fault


def test_three_days_are_enough_in_grades_3_to_5_and_older_children_need_none():
    assert picture_fault(plan_with(3), 4) is None
    assert "at least 3 days" in picture_fault(plan_with(2), 4)
    assert picture_fault(plan_with(0), 7) is None


def test_a_sort_or_match_counts_only_with_the_pictures_it_will_print():
    assert picture_fault(plan_with(5, "matchingWorksheet", ["bee", "nest"]), 1) is None
    assert picture_fault(plan_with(5, "matchingWorksheet"), 1)
    # pictures planned on a page that can't print them are no picture page
    assert picture_fault(plan_with(5, "taskList", ["bee"]), 1)


def test_a_plan_written_before_pictures_were_planned_still_loads():
    raw = good_plan()
    for d in raw["days"]:
        for w in d["worksheets"]:
            w.pop("pictures", None)
    assert WeekPlan.model_validate(raw).days[0].worksheets[0].pictures == []


def test_a_plan_short_of_pictures_is_sent_back_once_and_never_costs_the_week(env):  # noqa: F811
    bare = text(plan_with(0).model_dump(mode="json"))
    provider = ScriptedProvider(bare, bare, text(good_week()))
    res = go(provider, env)
    assert res.ok and [s.repairs for s in res.run.steps] == [1, 0]
    assert "works with pictures" in provider.requests[1].messages[-1]["content"]
