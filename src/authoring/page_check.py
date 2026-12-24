"""Render-and-measure check: print every sheet of a week in a real browser and look at it.

The gate (``gate.py``) checks the week as data. It cannot see a page: whether a sheet runs past
one Letter page, whether it is nearly empty, or whether it printed without its day bar and name
line. This module renders the packet with the live renderer, lays it out in headless Chromium
with print styles (the browser families print from), and measures each sheet.

Chromium comes from Playwright (``pip install playwright`` and ``playwright install chromium``).
Neither is a hard dependency: ``chromium_measurer()`` returns None when either is missing, and
the caller decides what that means (see ``PAGE_CHECK`` in ``pipeline.py``). Measuring is
deterministic and makes no model call.

Numbers. A Letter sheet with the packet's ``@page`` margins (0.45 in top and bottom, 0.5 in at
the sides) has a printable area of 7.5 x 10.1 in, which is 720 x 969.6 CSS pixels. A sheet whose
content runs more than ``OVERFLOW_TOLERANCE_PX`` past that prints a second sheet. A sheet whose
content stops above ``NEAR_BLANK_SHARE`` of the height is mostly empty paper: a warning, never a
repair, because a rewrite of a sound page costs a call and can break something else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from weekdoc import WeekDoc
from weekdoc.render import draw_worksheet, packet_sheet_days, render_packet

from .gate import Problem

PX_PER_IN = 96
PRINT_WIDTH_PX = int(7.5 * PX_PER_IN)  # 8.5 in less 0.5 in each side
PRINT_HEIGHT_PX = 10.1 * PX_PER_IN  # 11 in less 0.45 in top and bottom
OVERFLOW_TOLERANCE_PX = 12  # rounding and a trailing margin, not a line of text
NEAR_BLANK_SHARE = 0.40


@dataclass(frozen=True)
class SheetMeasure:
    """What the browser saw on one ``div.page``."""

    content_px: float  # from the sheet's top to the bottom of its lowest visible element
    has_day_bar: bool
    has_name_line: bool


class Measurer(Protocol):
    def __call__(self, html: str) -> list[SheetMeasure]: ...


# Runs in the page. Content height is the lowest bottom edge of any visible element inside the
# sheet, so a drawing box or answer lines count (they are the child's space) and the sheet's own
# padding does not.
_MEASURE_JS = """
() => Array.from(document.querySelectorAll('div.page')).map(page => {
  const top = page.getBoundingClientRect().top;
  let bottom = top;
  for (const el of page.querySelectorAll('*')) {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) bottom = Math.max(bottom, r.bottom);
  }
  return {
    content_px: bottom - top,
    has_day_bar: !!page.querySelector('.day-header'),
    has_name_line: page.textContent.includes('Name:'),
  };
})
"""


def chromium_measurer() -> Measurer | None:
    """A measurer backed by headless Chromium, or None when Playwright or Chromium is missing."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None

    def measure(html: str) -> list[SheetMeasure]:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": PRINT_WIDTH_PX, "height": 1000})
                page.emulate_media(media="print")
                # The packet opens the print dialog on load; a headless check must not wait on it.
                page.set_content(html.replace("window.print()", "void 0"), wait_until="load")
                return [SheetMeasure(**m) for m in page.evaluate(_MEASURE_JS)]
            finally:
                browser.close()

    try:  # launching proves Chromium is installed; a missing browser is "unavailable"
        with sync_playwright() as pw:
            pw.chromium.launch().close()
    except PlaywrightError:
        return None
    return measure


def chromium_screenshotter() -> Callable[[str], list[bytes]] | None:
    """Pictures of each printed sheet (PNG, print styles, 7.5 in wide), for the page review
    (``review.py``). None when Playwright or Chromium is missing."""
    if chromium_measurer() is None:
        return None
    from playwright.sync_api import sync_playwright

    def shoot(html: str) -> list[bytes]:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": PRINT_WIDTH_PX, "height": 1000})
                page.emulate_media(media="print")
                page.set_content(html.replace("window.print()", "void 0"), wait_until="load")
                return [
                    sheet.screenshot(type="png") for sheet in page.query_selector_all("div.page")
                ]
            finally:
                browser.close()

    return shoot


@dataclass
class PageReport:
    """Problems send the week back for a rewrite; warnings go on the run record. ``located`` is
    ``problems`` with the day each is on (see ``gate.Problem``)."""

    problems: list[str]
    warnings: list[str]
    sheets: list[dict]
    located: list[Problem] = field(default_factory=list)


def _undrawable(week: WeekDoc) -> list[Problem]:
    """The worksheets whose pages can't be drawn, as problems for the author to fix."""
    out = []
    for i, d in enumerate(week.days):
        for ws in d.worksheets:
            try:
                draw_worksheet(ws.kind, ws.data, d.day, ws.id)
            except Exception as exc:
                text = (
                    f"{d.day} worksheet {ws.id} ({ws.kind}) can't be drawn "
                    f"({type(exc).__name__}: {str(exc)[:120]}); change its data"
                )
                out.append(Problem(text, i))
    return out


def check_pages(week: WeekDoc, measurer: Measurer) -> PageReport:
    """Print and measure every sheet. A page that can't be drawn at all is a problem like any
    other: it goes back to the author and never ends the run."""
    try:
        printed = packet_sheet_days(week)
        html = render_packet(week, None)
    except Exception as exc:
        located = _undrawable(week) or [
            Problem(f"the packet can't be drawn ({type(exc).__name__}: {str(exc)[:120]})")
        ]
        return PageReport([p.text for p in located], [], [], located)
    labels = [label for _day, _html, label in printed]
    day_index = {d.day: i for i, d in enumerate(week.days)}
    measures = measurer(html)
    if len(measures) != len(labels):
        raise RuntimeError(f"measured {len(measures)} sheets but the packet has {len(labels)}")
    problems: list[str] = []
    located: list[Problem] = []
    warnings: list[str] = []
    sheets: list[dict] = []
    for (day, _html, label), m in zip(printed, measures, strict=True):
        found = len(problems)
        share = m.content_px / PRINT_HEIGHT_PX
        sheets.append({"sheet": label, "filled": round(share, 2)})
        over_in = (m.content_px - PRINT_HEIGHT_PX) / PX_PER_IN
        if m.content_px > PRINT_HEIGHT_PX + OVERFLOW_TOLERANCE_PX:
            problems.append(
                f"{label} runs {over_in:.1f} in past one Letter page; cut it (fewer items, a "
                "shorter passage or fewer answer lines) so it prints on one sheet"
            )
        if not (m.has_day_bar and m.has_name_line):
            problems.append(
                f"{label} printed without its day bar or name line; give it a title and "
                "instructions"
            )
        if share < NEAR_BLANK_SHARE:
            warnings.append(
                f"{label} fills only {share:.0%} of its sheet; give the child more to do there, "
                "or join it to another page"
            )
        located += [Problem(text, day_index.get(day)) for text in problems[found:]]
    return PageReport(problems, warnings, sheets, located)


def make_page_check(measurer: Measurer) -> Callable[[WeekDoc], str | None]:
    """A ``check`` hook for generate_structured: overflow and missing heads become repair
    feedback. Near-blank sheets are only warnings (``check_pages``)."""

    def check(week: WeekDoc) -> str | None:
        report = check_pages(week, measurer)
        return "; ".join(report.problems) or None

    return check
