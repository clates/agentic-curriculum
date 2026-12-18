"""Printed pages follow design rules 1 (no eyebrows) and 4 (no purple)."""

from __future__ import annotations

import colorsys
import re

import pytest

from src import worksheet_html_renderer as renderer
from src.weekdoc.render import _GUIDE_CSS
from src.worksheet_layouts import JOURNAL_CSS

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday")
STYLES = {
    "worksheets": renderer._CSS,
    "blocks": renderer._BLOCK_CSS,
    "letter": renderer._LETTER_CSS,
    "prep sheet": renderer._PREP_CSS,
    "journal": JOURNAL_CSS,
    "teacher guide": _GUIDE_CSS,
}
# Uppercase text that doesn't sit above a heading or a card's content.
NOT_EYEBROWS = {
    ".jr-rail-text",  # the day, running up the page's spine
    ".jr-status-label",  # beside the status bar, on the same line
    ".fx-logo-cap",  # caption under a logo
}


def _is_purple(colour: str) -> bool:
    r, g, b = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    hue = colorsys.rgb_to_hls(r, g, b)[0] * 360
    return 240 <= hue <= 320 and max(r, g, b) - min(r, g, b) > 0.05  # near-greys don't count


def _lightness(colour: str) -> float:
    """CIE L*: how dark the colour comes out of a black-and-white printer."""
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    y = sum(w * c for w, c in zip((0.2126, 0.7152, 0.0722), linear, strict=True))
    return 116 * y ** (1 / 3) - 16


@pytest.mark.parametrize("name", STYLES)
def test_no_eyebrow_labels(name):
    css = re.sub(r"/\*.*?\*/", "", STYLES[name], flags=re.S)
    found = {
        selector.strip()
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        if "uppercase" in body
        # The day bar is the page's heading strip; its label is reworked with the title.
        and not selector.strip().endswith("day-header-label")
    }
    assert found <= NOT_EYEBROWS


@pytest.mark.parametrize("name", STYLES)
def test_no_purple_in_print_styles(name):
    assert [c for c in re.findall(r"#[0-9a-fA-F]{6}\b", STYLES[name]) if _is_purple(c)] == []


def test_no_purple_day_or_default_shading():
    colours = [c for pair in renderer._DAY_PALETTE.values() for c in pair]
    shaded = renderer.render_worksheet_html("fractionArea", {"grids": [{"shaded": [0]}]})
    colours += re.findall(r"#[0-9a-fA-F]{6}\b", shaded)
    assert [c for c in colours if _is_purple(c)] == []


def test_wednesday_is_told_apart_in_greyscale_and_reads_under_white_text():
    shades = {day: _lightness(renderer.get_day_palette(day)[0]) for day in DAYS}
    wednesday = shades.pop("wednesday")
    # The old purple was 1.1 from Friday's teal.
    assert min(abs(wednesday - other) for other in shades.values()) >= 4
    assert wednesday < 50  # at least 4.5:1 against white


def test_guide_uses_the_same_day_colours_as_the_packet():
    for day, short in (("tuesday", "tue"), ("wednesday", "wed"), ("thursday", "thu")):
        primary = renderer.get_day_palette(day)[0]
        assert f"h2.{short} {{ background: {primary}; }}" in _GUIDE_CSS
        assert re.search(rf"\.answer-box\.{short} {{[^}}]*border-color: {primary};", _GUIDE_CSS)
