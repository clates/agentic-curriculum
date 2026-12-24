"""Every printed sheet has a page head, and small blocks print on a page instead of alone."""

from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from authoring.gate import completeness_problems
from authoring.plan import WeekPlan
from tests.authoring_fixtures import STANDARDS, good_plan, good_week
from weekdoc import WeekDoc
from weekdoc.render import render_packet

CARD = {
    "id": "mon-3",
    "kind": "doingCard",
    "data": {"label": "Go and do", "text": "Hop like a frog."},
}
TASKS = {
    "id": "mon-3",
    "kind": "taskList",
    "data": {
        "title": "Measure the Strips",
        "instructions": "Measure each strip. Write the number on the line.",
        "tasks": [{"prompt": "Measure the long strip.", "response_lines": 1}],
    },
    "answers": [{"item_ref": "tasks.0", "answer": "6"}],
}


def _sheets(html: str) -> list[str]:
    return re.split(r'<div class="page[^"]*">', html)[1:]


BASE = len(_sheets(render_packet(WeekDoc.model_validate(good_week()), "Zoe")))


def _week(monday: list[dict]) -> WeekDoc:
    w = good_week()
    w["days"][0]["worksheets"] = monday
    return WeekDoc.model_validate(w)


def test_a_card_prints_at_the_foot_of_the_page_before_it():
    w = good_week()
    reading, math = w["days"][0]["worksheets"]
    sheets = _sheets(render_packet(_week([reading, math, CARD]), "Zoe"))
    assert len(sheets) == BASE  # the card adds no sheet
    monday_math = sheets[1]
    assert "Hop like a frog." in monday_math
    assert monday_math.index("fx-attached") > monday_math.index("Monday math")


def test_a_card_that_comes_first_prints_on_the_days_first_page():
    w = good_week()
    reading, math = w["days"][0]["worksheets"]
    sheets = _sheets(render_packet(_week([CARD, reading, math]), "Zoe"))
    assert len(sheets) == BASE
    assert "Hop like a frog." in sheets[0] and "Monday reading" in sheets[0]


def test_a_day_of_blocks_only_still_prints_one_sheet_with_a_head():
    sheets = _sheets(render_packet(_week([CARD]), "Zoe"))
    assert len(sheets) == BASE - 1  # Monday's two pages become one sheet of blocks
    assert 'class="day-header"' in sheets[0] and "Name:" in sheets[0]
    assert "Hop like a frog." in sheets[0]


@pytest.mark.parametrize("titled", [True, False])
def test_a_task_page_prints_the_standard_head(titled):
    w = good_week()
    tasks = dict(TASKS, data=dict(TASKS["data"]))
    if not titled:  # a week stored before titles existed still prints a frame
        del tasks["data"]["title"], tasks["data"]["instructions"]
    sheets = _sheets(render_packet(_week([w["days"][0]["worksheets"][0], tasks]), "Zoe"))
    page = sheets[1]
    assert 'class="day-header"' in page and "Name:" in page
    assert ("Measure the Strips" in page) is titled
    assert ("Write the number on the line." in page) is titled


def test_the_gate_wants_two_pages_a_day_and_a_head_on_every_page():
    w = good_week()
    reading = w["days"][1]["worksheets"][0]
    w["days"][1]["worksheets"] = [reading, dict(CARD, id="tue-3")]
    untitled = dict(TASKS, id="wed-9", data={"tasks": TASKS["data"]["tasks"]})
    w["days"][2]["worksheets"].append(untitled)
    problems = completeness_problems(WeekDoc.model_validate(w), allowed_standards=set(STANDARDS))
    assert any(p.startswith("Tuesday has 1 printed page(s)") for p in problems)
    assert any("Wednesday page 4 (taskList) has no title or instructions" in p for p in problems)


def test_the_plan_keeps_two_or_three_pages_a_day_and_no_hidden_kinds():
    WeekPlan.model_validate(good_plan())
    plan = good_plan()
    plan["days"][0]["worksheets"] += [
        {
            "id": "mon-3",
            "kind": "doingCard",
            "focus": "hop and measure",
            "responds_by": "does off the page",
            "fills": "one hopping activity",
        },
    ]
    WeekPlan.model_validate(plan)  # a card is not a page
    plan["days"][0]["worksheets"] += [
        {
            "id": f"mon-{i}",
            "kind": "taskList",
            "focus": "measure",
            "responds_by": "writes numbers",
            "fills": "5 measuring tasks",
        }
        for i in (4, 5)
    ]
    with pytest.raises(ValidationError, match="Monday has 4 printed page"):
        WeekPlan.model_validate(plan)
    plan = good_plan()
    plan["days"][0]["worksheets"][1]["kind"] = "heartBar"
    with pytest.raises(ValidationError, match="not in the kind menu"):
        WeekPlan.model_validate(plan)


def test_the_gate_wants_a_clue_on_every_line_of_a_drawing_page():
    w = good_week()
    w["days"][0]["worksheets"].append(
        {
            "id": "mon-9",
            "kind": "labeledDiagramWorksheet",
            "data": {
                "title": "Draw a Tadpole",
                "labels": [
                    {"number": 1, "answer": "tail", "hint": "wiggles to swim"},
                    {"number": 2, "answer": "gills"},
                ],
            },
            "answers": [
                {"item_ref": "labels.0", "answer": "tail"},
                {"item_ref": "labels.1", "answer": "gills"},
            ],
        }
    )
    problems = completeness_problems(WeekDoc.model_validate(w), allowed_standards=set(STANDARDS))
    assert any("labels 2 have no hint" in p for p in problems)


def test_the_gate_sends_back_pages_too_big_for_one_sheet():
    w = good_week()
    reading = w["days"][0]["worksheets"][0]["data"]
    reading["passage"] = " ".join(["frog"] * 370)
    reading["questions"] = [
        {"prompt": "Who looks?", "response_lines": 5},
        {"prompt": "LET'S DISCUSS: why?", "response_lines": 4},
    ]
    w["days"][1]["worksheets"].append(
        {
            "id": "tue-9",
            "kind": "tenFrameWorksheet",
            "data": {
                "title": "Ten Frames",
                "mode": "add",
                "problems": [{"addend_a": 2, "addend_b": 3}] * 5,
            },
            "answers": [{"item_ref": f"problems.{i}", "answer": "5"} for i in range(5)],
        }
    )
    problems = completeness_problems(WeekDoc.model_validate(w), allowed_standards=set(STANDARDS))
    assert any("passage and warm-up are 37" in p and "about 360" in p for p in problems)
    assert any("the questions have 9 answer lines" in p for p in problems)
    assert any("5 ten-frame problems run past one page" in p for p in problems)
