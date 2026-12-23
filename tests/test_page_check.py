"""Render-and-measure check: overflow and missing heads send a week back; near-blank warns."""

from __future__ import annotations

import pytest

from authoring.page_check import PRINT_HEIGHT_PX, SheetMeasure, check_pages, chromium_measurer
from tests.authoring_fixtures import good_plan, good_week, text
from tests.llm_provider_fakes import ScriptedProvider
from tests.test_authoring_pipeline import env, go  # noqa: F401 - the fixture is used by name
from weekdoc import WeekDoc
from weekdoc.render import packet_sheet_labels

WEEK = WeekDoc.model_validate(good_week())
LABELS = packet_sheet_labels(WEEK)
FULL = SheetMeasure(content_px=0.8 * PRINT_HEIGHT_PX, has_day_bar=True, has_name_line=True)


def fake(**overrides: SheetMeasure):
    """A measurer that reports every sheet as well filled, except the indexes given."""

    def measure(html: str) -> list[SheetMeasure]:
        assert html.count('class="page') == len(LABELS)
        return [overrides.get(f"s{i}", FULL) for i in range(len(LABELS))]

    return measure


def test_sheets_are_named_by_title():
    assert LABELS[0] == "Monday “Monday reading”"


def test_a_good_week_passes_and_records_how_full_each_sheet_is():
    report = check_pages(WEEK, fake())
    assert report.problems == [] and report.warnings == []
    assert report.sheets[0] == {"sheet": LABELS[0], "filled": 0.8}


def test_overflow_and_a_missing_head_are_problems():
    over = SheetMeasure(content_px=PRINT_HEIGHT_PX + 2 * 96, has_day_bar=True, has_name_line=True)
    bare = SheetMeasure(content_px=500, has_day_bar=False, has_name_line=False)
    report = check_pages(WEEK, fake(s1=over, s2=bare))
    assert report.problems[0].startswith(f"{LABELS[1]} runs 2.0 in past one Letter page")
    assert report.problems[1].startswith(f"{LABELS[2]} printed without its day bar")


def test_a_near_blank_sheet_is_only_a_warning():
    thin = SheetMeasure(content_px=0.2 * PRINT_HEIGHT_PX, has_day_bar=True, has_name_line=True)
    report = check_pages(WEEK, fake(s3=thin))
    assert report.problems == []
    assert report.warnings == [
        f"{LABELS[3]} fills only 20% of its sheet; give the child more to "
        "do there, or join it to another page"
    ]


def test_a_sheet_count_mismatch_is_loud():
    with pytest.raises(RuntimeError, match="measured 1 sheets"):
        check_pages(WEEK, lambda html: [FULL])


def test_the_pipeline_repairs_an_overflowing_sheet_and_records_the_check(env):  # noqa: F811
    calls = []

    def measurer(html: str) -> list[SheetMeasure]:
        calls.append(html)
        over = SheetMeasure(content_px=PRINT_HEIGHT_PX * 1.3, has_day_bar=True, has_name_line=True)
        return [over if len(calls) == 1 and i == 0 else FULL for i in range(len(LABELS))]

    provider = ScriptedProvider(text(good_plan()), text(good_week()), text(good_week()))
    res = go(provider, env, page_check="auto", page_measurer=measurer)
    assert res.ok and res.run.page_check == "ran" and len(calls) == 2
    assert "past one Letter page" in provider.requests[2].messages[-1]["content"]
    assert len(res.run.sheets) == len(LABELS)


def test_the_check_can_be_turned_off_or_be_unavailable(env, monkeypatch):  # noqa: F811
    res = go(ScriptedProvider(text(good_plan()), text(good_week())), env, page_check="off")
    assert res.ok and res.run.page_check == "off" and res.run.sheets == []
    monkeypatch.setattr("authoring.pipeline.chromium_measurer", lambda: None)
    res = go(ScriptedProvider(text(good_plan()), text(good_week())), env, page_check="auto")
    assert res.ok and res.run.page_check == "unavailable"


def test_real_chromium_measures_the_packet_when_installed():
    measurer = chromium_measurer()
    if measurer is None:
        pytest.skip("Playwright with Chromium is not installed")
    report = check_pages(WEEK, measurer)
    assert len(report.sheets) == len(LABELS)
    assert not [p for p in report.problems if "day bar" in p]
