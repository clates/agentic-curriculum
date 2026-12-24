"""Pages that are cut, numbered or drawn on print captions and space that fit what they ask."""

from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from weekdoc.kinds import parse_data
from worksheet_html_renderer import render_worksheet_html

TILES = ["soil", "beak", "bird", "sun", "seed", "bush"]
WRITE_CAPTION = "Word Bank — write each word in the correct box above:"


def sort_page(instructions=None, **more) -> str:
    data = {"title": "First Sounds", "categories": ["B", "S"], "tiles": TILES, **more}
    if instructions is not None:
        data["instructions"] = instructions
    return render_worksheet_html("wordSortWorksheet", data, "Tuesday")


@pytest.mark.parametrize(
    "instructions",
    [
        "Cut out the tiles and put each one under B or S after your grown-up says the word.",
        "Cut out the words. Sort each one, then glue it down.",
        "Cut out the tiles. You don’t need to write the words.",
    ],
)
def test_a_cut_out_sort_says_so_and_prints_tiles_and_boxes_a_small_child_can_use(instructions):
    html = sort_page(instructions)
    assert "write each word" not in html
    assert "Cut out each piece and put it in its box above:" in html
    assert html.count('class="ws-tile ws-tile-cut"') == len(TILES)
    assert 'class="ws-category ws-category-cut"' in html


def test_a_cut_out_phrase_is_never_wider_than_the_box_it_goes_in():
    phrases = [f"Has oceans of liquid water on its surface {i}" for i in range(9)]
    boxes = ["Sun", "Earth", "Moon"]
    html = sort_page("Cut out the clues.", categories=boxes, tiles=phrases, columns=3)
    widest = float(re.search(r"max-width:([\d.]+)in", html)[1])
    assert 1.5 <= widest <= 7.5 / 3 - 0.3
    height = float(re.search(r"ws-category-cut\"[^>]*min-height:([\d.]+)in", html)[1])
    assert height >= 4 * 0.6  # its three tiles and one more, one above the other


@pytest.mark.parametrize(
    "instructions",
    [
        None,
        "Read each action. Write it under Push or Pull.",
        "Write each word in its box. Don’t cut the page.",
        "Cut or write each word into the correct category.",
    ],
)
def test_a_sort_the_child_writes_prints_as_before(instructions):
    html = sort_page(instructions)
    assert WRITE_CAPTION in html
    assert "ws-tile-cut" not in html and "ws-category-cut" not in html


def sequence(instructions=None) -> str:
    data = {"title": "Order", "activity_name": "Egg to frog", "steps": [{"text": "a"}] * 3}
    if instructions is not None:
        data["instructions"] = instructions
    return render_worksheet_html("sequencingWorksheet", data, "Friday")


def test_a_sequence_that_is_only_numbered_prints_no_cut_line():
    html = sequence("Write 1 to 3 to put the stages in order.")
    assert "Cut here" not in html and "seq-card-number" in html


@pytest.mark.parametrize("instructions", [None, "Cut out the cards and paste them in order."])
def test_a_sequence_that_is_cut_out_keeps_its_cut_line(instructions):
    html = sequence(instructions)
    assert "Cut here" in html and 'class="seq-card"' in html


def tasks(**task) -> str:
    return render_worksheet_html(
        "taskList", {"tasks": [{"prompt": "Draw a yard.", **task}]}, "Friday"
    )


def test_a_drawing_task_prints_a_blank_box_of_its_height():
    html = tasks(drawing_height_in=2.5, response_lines=1)
    assert '<div class="fx-draw" style="height:2.5in;' in html
    assert html.index("fx-draw") < html.index("answer-line")
    assert "fx-draw" not in tasks(response_lines=2)


def test_a_drawing_box_is_a_size_that_fits_a_page():
    task = {"prompt": "Draw a yard."}
    parse_data("taskList", {"tasks": [{**task, "drawing_height_in": 7}]})
    for bad in (0.2, 9):
        with pytest.raises(ValidationError):
            parse_data("taskList", {"tasks": [{**task, "drawing_height_in": bad}]})
