"""Pages that are cut, numbered or drawn on print captions and space that fit what they ask."""

from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from weekdoc.kinds import parse_data
from weekdoc.render import packet_sheets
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


# ── rows and blanks a child can write in ──


def packet_sheet(kind: str, data: dict, *foot: tuple[str, dict]) -> str:
    """The one sheet a page and the blocks after it print on, through the hosted renderer."""
    page = {"title": "A page", "instructions": "Fill it in.", **data}
    blocks = [(kind, page), *foot]
    worksheets = [{"id": f"mon-{i}", "kind": k, "data": d} for i, (k, d) in enumerate(blocks)]
    ((_day, html, _label),) = packet_sheets({"days": [{"day": "Monday", "worksheets": worksheets}]})
    return html


def row_height(html: str) -> float | None:
    m = re.search(r'<td style="height:([\d.]+)in;"></td>', html)
    return float(m[1]) if m else None


CHART = {"columns": ["Watch", "Landings"]}


def test_t_chart_rows_are_tall_enough_for_a_kindergartner_when_there_is_room():
    assert row_height(packet_sheet("tChartWorksheet", {**CHART, "row_count": 5})) == 0.5
    card = ("doingCard", {"label": "Blocks", "text": "Make five rows of blocks. " * 8})
    assert row_height(packet_sheet("tChartWorksheet", {**CHART, "row_count": 5}, card)) == 0.5


def test_t_chart_rows_give_way_to_what_else_is_on_the_sheet():
    words = [f"a fairly long clue to place, number {i}" for i in range(24)]
    full = {**CHART, "row_count": 12, "word_bank": words}
    cards = [("doingCard", {"label": "Try it", "text": "Count the birds again. " * 30})] * 2
    alone, crowded = (
        row_height(packet_sheet("tChartWorksheet", full, *foot)) for foot in ([], cards)
    )
    assert crowded is None  # the rows it always had: 0.25 in
    assert 0.25 < alone < 0.5
    # A block whose height can't be told from its words leaves the rows as they were.
    ruler = ("calibrationRuler", {"inches": 6})
    assert row_height(packet_sheet("tChartWorksheet", {**CHART, "row_count": 5}, ruler)) is None


def test_a_t_chart_outside_a_hosted_week_prints_as_before():
    html = render_worksheet_html("tChartWorksheet", {**CHART, "row_count": 3}, "Monday")
    assert html.count("<td></td>") == 6 and row_height(html) is None


GRIDS = {"grids": [{"cols": 2, "rows": 1, "shaded": [0], "caption": "A1"}, {"cols": 4, "rows": 1}]}
BLANK = 'class="fx-area-blank"'


def test_a_page_that_asks_for_the_fraction_prints_a_blank_by_each_shaded_grid():
    ask = {**GRIDS, "instructions": "Write the shaded fraction of each same-size floor."}
    html = packet_sheet("fractionArea", ask)
    assert html.count(BLANK) == 1  # the unshaded grid is for the child to shade
    assert re.search(r"A1</span>\s*<span " + BLANK, html)
    no_caption = {**ask, "grids": [{"cols": 2, "rows": 1, "shaded": [0]}]}
    assert packet_sheet("fractionArea", no_caption).count(BLANK) == 1


@pytest.mark.parametrize(
    "data",
    [
        {**GRIDS, "instructions": "Circle the shapes cut into equal parts."},
        {
            "instructions": "Write the fraction.",
            "grids": [{"cols": 2, "rows": 1, "shaded": [0], "caption": "A ____"}],
        },
    ],
)
def test_no_blank_is_added_when_none_is_asked_for_or_the_caption_has_one(data):
    assert BLANK not in packet_sheet("fractionArea", data)


def test_blanks_never_cost_a_full_page_its_one_sheet():
    grids = [{"cols": 2, "rows": 1, "shaded": [0], "caption": f"{i}"} for i in range(6)]
    page = {"instructions": "Write the fraction.", "grids": grids}
    assert packet_sheet("fractionArea", {**page, "size_in": 2}).count(BLANK) == 6
    assert BLANK not in packet_sheet("fractionArea", {**page, "size_in": 2.7})


def test_a_fraction_grid_outside_a_hosted_week_prints_as_before():
    html = render_worksheet_html("fractionArea", GRIDS, "")
    assert BLANK not in html and '<div class="fx-caption">A1</div>' in html
