"""The plan pins down the week's repeated facts, the facts to watch, and each page's shape."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from authoring.plan import WeekPlan
from tests.authoring_fixtures import good_plan, good_week, text
from tests.llm_provider_fakes import ScriptedProvider
from tests.test_authoring_pipeline import env, go  # noqa: F401 - the fixture is used by name


def test_a_full_plan_validates():
    plan = WeekPlan.model_validate(good_plan())
    assert plan.story_facts[0].value == "Nova the Night Owl" and len(plan.watch_facts) == 3


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda p: p.pop("watch_facts"), "watch_facts"),
        (lambda p: p.__setitem__("watch_facts", p["watch_facts"][:2]), "at least 3"),
        (lambda p: p["story_facts"].append(dict(p["story_facts"][0])), "appears once"),
        (
            lambda p: p["days"][0]["worksheets"][0].__setitem__("responds_by", "types"),
            "responds_by",
        ),
        (lambda p: p["days"][0]["worksheets"][0].pop("fills"), "fills"),
    ],
)
def test_a_plan_without_its_facts_or_page_shapes_is_sent_back(mutate, message):
    plan = good_plan()
    mutate(plan)
    with pytest.raises(ValidationError, match=message):
        WeekPlan.model_validate(plan)


def test_the_week_step_sees_the_pinned_facts_and_is_told_to_keep_them(env):  # noqa: F811
    provider = ScriptedProvider(text(good_plan()), text(good_week()))
    assert go(provider, env).ok
    week_prompt = provider.requests[1].messages[1]["content"]
    assert "Clouds are made of tiny drops of water." in week_prompt
    assert "keeps exactly that value on every page" in week_prompt
    plan_prompt = provider.requests[0].messages[1]["content"]
    assert '"watch_facts"' in plan_prompt and '"responds_by"' in plan_prompt
