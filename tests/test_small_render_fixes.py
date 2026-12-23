"""Small renderer and data fixes found in the sample weeks (graph key, ten frames, strips, grid)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from tests.authoring_fixtures import good_week
from weekdoc import WeekDoc
from weekdoc.kinds import parse_data
from weekdoc.render import render_packet
from worksheet_html_renderer import _singular, render_worksheet_html

GRAPH = {
    "title": "Who Came to the Feeder?",
    "symbol": "●",
    "per_symbol": 1,
    "unit_label": "birds",
    "rows": [{"label": "Cardinals", "symbols": 2}, {"label": "Jays", "symbols": 3}],
    "questions": [{"prompt": "How many jays came?"}],
}


@pytest.mark.parametrize(
    "plural, one",
    [
        ("birds", "bird"),
        ("puppies", "puppy"),
        ("boxes", "box"),
        ("glasses", "glass"),
        ("cups of water", "cups of water"),
        ("red apples", "red apple"),
        ("bus", "bus"),
    ],
)
def test_singular(plural, one):
    assert _singular(plural) == one


def test_the_graph_key_says_one_bird_not_one_birds():
    html = render_worksheet_html("pictographWorksheet", GRAPH, "Monday")
    assert "each ● = 1 bird<" in html
    many = render_worksheet_html("pictographWorksheet", dict(GRAPH, per_symbol=2), "Monday")
    assert "each ● = 2 birds<" in many
    named = dict(GRAPH, unit_label="geese", unit_singular="goose")
    assert "= 1 goose<" in render_worksheet_html("pictographWorksheet", named, "Monday")


def test_a_row_can_draw_its_own_symbol():
    data = dict(GRAPH, rows=[{"label": "Cardinals", "symbols": 2, "symbol": "♦"}, GRAPH["rows"][1]])
    parse_data("pictographWorksheet", data)
    html = render_worksheet_html("pictographWorksheet", data, "Monday")
    assert "♦♦</div>" in html and "●●●</div>" in html and "each picture = 1 bird" in html


def _ten(mode, *sums):
    data = {"title": "Ten Frames", "problems": [{"addend_a": a, "addend_b": b} for a, b in sums]}
    if mode:
        data["mode"] = mode
    return data


def test_make_ten_lines_print_only_where_there_is_ten_to_make():
    small = render_worksheet_html("tenFrameWorksheet", _ten(None, (2, 3), (4, 2)), "Monday")
    assert "Make ten:" not in small.split("</style>")[-1]
    mixed = render_worksheet_html("tenFrameWorksheet", _ten(None, (2, 3), (8, 5)), "Monday")
    assert mixed.split("</style>")[-1].count('class="tf-proof-label">Make ten:') == 1
    plain = render_worksheet_html("tenFrameWorksheet", _ten("add", (8, 5)), "Monday")
    assert 'class="tf-proof-label"' not in plain


def test_make_ten_mode_refuses_a_sum_within_ten():
    parse_data("tenFrameWorksheet", _ten("make_ten", (8, 5), (9, 9)))
    with pytest.raises(
        ValidationError, match=r"make_ten problems need a sum from 11 to 18 \(4 \+ 2\)"
    ):
        parse_data("tenFrameWorksheet", _ten("make_ten", (8, 5), (4, 2)))


def test_a_shaded_strip_asks_for_its_fraction_with_a_blank_and_no_piece_labels():
    data = {
        "strips": [
            {"denominator": 3, "fill_all": True, "color": "#9bc53d", "label": "thirds"},
            {"denominator": 3, "shade": [0, 1], "color": "#9bc53d", "label": "name it"},
        ]
    }
    html = render_worksheet_html("fractionStrips", data, "Monday")
    cut, named = html.split('class="fx-strip-row"')[1:]
    assert cut.count(">1/3<") == 3 and "fx-strip-blank" not in cut
    assert ">1/3<" not in named and 'class="fx-strip-blank"' in named
    assert "width:5.8in" in html  # room for the blank; both strips keep one length


def test_a_comparison_grid_with_no_instructions_says_what_to_write():
    w = good_week()
    w["days"][0]["worksheets"].append(
        {
            "id": "mon-9",
            "kind": "comparePairs",
            "data": {"pairs": [{"left": "1/2", "right": "1/4"}]},
            "answers": [{"item_ref": "pairs.0", "answer": ">"}],
        }
    )
    html = render_packet(WeekDoc.model_validate(w), "Zoe")
    assert '<div class="ws-instructions">Write &lt;, &gt; or = in each box.</div>' in html


def test_a_long_clue_on_a_drawing_page_still_leaves_room_to_write():
    """A clue that fills its column must not squeeze the answer line to nothing."""
    pytest.importorskip("playwright")
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    from worksheet_html_renderer import build_print_packet_html, render_worksheet_html

    long_clue = "a tall plant with thick branches where birds can hide and sleep at night"
    fragment = render_worksheet_html(
        "labeledDiagramWorksheet",
        {
            "title": "Draw a Backyard for Birds",
            "instructions": "Draw it, then write each part's name on its line.",
            "labels": [
                {"number": 1, "answer": "tree", "hint": long_clue},
                {"number": 2, "answer": "water dish", "hint": "where birds drink"},
            ],
        },
        "Friday",
    )
    html = build_print_packet_html([("Friday", fragment)]).replace("window.print()", "void 0")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 720, "height": 1000})
            page.emulate_media(media="print")
            page.set_content(html, wait_until="load")
            widths = page.eval_on_selector_all(
                ".ld-label-blank", "els => els.map(e => e.getBoundingClientRect().width)"
            )
            browser.close()
    except PlaywrightError:
        pytest.skip("Chromium is not installed")
    assert len(widths) == 2
    assert min(widths) >= 1.3 * 96
