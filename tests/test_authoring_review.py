"""Page review: findings ride on the run record as warnings and never fail the week."""

from __future__ import annotations

import json

from authoring import author_week
from llm import LLMClient
from llm.errors import LLMAuthError
from tests.authoring_fixtures import STANDARDS, good_plan, good_week, text
from tests.llm_provider_fakes import ScriptedProvider
from tests.test_authoring_pipeline import ENV, STUDENT, TENANT, env  # noqa: F401
from weekdoc import WeekDoc
from weekdoc.render import packet_sheet_labels

REVIEW_ENV = {
    **ENV,
    "LLM_MODEL_REVIEW": "anthropic/claude-haiku-4.5",
    "LLM_FALLBACK_MODEL_REVIEW": "",
}
NO_PAGE_PROBLEMS = json.dumps({"findings": []})
BLUE = json.dumps(
    {
        "findings": [
            {
                "sheet": "Monday “Monday math”",
                "problem": "There is nowhere to write the answers.",
                "severity": "blocks the child",
            }
        ]
    }
)


def run(provider, **kw):
    client = LLMClient(provider, env=REVIEW_ENV, sleep=lambda _s: None)
    return author_week(
        TENANT, STUDENT, "Weather", STANDARDS, student_id="stu_1", client=client, **kw
    )


def test_the_page_review_sends_each_days_sheets_as_pictures(env):  # noqa: F811
    labels = packet_sheet_labels(WeekDoc.model_validate(good_week()))
    shots: list[str] = []

    def shooter(html: str) -> list[bytes]:
        shots.append(html)
        return [b"png-%d" % i for i in range(len(labels))]

    days = 5
    provider = ScriptedProvider(
        text(good_plan()),
        text(good_week()),
        BLUE,
        *[NO_PAGE_PROBLEMS] * (days - 1),
    )
    res = run(provider, review="flag", review_screenshotter=shooter)
    assert res.ok and res.run.review == "ran" and len(shots) == 1
    assert res.run.warnings[-1] == (
        "Page review (blocks the child): Monday “Monday math”: There is nowhere to write the answers."
    )
    monday = provider.requests[2].messages[1]["content"]
    images = [p for p in monday if p["type"] == "image_url"]
    assert len(images) == sum(1 for lab in labels if lab.startswith("Monday "))
    assert images[0]["image_url"]["url"].startswith("data:image/png;base64,")


def test_a_failed_review_is_recorded_and_the_week_is_kept(env, monkeypatch):  # noqa: F811
    def shooter(html):
        return [b"png"] * len(packet_sheet_labels(WeekDoc.model_validate(good_week())))

    provider = ScriptedProvider(text(good_plan()), text(good_week()), LLMAuthError("no"))
    res = run(provider, review="flag", review_screenshotter=shooter)
    assert res.ok and res.saved and res.run.review == "failed"
    assert res.run.review_errors[0].startswith("page review: LLMAuthError")
    # No browser for the page pictures, even where Playwright's Chromium is installed.
    monkeypatch.setattr("authoring.pipeline.chromium_screenshotter", lambda: None)
    res = run(ScriptedProvider(text(good_plan()), text(good_week())), review="flag")
    assert res.ok and res.run.review == "failed" and "no browser" in res.run.review_errors[0]


def test_the_old_text_only_setting_makes_no_call(env):  # noqa: F811
    provider = ScriptedProvider(text(good_plan()), text(good_week()))
    res = run(provider, review="facts")  # the fact audit does that now
    assert res.ok and res.run.review == "off" and len(provider.requests) == 2


def test_the_review_is_off_when_asked(env):  # noqa: F811
    provider = ScriptedProvider(text(good_plan()), text(good_week()))
    res = run(provider, review="off")
    assert res.ok and res.run.review == "off" and len(provider.requests) == 2
