"""render_week: packet, teacher guide, prep sheet, name substitution, CLI (M2.4)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.weekdoc import WeekDoc
from src.weekdoc.render import (
    RenderError,
    clean_name,
    render_packet,
    render_prep_sheet,
    render_teacher_guide,
    substitute_name,
)
from tests.weekdoc_fixtures import minimal_week

ROOT = Path(__file__).resolve().parents[1]


def _week(**patch) -> WeekDoc:
    data = minimal_week()
    data.update(patch)
    return WeekDoc.model_validate(data)


def _with_fill_in() -> WeekDoc:
    data = minimal_week()
    data["days"][0]["worksheets"].append(
        {
            "id": "mon-fib",
            "kind": "fillInBlankWorksheet",
            "data": {
                "title": "Fill",
                "segments": [{"text": "The"}, {"gap": 1}, {"text": "and"}, {"gap": 2}],
                "word_bank": ["sun", "rain", "wind", "snow", "hail", "fog"],
            },
        }
    )
    return WeekDoc.model_validate(data)


def test_name_token_is_substituted_everywhere():
    week = _week()
    for fn in (render_packet, render_teacher_guide, render_prep_sheet):
        html = fn(week, "Zoe")
        assert "{{student_name}}" not in html
    assert "Tiny Week for Zoe" in render_packet(week, "Zoe")
    assert "Hello Zoe" in render_packet(week, "Zoe")


def test_missing_name_falls_back_to_generic_phrase():
    assert "Tiny Week for your child" in render_packet(_week(), None)
    assert clean_name("   ") == "your child"


def test_name_is_escaped_not_injected():
    html = render_packet(_week(), "<b>Zoe</b>")
    assert "<b>Zoe</b>" not in html and "&lt;b&gt;Zoe&lt;/b&gt;" in html


def test_name_written_by_the_model_is_escaped_like_any_text():
    data = minimal_week()
    data["days"][0]["worksheets"][0]["data"]["text"] = "<img src=x onerror=alert(1)> Zoe"
    html = render_packet(WeekDoc.model_validate(data), "Zoe")
    assert "<img" not in html and "&lt;img" in html


@pytest.mark.parametrize("bad", ["x" * 41, "Zo\ne"])
def test_invalid_names_are_rejected(bad):
    with pytest.raises(RenderError):
        clean_name(bad)


def test_substitute_name_walks_nested_structures():
    out = substitute_name({"a": ["Hi {{ student_name }}", {"b": "{{student_name}}"}], "n": 3}, "Al")
    assert out == {"a": ["Hi Al", {"b": "Al"}], "n": 3}


def test_render_is_byte_identical_across_runs_even_with_shuffled_word_banks():
    week = _with_fill_in()
    assert render_packet(week, "Zoe") == render_packet(week, "Zoe")


def test_render_does_not_disturb_global_random_state():
    import random

    random.seed(5)
    expected = random.random()
    random.seed(5)
    render_packet(_with_fill_in(), "Zoe")
    assert random.random() == expected


def test_guide_markup_and_entities():
    html = render_teacher_guide(_week(), "Zoe")
    assert "<strong>Q1:</strong> warms it." in html
    data = minimal_week()
    data["teacher_guide"]["arc"] = "Sun &rarr; Rain & <script>"
    html = render_teacher_guide(WeekDoc.model_validate(data), "Zoe")
    assert "Sun &rarr; Rain &amp; &lt;script&gt;" in html


def _guide_saying(text: str) -> str:
    """The guide of a week with a titled page, a labelled card and an unnamed page, saying text."""
    data = minimal_week()
    two = {"operand_one": 1, "operand_two": 2}
    data["days"][0]["worksheets"] = [
        {"id": "mon-1", "kind": "twoOperandWorksheet", "data": {"title": "Add", "problems": [two]}},
        {"id": "mon-2", "kind": "doingCard", "data": {"label": "Try it", "text": "Pull a box."}},
        {"id": "mon-3", "kind": "storyPanel", "data": {"who": "Zara", "text": "Hi"}},
        {"id": "push-pull", "kind": "storyPanel", "data": {"who": "Zara", "text": "Hi"}},
    ]
    data["teacher_guide"]["days"][0]["blocks"] = [
        {"heading": text},
        {"style": "answer", "paragraphs": [text]},
    ]
    html = render_teacher_guide(WeekDoc.model_validate(data), "Zoe")
    heading = html.split("<h3>")[1].split("</h3>")[0]
    assert f"<p>{heading}</p>" in html  # headings and paragraphs read the same
    return heading


def test_guide_says_how_the_week_builds():
    data = minimal_week()
    data["teacher_guide"]["arc"] = "Sun, then rain"
    html = render_teacher_guide(WeekDoc.model_validate(data), "Zoe")
    assert "<strong>How the week builds:</strong> Sun, then rain" in html
    assert "Causal" not in html


@pytest.mark.parametrize(
    "written, printed",
    [
        ("mon-1 (reading)", "“Add” (reading)"),
        ("**Mon-1:** 3", "<strong>“Add”:</strong> 3"),
        ("Do mon-1, then mon-2.", "Do “Add”, then “Try it”."),
        ("mon-1/mon-2", "“Add”/“Try it”"),
        # The title is already there: say it once.
        ("Add (mon-1)", "“Add”"),
        ("mon-1 (Add)", "“Add”"),
        ("mon-1: Add", "“Add”"),
        ("“mon-1” first", "“Add” first"),
        ('"mon-1" first', "“Add” first"),
        ("mon-1 (twoOperandWorksheet)", "“Add”"),
        # A block with no title is named by the sheet it prints on: a story panel is not a sheet
        # of its own, so it sits at the foot of Monday's first page.
        ("mon-3 (story)", "Monday page 1 (story)"),
    ],
)
def test_guide_names_pages_by_title_not_id(written, printed):
    assert _guide_saying(written) == printed


@pytest.mark.parametrize(
    "text",
    [
        "mon-9 is not a page",  # unknown id: nothing to name it by
        "mon-12 and x-mon-1 and mon-1-a",
        "a push-pull toy",  # an id, but also ordinary words
        "Mon-Fri, 10 - 1 = 9",
    ],
)
def test_guide_leaves_text_that_only_looks_like_an_id(text):
    assert _guide_saying(text) == text


def test_prep_sheet_lists_every_check():
    html = render_prep_sheet(_week(), "Zoe")
    assert "Ask what the sun does." in html and "Says it warms the ground." in html
    assert html.count(chr(34).join(["class=", "pc-card", ""])) == 1


def test_a_week_with_a_kind_the_renderer_cannot_draw_fails_loudly(monkeypatch):
    import src.weekdoc.render as render

    monkeypatch.setattr(render._r, "render_worksheet_html", lambda *a, **k: None)
    with pytest.raises(RenderError, match="rendered nothing"):
        render_packet(_week(), "Zoe")


def test_cli_writes_three_files(tmp_path):
    src = tmp_path / "tiny.json"
    src.write_text(json.dumps(minimal_week()))
    out = tmp_path / "out"
    r = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "render_week.py"),
            str(src),
            "--name",
            "Zoe",
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    assert sorted(p.name for p in out.iterdir()) == [
        "tiny_packet.html",
        "tiny_prep_sheet.html",
        "tiny_teacher_guide.html",
    ]
    assert "Tiny Week for Zoe" in (out / "tiny_packet.html").read_text()


# ── What to gather, and what to say (hand-off fix 7) ────────────────────────


def _two_day_week(**week_fields) -> dict:
    data = minimal_week()
    tue = {
        "day": "Tuesday",
        "title": "Next",
        "standards": ["VA.SCIENCE.K.k.6"],
        "worksheets": [{"id": "tue-1", "kind": "storyPanel", "data": {"who": "Z", "text": "Hi"}}],
    }
    data["days"].append(tue)
    data["teacher_guide"]["days"].append(
        {
            "day": "Tuesday",
            "title": "Next",
            "blocks": [{"style": "answer", "paragraphs": ["Q1: yes."]}],
        }
    )
    data.update(week_fields)
    return data


def _gathering_week() -> WeekDoc:
    data = _two_day_week(materials=["Crayons", "Scissors"])
    data["days"][0]["materials"] = ["scissors", "A cup of water", "Tape & <glue>"]
    data["days"][1]["materials"] = ["a cup of water", "A flashlight"]
    return WeekDoc.model_validate(data)


def test_a_week_without_materials_or_say_renders_as_before():
    week = _week()
    assert "Gather" not in render_prep_sheet(week, "Zoe")
    guide = render_teacher_guide(week, "Zoe")
    assert "Gather" not in guide and ".say" not in guide


def test_prep_sheet_opens_with_one_gather_list_saying_which_day_needs_what():
    html = render_prep_sheet(_gathering_week(), "Zoe")
    assert "Gather before Monday" in html
    gather = html.split("Gather before Monday")[1].split('class="pc-card"')[0]
    assert html.index("Gather before Monday") < html.index("Run each check")
    # one line per thing, whatever its case; week-wide things say so
    assert gather.count("pc-gather-item") == 5
    assert gather.lower().count("scissors") == 1 and gather.lower().count("cup of water") == 1
    assert "Crayons" in gather and "all week" in gather
    assert "A cup of water" in gather and "Monday, Tuesday" in gather
    assert "A flashlight" in gather and "Tuesday" in gather
    assert "Tape &amp; &lt;glue&gt;" in gather
    assert "text-transform: uppercase" not in html.split("pc-gather")[1].split("</style>")[0]


def test_guide_lists_what_to_gather_at_the_top_of_each_day():
    html = render_teacher_guide(_gathering_week(), "Zoe")
    monday = html.split("Monday — Start</h2>")[1].split("<h2")[0]
    first = monday.strip().splitlines()[0]
    assert first.startswith('<p class="gather">') and "A cup of water" in first
    assert "Tape &amp; &lt;glue&gt;" in first
    tuesday = html.split("Tuesday — Next</h2>")[1]
    assert tuesday.strip().splitlines()[0].startswith('<p class="gather">')
    assert "A flashlight" in tuesday.strip().splitlines()[0]
    assert "Gather for the week:</strong> Crayons, Scissors" in html


def test_say_block_is_plain_quoted_text_not_an_answer_box():
    data = minimal_week()
    data["teacher_guide"]["days"][0]["blocks"] = [
        {"heading": "What to say"},
        {
            "style": "say",
            "paragraphs": ["Today we watch the sun.", "Before the sort: “Act it out.”"],
        },
        {"style": "answer", "paragraphs": ["Q1: warms it."]},
    ]
    html = render_teacher_guide(WeekDoc.model_validate(data), "Zoe")
    block = html.split('<div class="say">')[1].split("</div>")[0]
    assert "<p>“Today we watch the sun.”</p>" in block
    assert "<p>Before the sort: “Act it out.”</p>" in block
    assert html.count('class="answer-box') == 1  # only the real answer block
    css = html.split(".say")[1].split("}")[0]
    assert "background" not in css and "border" not in css


@pytest.mark.parametrize(
    "line, printed",
    [
        ("Let's look up at the sky.", "“Let's look up at the sky.”"),
        ("Today we’ll pour water.", "“Today we’ll pour water.”"),
        ("Before the sort: “Act it out.”", "Before the sort: “Act it out.”"),
        ('Start: "Watch this."', 'Start: "Watch this."'),
    ],
)
def test_an_apostrophe_does_not_count_as_a_quotation_mark(line, printed):
    data = minimal_week()
    data["teacher_guide"]["days"][0]["blocks"].append({"style": "say", "paragraphs": [line]})
    html = render_teacher_guide(WeekDoc.model_validate(data), "Zoe")
    assert f"<p>{printed}</p>" in html.split('<div class="say">')[1]
