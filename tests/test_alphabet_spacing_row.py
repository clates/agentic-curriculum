"""The letter spacing row on an alphabet sheet fits inside the 7.5in printed sheet.

It was eight nowrap pairs of blanks with no break between them and a 34px gap after each, about
830px on a 720px sheet, so the row ran off the right edge on paper and scrolled sideways on a
phone. The pairs now share the row's width instead.
"""

from __future__ import annotations

import re

from worksheet_html_renderer import _CSS, render_worksheet_html


def _rule(selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", _CSS)
    assert match, selector
    return match.group(1)


def test_spacing_pairs_share_the_row_width_instead_of_fixed_gaps():
    row = _rule(".abc-spacing-row")
    assert "display: flex" in row and "justify-content: space-between" in row
    assert "margin-right" not in _rule(".abc-spacing-row span")


def test_alphabet_sheet_still_prints_eight_spacing_pairs():
    html = render_worksheet_html("alphabetWorksheet", {"letter": "b"}, "")
    row = re.search(r'<div class="abc-spacing-row">(.*?)</div>', html).group(1)
    assert row.count("<span>") == 8
