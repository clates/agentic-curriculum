"""A worksheet page names its day once and prints its title once."""

from __future__ import annotations

import html
import re

import pytest

from src.worksheet_html_renderer import HTML_SUPPORTED_KINDS, render_page, render_worksheet_html
from tests.test_weekdoc_kinds_classification import CASES as CLASSIFICATION
from tests.test_weekdoc_kinds_comprehension import CASES as COMPREHENSION
from tests.test_weekdoc_kinds_graphs import CASES as GRAPHS
from tests.test_weekdoc_kinds_handwriting import CASES as HANDWRITING
from tests.test_weekdoc_kinds_math import CASES as MATH
from tests.test_weekdoc_kinds_ordered import CASES as ORDERED
from tests.test_weekdoc_kinds_pictures import CASES as PICTURES
from tests.test_weekdoc_kinds_visual import SAMPLES as VISUAL

SAMPLES = {
    **COMPREHENSION,
    **CLASSIFICATION,
    **ORDERED,
    **PICTURES,
    **MATH,
    **GRAPHS,
    **HANDWRITING,
    **VISUAL,
}
# Whole worksheets have a page head; content blocks (storyPanel, taskList, ...) don't.
SHEET_KINDS = sorted(k for k in HTML_SUPPORTED_KINDS if k.endswith("Worksheet"))
TITLE = "Zebra Crossing"


def _text(fragment: str) -> str:
    fragment = re.sub(r"<style>.*?</style>", "", fragment, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", "\n", fragment))


def _render(kind: str, title: str, day: str) -> str:
    return _text(render_worksheet_html(kind, {**SAMPLES.get(kind, {}), "title": title}, day))


@pytest.mark.parametrize("kind", SHEET_KINDS)
@pytest.mark.parametrize("title", [TITLE, f"Wednesday: {TITLE}", f"Wednesday — {TITLE}"])
def test_day_and_title_each_show_once(kind, title):
    text = _render(kind, title, "Wednesday")
    assert text.count(TITLE) == 1
    assert text.count("Wednesday") == 1


@pytest.mark.parametrize("kind", SHEET_KINDS)
def test_without_a_day_label_the_title_is_printed_as_written(kind):
    text = _render(kind, f"Wednesday: {TITLE}", "")
    assert text.count(f"Wednesday: {TITLE}") == 1


@pytest.mark.parametrize(
    "title", ["Wednesday's Weather", "Wednesday-Night Stars", "Monday: Review", "Wednesday"]
)
def test_only_this_days_own_prefix_is_dropped(title):
    assert title in _render("readingWorksheet", title, "Wednesday")


def test_blocks_keep_their_title_because_they_show_no_day():
    page = render_worksheet_html(
        "speedMath", {"title": f"Wednesday: {TITLE}", "problems": ["1 + 1"]}, "Wednesday"
    )
    assert f"Wednesday: {TITLE}" in _text(page)


def test_journal_page_prints_its_title_once():
    page = render_page(
        [("noteBox", {"text": "Hi"})],
        {"day_label": "Wednesday", "day_index": 3, "title": TITLE},
        layout="journal",
    )
    assert _text(page).count(TITLE) == 1
