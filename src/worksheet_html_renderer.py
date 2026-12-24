"""
worksheet_html_renderer.py

Renders worksheet content as self-contained HTML suitable for browser
printing.  Each worksheet type accepts a plain dict of data (matching the
shape validated by the corresponding Pydantic model) and returns an HTML
fragment (no <html>/<body> wrapper).

Top-level helpers:
  render_worksheet_html(kind, data, day_label) -> str | None
  build_print_packet_html(pages)               -> str   (full printable doc)

Day-colour palette — one accent per weekday so students and teachers can
instantly identify which sheets belong to which day:
  Monday    – blue   #1d4ed8 / #dbeafe
  Tuesday   – green  #15803d / #dcfce7
  Wednesday – crimson #9f1239 / #ffe4e6
  Thursday  – orange #c2410c / #ffedd5
  Friday    – teal   #0f766e / #ccfbf1
"""

from __future__ import annotations

import html as _html
import logging
import random
import re
from collections import Counter
import math
from typing import Any, Callable

try:  # src/ on sys.path (scripts, the app)
    from print_fonts import Audience, font_face_css, font_stack
except ImportError:  # imported as a package module
    from .print_fonts import Audience, font_face_css, font_stack  # type: ignore

try:  # package context (tests, app): src.worksheet_html_renderer
    from .worksheets.ten_frame import TenFrameProblem
    from .worksheets.error_audit import decimal_stack_rows
    from .worksheet_layouts import get_layout
    from . import picture_pages, reading_layout
    from .weekdoc import art
except ImportError:  # top-level context (scripts run with src on sys.path)
    from worksheets.ten_frame import TenFrameProblem
    from worksheets.error_audit import decimal_stack_rows
    from worksheet_layouts import get_layout  # type: ignore
    import picture_pages  # type: ignore
    import reading_layout  # type: ignore
    from weekdoc import art  # type: ignore

logger = logging.getLogger(__name__)

# ── Day palette ────────────────────────────────────────────────────────────

_DAY_PALETTE: dict[str, tuple[str, str]] = {
    "monday": ("#1d4ed8", "#dbeafe"),
    "tuesday": ("#15803d", "#dcfce7"),
    "wednesday": ("#9f1239", "#ffe4e6"),
    "thursday": ("#c2410c", "#ffedd5"),
    "friday": ("#0f766e", "#ccfbf1"),
    "saturday": ("#b45309", "#fef3c7"),
}
_DEFAULT_PALETTE = ("#374151", "#f3f4f6")


def get_day_palette(day_label: str) -> tuple[str, str]:
    """Return (primary, light) hex colours for the given day label."""
    key = day_label.strip().lower().split()[0] if day_label else ""
    return _DAY_PALETTE.get(key, _DEFAULT_PALETTE)


# ── Shared CSS ─────────────────────────────────────────────────────────────

_CSS = """\
<style>
  @page { size: letter; margin: 0.45in 0.5in; }
  * { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    font-family: 'Trebuchet MS', Arial, Helvetica, sans-serif;
    font-size: 11pt;
    color: #111;
    line-height: 1.5;
  }

  /* Page structure */
  .page {
    width: 100%;
    page-break-after: always;
    break-after: page;
    padding-bottom: 0.1in;
  }
  .page:last-child { page-break-after: avoid; break-after: avoid; }

  @media screen {
    body { background: #b0b0b0; padding: 24px; }
    .page {
      background: white;
      max-width: 7.5in;
      margin: 0 auto 28px;
      padding: 0.45in 0.5in 0.35in;
      box-shadow: 0 4px 18px rgba(0,0,0,.30);
      min-height: 10.3in;
    }
  }
  @media print {
    body { background: white; padding: 0; }
    .page { padding: 0; box-shadow: none; margin: 0; }
    * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }

  /* Page head: the day, the title and, where the week names one, a picture. Without a picture it
     is no taller than the bar and title that older weeks were fitted to. */
  .day-header {
    display: flex; align-items: center; justify-content: space-between; gap: 14px;
    border-radius: 12px; padding: 6px 16px 7px 14px; margin-bottom: 8px;
    break-inside: avoid;
  }
  .day-header-text { min-width: 0; }
  .day-header-label {
    display: inline-block; border-radius: 12px; padding: 0 11px;
    font-size: 10pt; font-weight: bold; line-height: 1.45; color: white;
  }
  .day-header .ws-title {
    font-size: 17pt; line-height: 1.15; border: 0; padding: 0; margin: 2px 0 0;
    overflow-wrap: anywhere;
  }
  .day-header .ws-title.long { font-size: 14.5pt; }
  .day-header-pic { flex: 0 0 auto; display: block; margin: -2px 0 -3px; }
  .day-header.roomy { padding: 11px 20px 12px 20px; border-radius: 16px; min-height: 104px; }
  .day-header.roomy .day-header-label { font-size: 12pt; padding: 1px 13px; }
  .day-header.roomy .ws-title { font-size: 25pt; margin-top: 4px; }
  .day-header.roomy .ws-title.long { font-size: 19pt; }
  .day-header.roomy ~ .name-date-row { font-size: 11.5pt; }
  .day-header.roomy ~ .ws-instructions { font-size: 14pt; line-height: 1.35; color: #111; }

  /* Title / instructions / name-date */
  .ws-title {
    font-size: 15pt;
    font-weight: bold;
    padding-bottom: 4px;
    margin-bottom: 4px;
    border-bottom: 2.5px solid currentColor;
    line-height: 1.2;
  }
  .ws-instructions {
    font-size: 10pt;
    color: #333;
    line-height: 1.45;
    margin-bottom: 8px;
  }
  .name-date-row {
    display: flex;
    gap: 16px;
    font-size: 9.5pt;
    margin-bottom: 10px;
  }
  .name-date-row span { flex: 1; border-bottom: 1px solid #444; padding-bottom: 1px; }
  .name-date-row span.short { flex: 0 0 2.2in; }

  .answer-lines { margin: 2px 0 4px; }
  .answer-line { border-bottom: 1px solid #777; height: 22px; margin-bottom: 3px; width: 100%; }

  /* Reading */
  .passage-title { font-size: 12pt; font-weight: bold; margin: 7px 0 3px; }
  .passage {
    background: #f7f7f5;
    border-left: 4px solid #aaa;
    padding: 7px 11px;
    font-size: 9.5pt;
    line-height: 1.6;
    margin-bottom: 9px;
  }
  .passage p { margin-bottom: 6px; }
  .passage-pic { float: right; margin: 0 0 4px 12px; }
  .passage p:last-child { margin-bottom: 0; }
  .questions-section h3 {
    font-size: 10pt; font-weight: bold;
    border-bottom: 1px solid #bbb; padding-bottom: 2px; margin-bottom: 6px;
  }
  .question { margin-bottom: 9px; }
  .question-prompt { font-size: 9.5pt; font-weight: bold; margin-bottom: 3px; line-height: 1.35; }
  .vocab-section { margin-top: 9px; }
  .vocab-section h3 {
    font-size: 10pt; font-weight: bold;
    border-bottom: 1px solid #bbb; padding-bottom: 2px; margin-bottom: 5px;
  }
  .vocab-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 10px; }
  .vocab-item { border: 1px solid #ccc; border-radius: 3px; padding: 3px 5px; font-size: 9pt; line-height: 1.35; }
  .vocab-term { font-weight: bold; }
  .vocab-def { color: #444; }

  /* Feature matrix */
  .feature-matrix-wrapper { overflow-x: auto; margin-top: 4px; }
  table.feature-matrix { width: 100%; border-collapse: collapse; font-size: 10pt; }
  table.feature-matrix th {
    background: #2c2c2c; color: white;
    padding: 5px 8px; font-size: 9.5pt; text-align: center;
    border: 1px solid #555;
  }
  table.feature-matrix th.fm-item-col { text-align: left; min-width: 1.4in; }
  table.feature-matrix td { border: 1px solid #bbb; padding: 4px 8px; vertical-align: middle; }
  td.fm-item-cell { font-weight: bold; background: #f9f9f9; }
  td.fm-check-cell { text-align: center; font-size: 14pt; color: #666; }

  /* Tree map */
  .tm-root-row { display: flex; justify-content: center; margin-bottom: 6px; }
  .tm-root {
    border: 2.5px solid #333; border-radius: 5px;
    padding: 6px 18px; font-size: 13pt; font-weight: bold; background: #f0f4ff;
  }
  .tm-branches-grid { display: grid; gap: 8px; margin-top: 6px; }
  .tm-branch { border: 2px solid #555; border-radius: 4px; padding: 6px 8px; min-height: 80px; }
  .tm-branch-name {
    font-size: 10pt; font-weight: bold; text-align: center;
    border-bottom: 1px solid #bbb; padding-bottom: 3px; margin-bottom: 5px;
  }
  .tm-slot { font-size: 9.5pt; padding: 2px 4px; }
  .tm-slot.blank { border-bottom: 1px solid #888; margin-bottom: 3px; color: #999; }
  .tm-slot.prefilled { font-weight: bold; }

  /* Capstone tree map (word-bank variant) */
  .ctm-root-row { display: flex; justify-content: center; margin-bottom: 8px; }
  .ctm-root {
    border: 2.5px solid #333; border-radius: 5px;
    padding: 6px 20px; font-size: 13pt; font-weight: bold; background: #f0f4ff;
  }
  .ctm-branches { display: flex; gap: 12px; margin-bottom: 10px; }
  .ctm-branch { flex: 1; border: 2px solid #555; border-radius: 4px; padding: 7px 9px; min-height: 120px; }
  .ctm-branch-name {
    font-weight: bold; font-size: 10.5pt; text-align: center;
    border-bottom: 1px solid #bbb; padding-bottom: 3px; margin-bottom: 6px;
  }
  .ctm-slot { border-bottom: 1px solid #aaa; height: 24px; margin-bottom: 4px; }
  .ctm-word-bank { border: 1.5px dashed #aaa; border-radius: 4px; padding: 7px 9px; }
  .ctm-wb-label { font-size: 8.5pt; color: #888; font-style: italic; margin-bottom: 5px; }
  .ctm-wb-tiles { display: flex; flex-wrap: wrap; gap: 5px; }
  .ctm-wb-tile { border: 1px solid #555; border-radius: 3px; padding: 2px 8px; font-size: 9.5pt; background: white; }

  /* Odd one out */
  .oo-group { margin-bottom: 14px; }
  .oo-number { font-size: 9pt; font-weight: bold; color: #666; margin-bottom: 4px; }
  .oo-items-row { display: flex; gap: 8px; margin-bottom: 5px; flex-wrap: wrap; }
  .oo-item {
    border: 2px solid #555; border-radius: 20px;
    padding: 5px 14px; font-size: 10.5pt; background: #fafafa;
    cursor: pointer;
  }
  .oo-answer-row { font-size: 9pt; color: #444; }
  .oo-answer-line { border-bottom: 1px solid #888; height: 20px; margin-top: 3px; }

  /* Matching */
  .matching-row { display: flex; align-items: center; gap: 10px; margin-bottom: 9px; }
  .matching-left, .matching-right {
    flex: 1; border: 1.5px solid #444; border-radius: 4px;
    padding: 5px 9px; font-size: 10pt; background: #fafafa;
  }
  .matching-line { flex: 0 0 60px; border-bottom: 1px solid #888; height: 1px; position: relative; }
  .matching-number { font-size: 9pt; font-weight: bold; color: #666; flex: 0 0 18px; text-align: right; }
  .matching-row.drawn { align-items: stretch; }
  .matching-row.drawn > * { align-self: center; font-size: 12pt; line-height: 1.3; }
  .matching-row.drawn > .matching-left, .matching-row.drawn > .matching-right {
    align-self: stretch; display: flex; align-items: center; border-radius: 8px; background: #fff;
  }
  .matching-row.drawn > .matching-number { font-size: 10pt; flex-basis: 20px; }
  .with-pic { display: flex; align-items: center; gap: 10px; }
  .with-pic svg { flex: 0 0 auto; }
  /* Geography-style matching (lettered right column) */
  .matching-columns { display: flex; gap: 0; }
  .matching-left-col, .matching-right-col { flex: 1; }
  .matching-spacer-col { flex: 0 0 0.6in; }
  .matching-item { display: flex; align-items: baseline; gap: 6px; padding: 5px 0; font-size: 10.5pt; }
  .matching-item-num, .matching-item-letter {
    font-size: 10pt; font-weight: bold; color: #555;
    flex: 0 0 20px; text-align: right;
  }
  .matching-instructions-note { font-size: 9pt; color: #555; font-style: italic; margin-bottom: 8px; }

  /* Cause & Effect */
  .cause-effect-pair { display: flex; align-items: stretch; gap: 0; margin-bottom: 12px; }
  .ce-cause, .ce-effect { flex: 1; border: 1.5px solid #444; padding: 6px 9px; min-height: 68px; }
  .ce-cause { background: #fffbe6; border-right: none; border-radius: 5px 0 0 5px; }
  .ce-effect { background: #eaf5ea; border-left: none; border-radius: 0 5px 5px 0; }
  .ce-arrow {
    display: flex; align-items: center; padding: 0 6px; font-size: 18pt; color: #666;
    background: #f0f0f0; border-top: 1.5px solid #444; border-bottom: 1.5px solid #444; flex: 0 0 auto;
  }
  .ce-label { font-size: 9pt; font-weight: bold; color: #666; margin-bottom: 3px; }
  .ce-text { font-size: 9.5pt; font-weight: bold; color: #222; margin-bottom: 3px; line-height: 1.3; }
  .ce-open-text { font-size: 9.5pt; color: #555; font-style: italic; }

  /* Frayer model */
  .frayer-entry { margin-bottom: 16px; }
  .frayer-word-box {
    text-align: center; font-size: 14pt; font-weight: bold;
    border: 2px solid #333; padding: 5px; background: #f0f4ff; border-bottom: none;
  }
  .frayer-grid { display: grid; grid-template-columns: 1fr 1fr; border: 2px solid #333; }
  .frayer-cell { padding: 6px 8px; min-height: 82px; font-size: 9.5pt; line-height: 1.4; }
  .frayer-cell:nth-child(1) { border-right: 1px solid #333; border-bottom: 1px solid #333; }
  .frayer-cell:nth-child(2) { border-bottom: 1px solid #333; }
  .frayer-cell:nth-child(3) { border-right: 1px solid #333; }
  .frayer-cell-label { font-size: 9.5pt; font-weight: bold; color: #555; margin-bottom: 3px; }

  /* Word sort */
  .word-sort-categories { display: grid; gap: 8px; margin-bottom: 12px; }
  .ws-category { border: 2px solid #333; border-radius: 4px; padding: 7px 9px; min-height: 72px; }
  .ws-category-label { font-weight: bold; font-size: 10.5pt; border-bottom: 1px solid #bbb; padding-bottom: 3px; margin-bottom: 5px; }
  .ws-tile-bank { border: 1.5px dashed #aaa; border-radius: 4px; padding: 7px 9px; margin-top: 4px; }
  .ws-tile-bank-label { font-size: 8.5pt; color: #888; font-style: italic; margin-bottom: 5px; }
  .ws-tiles { display: flex; flex-wrap: wrap; gap: 5px; }
  .ws-tile { border: 1px solid #555; border-radius: 3px; padding: 2px 8px; font-size: 9.5pt; background: white; white-space: nowrap; }

  .ws-tile.stacked {
    display: inline-block; border: 1.5px dashed #555; border-radius: 6px; padding: 6px 4px;
    text-align: center; font-size: 18px; line-height: 1.35;
  }
  .stacked .with-pic { display: block; }
  .stacked .with-pic svg { display: block; margin: 0 auto 2px; }
  .ws-tile-large { font-size: 12pt; padding: 3px 11px; }
  .ws-tile-drawn {
    display: inline-flex; align-items: center; min-height: 66px; margin: 3px;
    font-size: 13pt; padding: 4px 14px 4px 10px; border-radius: 8px;
  }
  /* Writing scaffold */
  .scaffold-section { margin-bottom: 12px; }
  .scaffold-part-label { font-size: 10pt; font-weight: bold; color: #666; margin-bottom: 2px; }
  .scaffold-starter { font-style: italic; color: #444; font-size: 10pt; margin-bottom: 4px; background: #f5f5f5; padding: 4px 8px; border-left: 3px solid #bbb; }

  /* T-chart */
  .t-chart-word-bank { margin-bottom: 8px; }
  .t-chart-word-bank-label { font-size: 9pt; font-weight: bold; color: #555; margin-bottom: 4px; }
  table.t-chart { width: 100%; border-collapse: collapse; font-size: 10pt; }
  table.t-chart th { background: #2c2c2c; color: white; padding: 6px 10px; font-size: 11pt; text-align: center; width: 50%; }
  table.t-chart th:first-child { border-right: 2px solid white; }
  table.t-chart td { border: 1px solid #aaa; height: 24px; padding: 0 6px; vertical-align: middle; }
  table.t-chart td:first-child { border-right: 2px solid #555; }

  /* Bar graph */
  .bg-wrap { margin-top: 8px; }
  .bg-flex { display: flex; align-items: stretch; }
  .bg-ytitle {
    flex: 0 0 0.24in; writing-mode: vertical-rl; transform: rotate(180deg);
    text-align: center; font-size: 8.5pt; font-weight: bold; color: #444;
  }
  .bg-ticks { flex: 0 0 0.48in; position: relative; }
  .bg-tick { position: absolute; right: 5px; transform: translateY(-50%); font-size: 8.5pt; color: #555; }
  .bg-plot { flex: 1; position: relative; border-left: 2px solid #333; border-bottom: 2px solid #333; }
  .bg-gridline { position: absolute; left: 0; right: 0; border-top: 1px solid #dcdcdc; }
  .bg-lanes { position: absolute; inset: 0; display: flex; }
  .bg-lane { flex: 1; border-right: 1px solid #ededed; display: flex; align-items: flex-end; justify-content: center; }
  .bg-lane:last-child { border-right: none; }
  .bg-bar { width: 58%; border: 1.5px solid #333; border-bottom: none; position: relative; }
  .bg-bar-val { position: absolute; top: -15px; left: -20px; right: -20px; text-align: center; font-size: 8.5pt; font-weight: bold; color: #222; }
  .bg-xrow { display: flex; }
  .bg-xspacer { flex: 0 0 0.72in; }
  .bg-xlabels { flex: 1; display: flex; }
  .bg-xlabel { flex: 1; text-align: center; font-size: 9pt; font-weight: bold; padding-top: 4px; line-height: 1.15; }
  .bg-xtitle { flex: 1; text-align: center; font-size: 8.5pt; font-weight: bold; color: #444; margin-top: 2px; }

  /* Pictograph */
  .pg-key {
    display: inline-block; font-size: 10pt; font-weight: bold;
    padding: 4px 10px; border-radius: 4px; margin: 4px 0 10px;
  }
  .pg-row { display: flex; align-items: center; border-bottom: 1px solid #ddd; padding: 6px 0; min-height: 34px; }
  .pg-drawn .pg-label { font-size: 13pt; }
  .pg-drawn ~ .graph-questions h3 { font-size: 13pt; }
  .pg-drawn ~ .graph-questions .question-prompt { font-size: 13pt; }
  .pg-drawn ~ .graph-questions .answer-line { height: 28px; }
  .pg-label { flex: 0 0 1.7in; font-weight: bold; font-size: 10pt; padding-right: 8px; }
  .pg-symbols { flex: 1; display: flex; flex-wrap: wrap; align-items: center; gap: 4px; font-size: 15pt; line-height: 1; }
  .pg-cell { width: 22px; height: 22px; border: 1px dashed #bbb; border-radius: 3px; }

  /* Graph interpretation questions (shared by bar graph + pictograph) */
  .graph-questions { margin-top: 12px; }
  .graph-questions h3 {
    font-size: 10pt; font-weight: bold;
    border-bottom: 1px solid #bbb; padding-bottom: 2px; margin-bottom: 6px;
  }

  /* Shape ID (gallery / attributes / sort / mirror-match) */
  .shid-gallery { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 4px; }
  .shid-card {
    flex: 0 0 auto; border: 2px solid #555; border-radius: 6px;
    padding: 10px 14px; text-align: center; background: #fafafa;
  }
  .shid-blank { border-bottom: 1px solid #888; height: 18px; width: 1.3in; margin-top: 6px; }
  .shid-pattern-blank {
    display: flex; align-items: center; justify-content: center;
    min-width: 84px; min-height: 84px; font-size: 28pt; color: #aaa; border-style: dashed !important;
  }
  .shid-label-filled { font-weight: bold; font-size: 11pt; margin-top: 6px; }
  .shid-attr-row { font-size: 9.5pt; margin-top: 8px; white-space: nowrap; }
  .shid-bank-row { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
  .shid-bank-item {
    border: 1.5px dashed #999; border-radius: 5px; padding: 6px 8px;
    text-align: center; background: #fff;
  }
  .shid-letter { font-weight: bold; font-size: 10pt; margin-top: 3px; color: #555; }
  .shid-write-line { font-size: 9.5pt; margin-top: 8px; color: #444; }
  .shid-mirror-row { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
  .shid-mirror-ref { border: 2px solid #555; border-radius: 6px; padding: 6px; background: #fafafa; }
  .shid-mirror-eq { font-size: 16pt; font-weight: bold; color: #666; }
  .shid-mirror-opts { display: flex; gap: 8px; }
  .shid-mirror-opt {
    border: 2px solid #999; border-radius: 6px; padding: 6px; background: #fff; cursor: pointer;
  }

  /* Picture sequence */
  .pseq-row { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 4px; }
  .pseq-card {
    flex: 1 1 1.5in; min-width: 1.5in; border: 2px solid #555; border-radius: 6px;
    padding: 8px; text-align: center; background: #fafafa;
  }
  .pseq-number-box {
    width: 30px; height: 30px; margin: 0 auto 6px; border: 2px solid #333;
    border-radius: 4px; background: #fff;
  }
  .pseq-emoji { font-size: 26pt; line-height: 1; margin-bottom: 4px; }
  .pseq-text { font-size: 9pt; line-height: 1.25; }
  .pseq-drawn { flex: 1 1 2.1in; padding: 12px 10px 14px; background: #fff; border-radius: 12px; }
  .pseq-drawn .pseq-number-box { width: 40px; height: 40px; }
  .pseq-drawn .pseq-text { font-size: 13pt; }
  .pseq-pic { display: block; margin: 0 auto 6px; }

  /* Mirror message */
  .mm-intro-row { display: flex; flex-wrap: wrap; gap: 18px; margin-top: 6px; margin-bottom: 10px; }
  .mm-intro-pair { display: flex; align-items: center; gap: 8px; }
  .mm-intro-normal {
    font-size: 20pt; font-weight: bold; border: 2px solid #555; border-radius: 5px;
    padding: 4px 12px; background: #fafafa;
  }
  .mm-intro-arrow { font-size: 14pt; color: #666; }
  .mm-intro-mirrored {
    display: inline-block; transform: scaleX(-1); font-size: 20pt; font-weight: bold;
    border: 2px solid; border-radius: 5px; padding: 4px 12px; background: #fafafa;
  }
  /* The whole row (not each letter) is mirrored, so BOTH letter order and letter
     shape flip together -- exactly what a real mirror held to the page undoes. */
  .mm-trace-row {
    display: flex; flex-wrap: nowrap; justify-content: center; gap: 6px;
    margin-top: 8px; align-items: flex-end; transform: scaleX(-1);
  }
  .mm-box {
    width: 44px; height: 54px; border: 2px solid; border-radius: 5px; flex: 0 0 auto;
    display: flex; align-items: center; justify-content: center; background: #fff;
  }
  .mm-space { width: 22px; flex: 0 0 auto; }
  .mm-letter {
    display: inline-block;
    font-size: 26pt; font-weight: bold; font-family: Georgia, 'Times New Roman', serif;
    color: transparent; -webkit-text-stroke: 1.3px #999; text-stroke: 1.3px #999;
  }
  .mm-reveal-note {
    margin-top: 12px; font-size: 9.5pt; font-style: italic; color: #555;
    border-top: 1px dashed #bbb; padding-top: 8px;
  }
  /* Error audit ("Bug Hunt") */
  .ea-badge {
    display: inline-block; border: 2px solid #333; border-radius: 10px;
    padding: 2px 14px; font-size: 10pt; font-weight: bold; margin-bottom: 8px;
  }
  .ea-card { border: 2px solid #333; border-radius: 8px; padding: 8px 12px; margin-bottom: 12px; }
  .ea-prompt { font-size: 11pt; font-weight: bold; margin-bottom: 6px; }
  .ea-art { text-align: center; margin: 6px 0; }
  .ea-specimen { border: 1px solid #999; padding: 5px 9px; font-size: 10pt; margin-bottom: 6px; }
  .ea-check { font-size: 10pt; margin: 3px 0; }
  .ea-box {
    display: inline-block; width: 12px; height: 12px;
    border: 2px solid #222; border-radius: 2px; margin-right: 8px; vertical-align: baseline;
  }
  .ea-indent { margin-left: 22px; }
  .ea-legend-label { font-size: 9.5pt; font-weight: bold; margin: 5px 0 2px; }
  .ea-redrawbox { border: 1px solid #222; min-height: 1.6in; margin: 4px 0 6px; }
  .ea-starter { text-align: center; margin: 4px 0; }
  .ea-starter svg { opacity: 0.5; }
  .ea-redrawbox.ea-with-starter { min-height: 1.1in; }
  .ea-cards-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0 14px; }
  .ea-dec-grid { border-collapse: collapse; margin: 4px 0 2px; font-family: "Courier New", monospace; font-size: 13pt; }
  .ea-dec-grid td { width: 30px; height: 34px; text-align: center; vertical-align: middle; padding: 0; }
  .ea-dec-given { font-weight: bold; }
  .ea-dec-point { font-weight: bold; }
  .ea-dec-write { border: 1.5px solid #222; border-radius: 4px; }
  .ea-dec-pad { color: #999; border: 1.5px dotted #999; border-radius: 4px; }
  .ea-dec-rule td { border-top: 2px solid #222; height: 0; }
  .ea-dec-plus { font-weight: bold; padding-right: 6px; }
  .ea-dec-caption { font-size: 9pt; color: #555; margin: 0 0 4px; }

  /* Read the clock */
  .rc-grid { display: grid; gap: 16px 14px; margin-top: 10px; }
  .rc-item { text-align: center; page-break-inside: avoid; break-inside: avoid; }
  .rc-num { font-size: 11pt; font-weight: bold; text-align: left; }
  .rc-face { display: block; width: 100%; max-width: 2.1in; margin: 0 auto; }
  .rc-answer { display: flex; justify-content: center; align-items: flex-end; gap: 6px; height: 40px; font-size: 16pt; font-weight: bold; }
  .rc-answer span { width: 0.6in; border-bottom: 1.5px solid #222; }

  /* Ten-frame ("Make Ten") */
  .tf-card { border: 2px solid #333; border-radius: 8px; padding: 8px 12px; margin-bottom: 12px; }
  .tf-prompt { font-size: 11pt; font-weight: bold; margin-bottom: 4px; }
  .tf-label { font-size: 10pt; margin-bottom: 4px; }
  .tf-frames { text-align: center; margin: 6px 0 4px; }
  .tf-frames svg { margin: 0 14px; vertical-align: top; }
  .tf-proof-label { font-size: 9.5pt; font-weight: bold; margin: 5px 0 2px; }
  .tf-key { font-size: 10pt; margin: 2px 0 2px 22px; font-weight: bold; }



.venn-svg { display: block; width: 100%; max-width: 640px; margin: 6px auto; }
  .venn-circle { fill-opacity: 0.25; }
  .venn-circle-label { font-size: 20px; font-weight: 700; fill: #111827; }
  .venn-lens-label { font-size: 16px; font-weight: 700; fill: #374151; }
  .venn-item { font-size: 15px; fill: #111827; }
  .venn-wordbank {
    margin: 14px 0 6px 0; padding: 8px 10px;
    border: 2px dashed #9ca3af; border-radius: 8px;
    text-align: center; background: #f9fafb;
  }
  .venn-wordbank-title {
    font-size: 15px; font-weight: 700;
    margin-bottom: 6px;
  }
  .venn-chip {
    display: inline-block; margin: 3px 6px; padding: 4px 12px;
    border: 1.5px solid #9ca3af; border-radius: 999px;
    background: #ffffff; font-size: 15px;
  }

/* Pixel copy */
  .pc-grids {
    display: flex;
    gap: 18px;
    justify-content: center;
    align-items: flex-start;
    flex-wrap: wrap;
    margin-top: 6px;
  }
  .pc-grid-box { text-align: center; }
  .pc-grid-label {
    font-size: 10pt;
    font-weight: bold;
    margin-bottom: 4px;
  }
  .pc-legend {
    margin-top: 10px;
    border: 1.5px dashed #aaa;
    border-radius: 4px;
    padding: 7px 9px;
  }
  .pc-legend-title {
    font-size: 8.5pt;
    color: #888;
    font-style: italic;
    margin-bottom: 5px;
  }
  .pc-legend-row { display: flex; flex-wrap: wrap; gap: 6px 16px; }
  .pc-legend-item {
    display: flex;
    align-items: center;
    gap: 5px;
    font-size: 9.5pt;
  }
  .pc-swatch {
    display: inline-block;
    width: 16px;
    height: 16px;
    border: 1px solid #555;
    border-radius: 3px;
  }

.seq-activity {
    font-size: 13pt;
    font-weight: bold;
    color: #1e3a8a;
    margin: 8px 0 4px;
  }
  .seq-scissors {
    font-size: 9pt;
    font-style: italic;
    color: #a0a0a0;
    margin-bottom: 10px;
  }
  .seq-cards {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 14px;
  }
  .seq-card {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 12px;
    background: #fcfcfc;
    border: 2px dashed #646464;
    border-radius: 4px;
    min-height: 0.9in;
    page-break-inside: avoid;
    break-inside: avoid;
  }
  .seq-num {
    flex: 0 0 auto;
    width: 34px;
    height: 34px;
    border: 2px solid #3c3c3c;
    border-radius: 3px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 13pt;
    font-weight: bold;
  }
  .seq-num-answer {
    color: #c81e1e;
  }
  .seq-image {
    flex: 0 0 auto;
    width: 0.7in;
    height: 0.7in;
    object-fit: contain;
  }
  .seq-text {
    font-size: 12pt;
    font-weight: bold;
    line-height: 1.35;
  }
  @media print {
    .seq-card { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }

  .sm-story-title {
    display: flex; align-items: flex-end; gap: 6px;
    margin: 4px 0 12px; font-size: 12pt;
  }
  .sm-story-title-line {
    flex: 1; border-bottom: 2px solid #444; height: 1.15em;
  }
  .sm-grid {
    display: grid; grid-template-columns: 1fr 1fr; gap: 12px;
  }
  .sm-box {
    border: 2px solid #646464; border-radius: 4px; overflow: hidden;
    page-break-inside: avoid; break-inside: avoid;
  }
  .sm-box-label {
    font-weight: bold; font-size: 12pt; text-align: center;
    padding: 4px 8px; border-bottom: 2px solid #646464;
  }
  .sm-box-body { padding: 6px 10px 10px; }
  .sm-prompt {
    font-style: italic; font-size: 9.5pt; color: #505050;
    margin-bottom: 6px;
  }
  .sm-line { border-bottom: 1px solid #b4b4b4; height: 24px; }
  .sm-answer {
    color: #1d4ed8; font-size: 10.5pt; white-space: pre-wrap;
    padding: 2px 0 8px;
  }

.nl-tasks { display: flex; flex-direction: column; gap: 18px; margin-top: 14px; }
  .nl-task { break-inside: avoid; page-break-inside: avoid; }
  .nl-prompt { font-style: italic; margin-bottom: 2px; }
  .nl-svg { display: block; width: 100%; height: auto; max-width: 760px; }
  .nl-svg .nl-axis { stroke: #111; stroke-width: 2.5; }
  .nl-svg .nl-tick { stroke: #111; stroke-width: 2; }
  .nl-svg .nl-label { font-size: 15px; fill: #111; text-anchor: middle; }
  .nl-svg .nl-blank { fill: none; stroke: #6b7280; stroke-width: 1.2; }
  .nl-svg .nl-mark { fill: #dc3232; }

  /* Diagram box: image or placeholder with numbered callout dots */
  .ld-diagram {
    position: relative;
    border: 2px solid #a0a0a0; border-radius: 4px;
    background: #f8f8ff;
    min-height: 3.3in; margin-bottom: 14px;
    overflow: hidden;
    page-break-inside: avoid; break-inside: avoid;
  }
  .ld-diagram img {
    display: block; max-width: 100%; max-height: 3.3in; margin: 0 auto;
  }
  .ld-diagram-placeholder {
    position: absolute; inset: 0;
    display: flex; align-items: center; justify-content: center;
    color: #b4b4b4; font-style: italic; font-size: 13pt;
  }
  .ld-callout {
    position: absolute; width: 28px; height: 28px;
    margin: -14px 0 0 -14px;
    border-radius: 50%;
    background: #6495ed; border: 2px solid #3c64c8;
    color: white; font-weight: bold; font-size: 10.5pt;
    display: flex; align-items: center; justify-content: center;
  }
  /* Word bank tile bank */
  .ld-word-bank {
    margin: 0 0 14px;
    padding: 8px 10px;
    border: 2px dashed #646464; border-radius: 6px;
    page-break-inside: avoid; break-inside: avoid;
  }
  .ld-word-bank-title {
    font-weight: bold; font-size: 11pt; margin-bottom: 6px;
  }
  .ld-word-bank-tiles {
    display: flex; flex-wrap: wrap; gap: 8px;
  }
  .ld-word-tile {
    border: 1.5px solid #646464; border-radius: 4px;
    padding: 3px 10px; font-size: 10.5pt;
    background: white;
  }
  .ld-word-tile-hint {
    display: block; font-size: 8pt; color: #707070; font-style: italic;
  }
  /* Numbered label slots */
  .ld-labels {
    display: grid; grid-template-columns: 1fr 1fr;
    column-gap: 24px; row-gap: 12px;
  }
  .ld-label-slot {
    display: flex; align-items: flex-end; gap: 4px;
    page-break-inside: avoid; break-inside: avoid;
  }
  .ld-label-number { font-size: 11pt; white-space: nowrap; }
  .ld-label-blank {
    flex: 1; border-bottom: 1.5px solid #111; height: 1.05em;
  }
  .ld-label-answer {
    flex: 1; font-size: 11pt; color: #1d4ed8;
    border-bottom: 1.5px solid #1d4ed8;
    padding-bottom: 1px;
  }

  /* Handwriting practice */
  .hw-grid { display: grid; gap: 12px 16px; margin-top: 2px; }
  .hw-cell {
    border: 1.5px solid #555;
    border-radius: 6px;
    padding: 8px 10px 10px;
    display: flex;
    flex-direction: column;
  }
  .hw-image {
    height: 0.9in;
    max-width: 100%;
    object-fit: contain;
    align-self: center;
    margin-bottom: 4px;
  }
  .hw-image-blank {
    height: 0.9in;
    border: 1.5px dashed #bbb;
    border-radius: 4px;
    align-self: center;
    width: 100%;
    margin-bottom: 4px;
  }
  .hw-trace {
    font-size: 21pt;
    font-weight: bold;
    letter-spacing: 0.22em;
    color: #c4c4c4;                 /* light trace colour */
    text-align: center;
    white-space: nowrap;
    overflow: hidden;
    border-bottom: 2px dashed #9a9a9a;   /* dashed trace underline */
    padding-bottom: 1px;
    margin-bottom: 8px;
    line-height: 1.25;
  }
  .hw-write {
    height: calc(3 * 0.4in);
    background-image: repeating-linear-gradient(
      to bottom,
      transparent 0px,
      transparent calc(0.4in - 1px),
      #777 calc(0.4in - 1px),
      #777 0.4in
    );
  }
  .hw-write.hw-bottom-rail { border-bottom: 2px solid #555; }
  .hw-sublabel {
    font-size: 9pt;
    color: #666;
    text-align: center;
    margin-top: 4px;
  }

/* Alphabet worksheet */
  .abc-centerpiece {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 18px;
    padding: 6px 0 2px;
    margin-bottom: 6px;
  }
  .abc-letter {
    font-size: 92pt;
    font-weight: bold;
    line-height: 1;
    letter-spacing: 0.04em;
  }
  .abc-image { height: 1.9in; max-width: 1.9in; object-fit: contain; }
  .abc-practice { margin-top: 8px; }
  .abc-practice-label {
    font-size: 9.5pt;
    font-weight: bold;
    color: #555;
    margin: 8px 0 3px;
  }
  /* Handwriting ruled lines: solid top, dashed midline, solid bottom */
  .abc-rule {
    position: relative;
    height: 58px;
    border-top: 2px solid #969696;
    border-bottom: 2px solid #969696;
    margin-bottom: 10px;
  }
  .abc-rule::before {
    content: "";
    position: absolute;
    left: 0; right: 0; top: 50%;
    border-top: 1px dashed #969696;
  }
  .abc-trace-row {
    display: flex;
    align-items: flex-end;
    padding: 0 14px 2px;
  }
  .abc-trace-char {
    font-size: 40pt;
    font-weight: bold;
    line-height: 1;
    margin-right: 26px;
  }
  .abc-spacing-row {
    display: flex;
    justify-content: space-between;
    padding: 0 14px;
    color: #777;
    font-size: 16pt;
    font-weight: bold;
  }
  .abc-spacing-row span { white-space: nowrap; }
  .abc-words { margin-top: 12px; }
  .abc-words-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .abc-words-col { border: 2px solid; border-radius: 6px; padding: 7px 10px; }
  .abc-words-title {
    font-size: 11pt;
    font-weight: bold;
    text-align: center;
    border-bottom: 1px solid #bbb;
    padding-bottom: 3px;
    margin-bottom: 6px;
  }
  .abc-word {
    font-size: 13pt;
    line-height: 1.55;
    list-style: none;
    padding-left: 6px;
  }

/* Fill in the blank */
  .fib-passage { font-size: 11pt; line-height: 2.1; margin-bottom: 10px; }
  .fib-para { margin-bottom: 10px; }
  .fib-para:last-child { margin-bottom: 0; }
  .fib-gap {
    display: inline-block; min-width: 1.1in; text-align: center;
    border-bottom: 1.5px solid #444; padding: 0 6px;
    vertical-align: baseline; line-height: 1.1;
  }
  .fib-gap-num { font-size: 8pt; color: #8a8a8a; display: block; line-height: 1.4; }
  .fib-gap-filled { min-width: 1.1in; }
  .fib-answer { color: #c81e1e; font-weight: bold; font-size: 10pt; }
  .fib-word-bank { border: 1.5px dashed #aaa; border-radius: 4px; padding: 7px 9px; margin-top: 8px; }
  .fib-wb-label { font-size: 8.5pt; color: #888; font-style: italic; margin-bottom: 5px; }
  .fib-wb-tiles { display: flex; flex-wrap: wrap; gap: 5px; }
  .fib-wb-tile { border: 1px solid #555; border-radius: 3px; padding: 2px 8px; font-size: 9.5pt; background: white; }
\
  /* Two-operand math */
  .to-grid { display: grid; grid-template-columns: 1fr 1fr 1fr 1fr; gap: 14px 18px; }
  .to-problem { display: flex; align-items: flex-start; gap: 6px; font-family: 'Trebuchet MS', Arial, sans-serif; }
  .to-num { font-size: 10pt; font-weight: bold; color: #555; padding-top: 2px; flex: 0 0 18px; }
  .to-stack { text-align: right; }
  .to-row { font-size: 14pt; font-weight: bold; padding: 1px 0; letter-spacing: 0.03em; }
  .to-op { margin-right: 4px; }
  .to-underline { border-bottom: 2px solid #333; margin: 2px 0; height: 2px; }
  .to-answer-box { height: 28px; border: 1.5px solid #999; border-radius: 3px; margin-top: 2px; }
</style>"""

# ── Content-block CSS ──────────────────────────────────────────────────────
# Blocks are layout-agnostic: they render the same in `classic` and `journal`.
# Appended to every packet; rules are namespaced so nothing here can affect the
# historical worksheet types above.

_BLOCK_CSS = """\
<style>
  /* Story panel */
  .fx-story {
    position: relative; border-radius: 5px; padding: 9px 12px 9px 34px;
    font-size: 10pt; line-height: 1.6; margin-bottom: 10px;
    background: #fdfbf6; border: 1.5px solid #e6dcc8; border-left-width: 5px;
    break-inside: avoid;
  }
  .fx-story::before {
    content: "\\1F43E"; position: absolute; left: 9px; top: 8px;
    font-size: 13pt; opacity: 0.65;
  }
  .fx-story .fx-who {
    font-weight: bold; font-size: 10pt; color: #6f6140; display: block; margin-bottom: 3px;
  }
  .fx-story p { margin-bottom: 6px; }
  .fx-story p:last-child { margin-bottom: 0; }

  /* Hands-on card */
  .fx-attached { margin-top: 14px; break-inside: avoid; page-break-inside: avoid; }
  .fx-doing {
    border: 2px dashed #b9b9b9; border-radius: 6px;
    padding: 8px 11px 8px 34px; position: relative; background: #fafafa;
    font-size: 9.5pt; margin-bottom: 10px; break-inside: avoid;
  }
  .fx-doing::before {
    content: "\\270B"; position: absolute; left: 10px; top: 7px;
    font-size: 13pt; opacity: 0.6;
  }
  .fx-doing-label {
    font-size: 9.5pt; font-weight: bold; color: #444; display: block; margin-bottom: 2px;
  }

  /* Note / teacher aside */
  .fx-note {
    border-left: 4px solid #cbd5e1; background: #f8fafc;
    padding: 6px 10px; font-size: 9pt; color: #475569;
    margin-bottom: 9px; border-radius: 0 4px 4px 0;
  }

  /* Logo badge — a real vehicle-make logo with a small caption */
  .fx-logo-badge {
    display: inline-flex; flex-direction: column; align-items: center; gap: 3px;
    border: 1.5px solid; border-radius: 6px; padding: 6px 14px; margin-bottom: 10px;
    background: #fff; break-inside: avoid;
  }
  .fx-logo-img { height: 0.55in; width: auto; max-width: 2.2in; object-fit: contain; }
  .fx-logo-cap {
    font-size: 7.5pt; font-weight: bold; text-transform: uppercase;
    letter-spacing: 0.08em; color: #666;
  }

  /* Numbered tasks */
  .fx-task { display: flex; gap: 9px; margin-bottom: 11px; break-inside: avoid; }
  .fx-badge {
    flex: 0 0 0.26in; height: 0.26in; border-radius: 50%; color: #fff;
    font-size: 9.5pt; font-weight: bold; display: flex;
    align-items: center; justify-content: center; margin-top: 1px;
  }
  .fx-task-body { flex: 1; min-width: 0; }
  .fx-task-prompt { font-size: 10pt; font-weight: bold; margin-bottom: 4px; line-height: 1.35; }
  .fx-task-detail { font-size: 9.5pt; color: #444; margin-bottom: 4px; }
  /* Larger type for children up to grade 5, as far as the sheet has room (_task_scale) */
  .fx-tasks.big .fx-task { margin-bottom: calc(11px * var(--s)); }
  .fx-tasks.big .fx-task-prompt { font-size: calc(10pt * var(--s)); }
  .fx-tasks.big .fx-task-detail { font-size: calc(9.5pt * var(--s)); line-height: 1.4; }
  .fx-tasks.big .answer-line { height: calc(22px * var(--s)); }
  .grown .cause-effect-pair, .grown .scaffold-section { margin-bottom: calc(12px * var(--s)); }
  .grown > div[style^='font-size:11pt'] { font-size: calc(11pt * var(--s)) !important; } /* topic */
  .grown .ce-label { font-size: calc(9pt * var(--s)); }
  .grown .ce-text { font-size: calc(9.5pt * var(--s)); }
  .grown .scaffold-part-label, .grown .scaffold-starter { font-size: calc(10pt * var(--s)); }
  .grown .answer-line { height: calc(22px * var(--s)); }
  .ws-instructions:has(~ .fx-tasks.big), .ws-instructions:has(~ .grown) { font-size: 11.5pt; }

  /* Warm-up / speed math */
  .fx-drill { margin-bottom: 11px; break-inside: avoid; }
  .fx-drill-head {
    display: flex; align-items: baseline; gap: 8px;
    border-bottom: 1.5px solid; padding-bottom: 2px; margin-bottom: 6px;
  }
  .fx-drill-title { font-size: 11pt; font-weight: bold; }
  .fx-drill-inst { font-size: 8.5pt; color: #666; font-style: italic; flex: 1; }
  .fx-timer {
    border: 1.5px solid #999; border-radius: 4px; padding: 1px 8px;
    font-size: 8pt; color: #555; white-space: nowrap;
  }
  .fx-drill-grid { display: grid; gap: 7px 12px; }
  .fx-drill-item {
    display: flex; align-items: baseline; gap: 5px;
    font-size: 10.5pt; padding: 3px 0;
  }
  .fx-drill-num { font-size: 8pt; color: #999; flex: 0 0 auto; min-width: 0.15in; }
  .fx-drill-q { flex: 0 1 auto; white-space: nowrap; }
  .fx-drill-blank {
    flex: 1 1 0.45in; min-width: 0.35in; border-bottom: 1.5px solid #777; height: 0.19in;
  }
  .fx-drill-box {
    flex: 0 0 0.42in; height: 0.3in; border: 1.5px solid #777; border-radius: 3px;
  }

  /* Comparison pairs */
  .fx-cmp-grid { display: grid; gap: 10px 18px; margin-bottom: 10px; }
  .fx-cmp {
    display: flex; align-items: center; gap: 7px;
    border-bottom: 1px solid #e8e8e8; padding-bottom: 5px;
  }
  .fx-cmp-side {
    flex: 1; text-align: center; font-size: 11.5pt; font-weight: bold;
  }
  .fx-cmp-box {
    flex: 0 0 0.36in; height: 0.28in; border: 1.5px solid #777; border-radius: 3px;
  }

  /* Fraction strips */
  .fx-strips { margin-bottom: 10px; }
  .fx-strip-row { display: flex; align-items: center; gap: 8px; margin-bottom: 0.09in; }
  .fx-strip-label { font-size: 8.5pt; color: #555; flex: 0 0 0.85in; text-align: right; }
  .fx-strip-blank { flex: 0 0 0.55in; height: 0.3in; border-bottom: 1.5px solid #111; }
  .fx-strip { display: flex; border: 1.5px solid #111; break-inside: avoid; }
  .fx-strip > span {
    flex: 1 1 0; border-right: 1px dashed #444;
    display: flex; align-items: center; justify-content: center;
    font-size: 8.5pt; font-weight: bold;
  }
  .fx-strip > span:last-child { border-right: none; }

  /* Fraction circles */
  .fx-circles { display: flex; flex-wrap: wrap; gap: 0.26in; margin-bottom: 8px; }
  .fx-circle-cell { text-align: center; }
  .fx-circle { border-radius: 50%; border: 1.75px solid #111; }
  .fx-caption { font-size: 8.5pt; color: #555; margin-top: 3px; }

  /* Area-model grids */
  .fx-areas { display: flex; flex-wrap: wrap; gap: 0.18in; margin-bottom: 8px; }
  .fx-area { display: grid; border: 1.75px solid #111; }
  .fx-area div { border: 0.5px solid #777; }

  /* Number line */
  .fx-nl-wrap { margin-bottom: 12px; break-inside: avoid; }
  .fx-nl-prompt { font-size: 9.5pt; margin-bottom: 14px; }
  .fx-nl { position: relative; border-top: 2px solid #111; height: 0.42in; display: flex; }
  .fx-nl-tick { flex: 1 1 0; position: relative; }
  .fx-nl-tick::before {
    content: ""; position: absolute; left: 0; top: 0;
    width: 1.5px; height: 0.15in; background: #111;
  }
  .fx-nl-tick:last-child::after {
    content: ""; position: absolute; right: 0; top: 0;
    width: 1.5px; height: 0.15in; background: #111;
  }
  .fx-nl-lab {
    position: absolute; top: 0.17in; left: 0; transform: translateX(-50%);
    font-size: 8.5pt; white-space: nowrap;
  }
  .fx-nl-lab.end { left: auto; right: 0; transform: translateX(50%); }

  /* Heart bar */
  .fx-hearts { display: flex; gap: 0.04in; margin-bottom: 6px; }
  .fx-heart { flex: 1 1 0; border: 1.5px solid #7f1d1d; display: flex; }
  .fx-heart span { flex: 1 1 0; border-right: 1px dotted #7f1d1d; }
  .fx-heart span:last-child { border-right: none; }
  .fx-heart span.on { background: #fca5a5; }

  /* Colour key */
  .fx-key { font-size: 9.5pt; line-height: 1.85; }
  .fx-sw {
    display: inline-block; width: 11px; height: 11px; border: 1px solid #444;
    vertical-align: -1px; margin-right: 5px;
  }
  .fx-row { display: flex; gap: 0.3in; align-items: center; margin: 6px 0 2px; flex-wrap: wrap; }

  /* Calibration ruler */
  .fx-ruler { height: 0.42in; border: 1.5px solid #111; display: flex; margin-bottom: 3px; }
  .fx-ruler div {
    flex: 1 1 0; border-right: 1px solid #111; font-size: 7.5pt;
    display: flex; align-items: flex-end; justify-content: flex-end; padding-right: 2px;
  }
  .fx-ruler div:last-child { border-right: none; }

  /* Cut-out cards */
  .fx-cards { display: grid; gap: 6px; margin-bottom: 8px; }
  .fx-card {
    border: 1.5px dashed #666; border-radius: 4px; padding: 8px 4px;
    text-align: center; font-size: 12pt; font-weight: bold; background: #fff;
  }

  /* Rich text sections (teacher guides, answer keys) */
  .fx-rt { margin-bottom: 11px; break-inside: avoid; }
  .fx-rt-head {
    font-size: 11pt; font-weight: bold; border-bottom: 1.5px solid;
    padding-bottom: 2px; margin-bottom: 5px;
  }
  .fx-rt p { font-size: 9.5pt; line-height: 1.55; margin-bottom: 5px; }
  .fx-rt ul { margin: 0 0 5px 18px; }
  .fx-rt li { font-size: 9.5pt; line-height: 1.5; margin-bottom: 2px; }
  .fx-rt-table { border-collapse: collapse; width: 100%; margin-bottom: 4px; }
  .fx-rt-table th {
    text-align: left; vertical-align: top; font-size: 9pt; font-weight: bold;
    padding: 3px 8px 3px 0; width: 1.5in; border-bottom: 1px solid #e5e5e5;
  }
  .fx-rt-table td {
    font-size: 9.5pt; padding: 3px 0; border-bottom: 1px solid #e5e5e5;
  }

  /* Cut line */
  .fx-cutline { border-top: 2px dashed #aaa; margin: 12px 0; position: relative; height: 0; }
  .fx-cutline::before {
    content: "\\2702"; position: absolute; left: 0; top: -9px;
    background: #fff; padding-right: 5px; font-size: 11pt; color: #999;
  }
</style>"""


def _font_css(audience: Audience) -> str:
    """Embedded typeface for the page body: Andika for the child, Recursive for the adult."""
    face, stack = font_face_css(audience), font_stack(audience)
    return f"<style>\n{face}  body {{ font-family: {stack}; }}\n</style>"


_HTML_WRAPPER = """\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>{title}</title>
  {css}
</head>
<body>
{body}
</body>
</html>"""


# ── Internal helpers ───────────────────────────────────────────────────────


def _h(text: Any) -> str:
    return _html.escape(str(text))


def _name_date() -> str:
    return (
        '<div class="name-date-row">' '<span>Name:</span><span class="short">Date:</span>' "</div>"
    )


def _answer_lines(n: int) -> str:
    lines = "".join('<div class="answer-line"></div>' for _ in range(n))
    return f'<div class="answer-lines">{lines}</div>'


def _questions(questions: list, default_lines: int) -> str:
    """Numbered prompts (dicts or plain strings), each followed by answer lines."""
    out = ""
    for i, q in enumerate(questions, 1):
        lines = q.get("response_lines", default_lines) if isinstance(q, dict) else default_lines
        prompt = q.get("prompt", "") if isinstance(q, dict) else str(q)
        out += (
            f'<div class="question">'
            f'<div class="question-prompt">{i}. {_h(prompt)}</div>'
            f"{_answer_lines(lines)}"
            f"</div>"
        )
    return out


def _graph_questions(questions: list) -> str:
    """Render a numbered question block (with answer lines) below a graph."""
    if not questions:
        return ""
    return f'<div class="graph-questions"><h3>Read the Graph</h3>{_questions(questions, 1)}</div>'


def _paragraphs(text: str) -> str:
    """Blank-line-separated text as escaped <p> elements, empty paragraphs dropped."""
    return "".join(f"<p>{_h(p.strip())}</p>" for p in text.split("\n\n") if p.strip())


def _passage_html(text: str, picture: str = "", size: float = 104) -> str:
    """The passage, with a picture to color in its corner where the page names one. The words
    run round it."""
    found = art.find(picture) if picture else None
    pic = art.image(found, size, cls="passage-pic") if found else ""
    return f'<div class="passage">{pic}{_paragraphs(text)}</div>'


# The head's ground, lighter than the day's light colour so that a picture stands out on it.
_HEAD_TINT = {
    "#dbeafe": "#e8effd",
    "#dcfce7": "#e6f4ea",
    "#ffe4e6": "#fbe9ee",
    "#ffedd5": "#fdeee4",
    "#ccfbf1": "#e2f3f1",
    "#fef3c7": "#fdf5e3",
}
_LONG_TITLE = 46  # letters; longer ones print smaller, so most still take one line


def _tint(light: str) -> str:
    return _HEAD_TINT.get(light, light)


def _day_header(
    day_label: str, primary: str, title: str = "", picture: str = "", roomy: bool = False
) -> str:
    """The tinted page head: the day, the title once and, when the week names one the library
    has, a color picture. ``roomy`` is the taller head of the picture pages."""
    found = art.find(picture) if picture else None
    # The picture repeats what the title says, so a screen reader skips it.
    pic = (
        art.image(found, 84 if roomy else 60, color=True, label=None, cls="day-header-pic")
        if found
        else ""
    )
    long = len(title) > (_LONG_TITLE if not roomy else 34) - (8 if found else 0)
    title_html = (
        f'<div class="ws-title{" long" if long else ""}" style="color:{primary};">{_h(title)}</div>'
        if title
        else ""
    )
    return (
        f'<div class="day-header{" roomy" if roomy else ""}" '
        f'style="background:{_tint(get_day_palette(day_label)[1])};"><div class="day-header-text">'
        f'<div class="day-header-label" style="background:{primary};">{_h(day_label)}</div>'
        f"{title_html}</div>{pic}</div>"
    )


def _title_block(title: str, primary: str) -> str:
    return (
        f'<div class="ws-title" style="color:{primary};border-bottom-color:{primary};">'
        f"{_h(title)}</div>"
    )


def page_head_html(
    day_label: str, title: str | None, instructions: str | None, picture: str = ""
) -> str:
    """The standard page head for a page whose renderer prints none of its own: the day,
    the title, the name and date line and the instructions (title and instructions optional)."""
    primary, _light = get_day_palette(day_label)
    head = _head(day_label, title or "", primary, picture)
    parts = ([head] if head else []) + [_name_date()]
    if instructions:
        parts.append(f'<div class="ws-instructions">{_h(instructions)}</div>')
    return "\n".join(parts)


def attached_html(fragment: str) -> str:
    """A small block (a hands-on card, a note) printed on a page that belongs to another kind."""
    return f'<div class="fx-attached">{fragment}</div>'


def _head(day_label: str, title: str, primary: str, picture: str = "", roomy: bool = False) -> str:
    """Day, title and picture; without a day (an offline script's loose page) just the title."""
    if day_label:
        return _day_header(day_label, primary, title, picture, roomy)
    return _title_block(title, primary) if title else ""


def _without_day_prefix(title: str, day_label: str) -> str:
    """Drop a leading "Monday: " from *title* on a Monday page, where the bar says it already."""
    prefix = rf"^\s*{re.escape(day_label)}(?::|\s+[\u2013\u2014-])\s+(?=\S)"
    return re.sub(prefix, "", title, flags=re.I)


def _sheet_head(
    data: dict, title: str, primary: str, instructions: str, roomy: bool = False
) -> str:
    """Standard worksheet top: the head, the name/date row, the instructions (already escaped)."""
    head = _head(data.get("day_label", ""), title, primary, data.get("head_picture") or "", roomy)
    how = f'\n<div class="ws-instructions">{instructions}</div>' if instructions else ""
    return f"{head}\n{_name_date()}{how}"


# ── Worksheet render functions ─────────────────────────────────────────────


def _render_reading(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Reading Comprehension")
    questions = data.get("questions", [])
    vocab = data.get("vocabulary", [])

    v_html = ""
    if vocab:
        items_html = ""
        for v in vocab:
            term = v.get("term", "") if isinstance(v, dict) else str(v)
            defn = v.get("definition", "") if isinstance(v, dict) else ""
            items_html += (
                f'<div class="vocab-item">'
                f'<span class="vocab-term">{_h(term)}:</span> '
                f'<span class="vocab-def">{_h(defn)}</span>'
                f"</div>"
            )
        v_html = (
            f'<div class="vocab-section"><h3>Words to Know</h3>'
            f'<div class="vocab-grid">{items_html}</div></div>'
        )

    qs_html = ""
    if questions:
        qs_html = (
            f'<div class="questions-section"><h3>Questions</h3>{_questions(questions, 2)}</div>'
        )

    instructions = _h(data.get("instructions", "Read the passage, then answer the questions."))
    passage_title = _h(data.get("passage_title", ""))

    sizes = reading_layout.fit(data, data.get("grade"), data.get("foot_px") or 0)
    if sizes is not None:  # larger type: the numbers head the questions, the words run on
        qs_html = _questions(questions, 2)
        words = "".join(
            (
                f'<span><b>{_h(v.get("term", ""))}:</b> {_h(v.get("definition", ""))}</span> '
                if isinstance(v, dict)
                else f"<span><b>{_h(v)}</b></span> "
            )
            for v in vocab
        )
        head = f'<b style="color:{primary}">Words to Know</b>'
        v_html = f'<div class="words">{head}{words}</div>' if vocab else ""
    page = f"""
{_sheet_head(data, title, primary, instructions)}
<div class="passage-title">{passage_title}</div>
{_passage_html(data.get("passage", ""), data.get("picture") or "", (sizes or {}).get("art") or 104)}
{qs_html}
{v_html}
"""
    if sizes is None:
        return page
    look = ";".join(f"--{k}:{v:g}px" for k, v in sizes.items() if k != "art")
    return f'{reading_layout.CSS}\n<div class="rd" style="{look}">{page}</div>\n'


def _render_feature_matrix(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Feature Matrix")
    items = data.get("items", [])
    properties = data.get("properties", [])

    headers = f'<th class="fm-item-col" style="background:{primary};">Name</th>'
    for prop in properties:
        headers += f'<th style="background:{primary};">{_h(prop)}</th>'

    rows = ""
    for item in items:
        cells = f'<td class="fm-item-cell">{_h(item)}</td>'
        for _ in properties:
            cells += '<td class="fm-check-cell">&#9744;</td>'
        rows += f"<tr>{cells}</tr>"

    instructions = _h(data.get("instructions", "Check the box if the statement is true."))

    return f"""
{_sheet_head(data, title, primary, instructions)}
<div class="feature-matrix-wrapper">
<table class="feature-matrix">
  <thead><tr>{headers}</tr></thead>
  <tbody>{rows}</tbody>
</table>
</div>
"""


def _render_tree_map(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Tree Map")
    root_label = data.get("root_label", "")
    branches = data.get("branches", [])
    cols = data.get("columns", min(len(branches), 4) or 4)
    word_bank = data.get("word_bank", [])

    branches_html = ""
    for branch in branches:
        name = (
            branch.get("name", branch.get("label", "")) if isinstance(branch, dict) else str(branch)
        )
        prefilled = branch.get("prefilled", []) if isinstance(branch, dict) else []
        # Support both blank_count and slot_count field names
        blank_count = (
            branch.get("blank_count", branch.get("slot_count", 1))
            if isinstance(branch, dict)
            else 1
        )

        slots_html = ""
        for item in prefilled:
            slots_html += f'<div class="tm-slot prefilled">{_h(item)}</div>'
        for _ in range(blank_count):
            slots_html += '<div class="tm-slot blank">_______________</div>'

        branches_html += (
            f'<div class="tm-branch" style="border-color:{primary};">'
            f'<div class="tm-branch-name" style="color:{primary};">{_h(name)}</div>'
            f"{slots_html}"
            f"</div>"
        )

    wb_html = ""
    if word_bank:
        tiles = "".join(f'<span class="ctm-wb-tile">{_h(w)}</span>' for w in word_bank)
        wb_html = (
            f'<div class="ctm-word-bank" style="margin-top:10px;">'
            f'<div class="ctm-wb-label">Word Bank — write each word in the correct branch above:</div>'
            f'<div class="ctm-wb-tiles">{tiles}</div>'
            f"</div>"
        )

    instructions = _h(data.get("instructions", "Fill in the tree map."))

    return f"""
{_sheet_head(data, title, primary, instructions)}
<div class="tm-root-row">
  <div class="tm-root" style="border-color:{primary};color:{primary};">{_h(root_label)}</div>
</div>
<div class="tm-branches-grid" style="grid-template-columns:repeat({cols},1fr);">
{branches_html}
</div>
{wb_html}
"""


def _render_odd_one_out(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Odd One Out")
    rows = data.get("rows", [])

    rows_html = ""
    for i, row in enumerate(rows, 1):
        items = row.get("items", []) if isinstance(row, dict) else list(row)
        items_html = "".join(
            f'<div class="oo-item" style="border-color:{primary};">{_h(it)}</div>' for it in items
        )
        reasoning_lines = row.get("reasoning_lines", 1) if isinstance(row, dict) else 1
        rows_html += (
            f'<div class="oo-group">'
            f'<div class="oo-number">Row {i}</div>'
            f'<div class="oo-items-row">{items_html}</div>'
            f'<div class="oo-answer-row">Circle the one that does NOT belong.&nbsp; Why?'
            f"{_answer_lines(reasoning_lines)}"
            f"</div></div>"
        )

    instructions = _h(
        data.get("instructions", "Circle the one that does NOT belong. Tell a grown-up why!")
    )

    return f"""
{_sheet_head(data, title, primary, instructions)}
{rows_html}
"""


_SHEET_PX, _SPARE_PX = 969, 16


def _room_px(data: dict, roomy: bool = True) -> float | None:
    """The height below a page's head and instructions, when the packet says what else prints on
    the sheet (``foot_px``); None for a loose page, which keeps its plain sizes."""
    if data.get("foot_px") is None:
        return None
    title, how = str(data.get("title") or ""), str(data.get("instructions") or "x")
    if roomy:
        head = 158 + 26 * math.ceil(len(how) / 78) + (30 if len(title) > 52 else 0)
    else:
        head = 122 + 20 * math.ceil(len(how) / 104) + (24 if len(title) > 60 else 0)
    return _SHEET_PX - _SPARE_PX - data["foot_px"] - head


def _picture_list(names: Any, count: int) -> list:
    """The library's picture for each of ``count`` items (None where it has none), or [] when
    the page asks for none."""
    names = list(names or [])[:count]
    found = [art.find(n) if n else None for n in names]
    return found + [None] * (count - len(found)) if any(found) else []


def _pictured(pictures: list, i: int, size: float, text: str) -> str:
    """An item's words with its picture before them. The words name it, so a screen reader is
    told what the drawing shows only when that is something else."""
    if not pictures or pictures[i] is None:
        return text
    return f'<span class="with-pic">{art.image(pictures[i], size)}<span>{text}</span></span>'


def _render_matching(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Matching")
    left_items = data.get("left_items", [])
    right_items = data.get("right_items", [])

    rows_html = ""
    left_art = _picture_list(data.get("left_pictures"), len(left_items))
    right_art = _picture_list(data.get("right_pictures"), len(right_items))
    size = min(92, 590 // max(1, len(left_items)) - 26)
    drawn = bool(left_art or right_art)
    large, row_px = drawn, 0.0
    if (room := _room_px(data, drawn)) is not None and left_items:
        each = room / len(left_items) - 10
        size = min(size, each - 14)
        longest = max(len(str(x)) for x in [*left_items, *right_items])
        # Without pictures: taller rows and larger words, where every row gets the height.
        if not drawn and each >= 24 + 22 * math.ceil(longest / 34):
            large, row_px = True, min(74.0, each)
    row_style = f' style="min-height:{row_px:.0f}px"' if row_px else ""
    for i, (left, right) in enumerate(zip(left_items, right_items, strict=False), 1):
        ltext = left if isinstance(left, str) else left.get("text", "")
        rtext = right if isinstance(right, str) else right.get("text", "")
        rows_html += (
            f'<div class="matching-row{" drawn" if large else ""}"{row_style}>'
            f'<div class="matching-number">{i}.</div>'
            f'<div class="matching-left">{_pictured(left_art, i - 1, size, _h(ltext))}</div>'
            f'<div class="matching-line"></div>'
            f'<div class="matching-right">{_pictured(right_art, i - 1, size, _h(rtext))}</div>'
            f"</div>"
        )

    instructions = _h(
        data.get(
            "instructions", "Draw a line from each item on the left to its match on the right."
        )
    )

    return f"""
{_sheet_head(data, title, primary, instructions, drawn)}
{rows_html}
"""


def _render_cause_effect(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Cause and Effect")
    pairs = data.get("pairs", [])

    pairs_html = ""
    for pair in pairs:
        cause = _h(pair.get("cause", ""))
        effect = pair.get("effect", "")
        effect_lines = pair.get("effect_lines", 2)

        cause_html = f'<div class="ce-label">Cause</div>' f'<div class="ce-text">{cause}</div>'
        if effect:
            effect_body = (
                f'<div class="ce-label">Effect</div>' f'<div class="ce-text">{_h(effect)}</div>'
            )
        else:
            effect_body = '<div class="ce-label">Effect (write your answer)</div>' + _answer_lines(
                effect_lines
            )

        pairs_html += (
            f'<div class="cause-effect-pair">'
            f'<div class="ce-cause">{cause_html}</div>'
            f'<div class="ce-arrow">&#8594;</div>'
            f'<div class="ce-effect">{effect_body}</div>'
            f"</div>"
        )

    instructions = _h(data.get("instructions", "Read each cause. Write or identify the effect."))

    def height(s: float) -> float:
        def said(text: str) -> float:  # half the sheet, less the arrow and the padding
            return _text_rows(text, 12.67 * s * 1.08, 318) * 12.67 * s * 1.3 + 3

        return sum(
            max(
                68,
                12 * s * 1.5 + 18 + max(
                    said(p.get("cause", "")),
                    said(p["effect"]) if p.get("effect")
                    else int(p.get("effect_lines", 2)) * (22 * s + 3) + 6,
                ),
            ) + 12 * s
            for p in pairs
        )  # fmt: skip

    return f"""
{_sheet_head(data, title, primary, instructions)}
{_grown(pairs_html, _type_scale(data, height))}
"""


def _render_frayer_model(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Frayer Model")
    entries = data.get("entries", [])
    quad_labels = data.get(
        "quadrant_labels", ["Definition", "Characteristics", "Examples", "Non-Examples"]
    )

    entries_html = ""
    for entry in entries:
        word = _h(entry.get("word", ""))
        quads = entry.get("quadrants", {})

        cells_html = ""
        for label in quad_labels:
            content = quads.get(label, "")
            if isinstance(content, list):
                content_html = "<ul style='padding-left:14px;margin:0;'>"
                for item in content:
                    content_html += f"<li>{_h(item)}</li>"
                content_html += "</ul>"
            elif content:
                content_html = _h(content)
            else:
                content_html = _answer_lines(3)

            cells_html += (
                f'<div class="frayer-cell">'
                f'<div class="frayer-cell-label">{_h(label)}</div>'
                f"{content_html}"
                f"</div>"
            )

        entries_html += (
            f'<div class="frayer-entry">'
            f'<div class="frayer-word-box" style="background:{light};border-color:{primary};">{word}</div>'
            f'<div class="frayer-grid" style="border-color:{primary};">{cells_html}</div>'
            f"</div>"
        )

    instructions = _h(data.get("instructions", "Fill in each section of the Frayer Model."))

    return f"""
{_sheet_head(data, title, primary, instructions)}
{entries_html}
"""


_CUT_WORDS = r"(?:cut|cutting|glue|paste|snip)"
_CUTS = re.compile(rf"\b{_CUT_WORDS}\b", re.I)
_NOT_ONLY_CUT = re.compile(
    rf"\b(?:don['’]t|do not|never|no|without)\s+(?:\w+\s+)?{_CUT_WORDS}\b"
    rf"|\b{_CUT_WORDS}\s+or\s+write\b|\bwrite\s+or\s+{_CUT_WORDS}\b",
    re.I,
)


def _asks_to_cut(instructions: Any) -> bool:
    """Whether a page's own instructions have the child cut its pieces out (and not "cut or
    write", or "don't cut")."""
    text = str(instructions or "")
    return bool(_CUTS.search(text)) and not _NOT_ONLY_CUT.search(text)


# Cut-out tiles: big enough for a small child's scissors; phrases print smaller than words.
_TILE_W_IN, _TILE_H_IN, _TILE_GAP_IN = 1.5, 0.6, 0.12
_TILE_PIC_PX = 52  # a picture on a tile, which makes the tile about as tall as the picture


def _cut_sort_sizes(
    texts: list[str], n_boxes: int, columns: int, pictured: bool = False
) -> tuple[float, float, int]:
    """For a sort the child cuts out: how tall each box is, how wide a tile may be, and the
    tiles' font size in points. A tile is never wider than its box, and a box has room for its
    share of the tiles and one more, while boxes, uncut tiles and page head stay on one sheet."""
    columns, n_boxes = max(columns, 1), max(n_boxes, 1)
    font = 14 if max((len(t) for t in texts), default=0) <= 16 else 11
    box_w = 7.5 / columns - 0.4
    widest = round(max(_TILE_W_IN, min(3.2, box_w)), 2)
    pic = _TILE_PIC_PX / 96 + 0.1 if pictured else 0
    widths = [min(widest, max(_TILE_W_IN, len(t) * font * 0.0075 + 0.25 + pic)) for t in texts]

    row_h = max(_TILE_H_IN, pic) + _TILE_GAP_IN
    per_row = max(1, int((box_w + _TILE_GAP_IN) / (max(widths, default=1) + _TILE_GAP_IN)))
    box_rows = math.ceil((math.ceil(len(texts) / n_boxes) + 1) / per_row)
    bank_rows, used = 1, 0.0
    for w in widths:
        if used and used + w > 7.2:
            bank_rows, used = bank_rows + 1, 0.0
        used += w + _TILE_GAP_IN
    room = ((7.5 if pictured else 8.2) - 0.5 - bank_rows * row_h) / math.ceil(
        n_boxes / columns
    ) - 0.1
    return round(max(0.75, min(0.45 + box_rows * row_h, room)), 2), widest, font


_TILE_GAP_PX = 12


def _picture_tiles(
    texts: list[str], n_boxes: int, columns: int, room: float
) -> tuple[int, int, int, int] | None:
    """Tiles to cut with the picture over its word: the picture's size, the boxes' height, the
    tiles' width and the space beside each, in px, as large as the sheet takes. A box holds its
    share of the tiles and one more. None when even small ones don't fit."""
    columns, n_boxes = max(columns, 1), max(n_boxes, 1)
    word = max((picture_pages.text_width(t, 18) for t in texts), default=0) + 22
    for pic in range(104, 47, -4):
        wide = math.ceil(max(pic + 26, word))
        tall = pic + 44 + _TILE_GAP_PX
        across = int((716 / columns - 24 + _TILE_GAP_PX) / (wide + _TILE_GAP_PX))
        if across < 1:
            continue
        bank_rows = math.ceil(len(texts) / int(690 / (wide + _TILE_GAP_PX)))
        bank = bank_rows * tall
        box = math.ceil((math.ceil(len(texts) / n_boxes) + 1) / across) * tall + 44
        rows = math.ceil(n_boxes / columns)
        if bank + rows * (box + 10) + 62 <= room:
            in_row = math.ceil(len(texts) / bank_rows)  # rows of the same length: 4 and 4
            beside = int(min(60, 690 / in_row - wide - 5))  # the row's own 5 px gaps
            spare = (room - bank - 62) / rows - 10
            return pic, int(min(spare, box * 1.2)), wide, max(_TILE_GAP_PX, beside)
    return None


def _render_word_sort(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Word Sort")
    categories = data.get("categories", [])
    tiles = data.get("tiles", [])
    col_count = data.get("columns", len(categories) or 1)
    col_count = min(col_count, len(categories) or 1)  # a spare column would stand empty

    cut = _asks_to_cut(data.get("instructions"))
    box_cls, box_style = "ws-category", f"border-color:{primary};"
    tile_cls, tile_style = "ws-tile", ""
    caption = "Word Bank — write each word in the correct box above:"
    pic_px = 0
    if cut:
        texts = [str(x if isinstance(x, str) else x.get("word", "")) for x in tiles]
        pictured = any(_picture_list(data.get("tile_pictures"), len(tiles)))
        box_h, tile_max, tile_pt = _cut_sort_sizes(texts, len(categories), col_count, pictured)
        stacked = None
        if pictured and (room := _room_px(data)) is not None:
            stacked = _picture_tiles(texts, len(categories), col_count, room)
        box_cls += " ws-category-cut"
        box_style += f"min-height:{box_h}in;"
        tile_cls += " ws-tile-cut"
        tile_style = (
            f' style="min-width:{_TILE_W_IN}in;min-height:{_TILE_H_IN}in;max-width:{tile_max}in;'
            f"margin-right:{_TILE_GAP_IN}in;margin-bottom:{_TILE_GAP_IN}in;border:1.5px dashed #555;"
            "display:inline-flex;align-items:center;justify-content:center;text-align:center;"
            f'white-space:normal;font-size:{tile_pt}pt;"'
        )
        if stacked:
            pic_px, box_px, wide_px, beside = stacked
            box_style = f"border-color:{primary};min-height:{box_px / 96:.2f}in;"
            tile_cls += " stacked"
            tile_style = (
                f' style="width:{wide_px}px;margin-right:{beside}px;'
                f'margin-bottom:{_TILE_GAP_PX}px;"'
            )
        caption = "Cut out each piece and put it in its box above:"

    cats_html = ""
    for cat in categories:
        label = cat.get("label", cat) if isinstance(cat, dict) else str(cat)
        cats_html += (
            f'<div class="{box_cls}" style="{box_style}">'
            f'<div class="ws-category-label" style="color:{primary};">{_h(label)}</div>'
            f"</div>"
        )

    tile_art = _picture_list(data.get("tile_pictures"), len(tiles))
    pic_px = pic_px or (_TILE_PIC_PX if cut else 56)
    if tile_art and not cut:  # drawings make the page the child's: room to write each word large
        tile_cls += " ws-tile-drawn"
        lines = math.ceil(len(tiles) / max(1, len(categories))) + 1
        rows_of_boxes = math.ceil(len(categories) / max(1, col_count))
        tall = min(0.45 + 0.5 * lines, 4.4 / rows_of_boxes)
        if (room := _room_px(data)) is not None:
            for pic_px in (84, 72, 56):
                wide = sum(picture_pages.text_width(str(t), 18) + pic_px + 44 for t in tiles)
                bank = 54 + (pic_px + 18) * math.ceil(wide / 600)
                spare = (room - bank) / rows_of_boxes - 10
                if spare >= tall * 96:
                    break
            tall = max(0.75, min(spare / 96, tall * 1.35))
        cats_html = cats_html.replace(
            f'style="{box_style}', f'style="{box_style}min-height:{tall:.2f}in;'
        )
    elif not cut and (room := _room_px(data, roomy=False)) is not None and tiles:
        # No drawings: boxes with a line's room for each word, as far as the sheet allows.
        rows_of_boxes = math.ceil(len(categories) / max(1, col_count))
        bank = 60 + 34 * math.ceil(sum(len(str(t)) * 8 + 32 for t in tiles) / 640)
        lines = math.ceil(len(tiles) / max(1, len(categories))) + 2
        tall = min(44 + 42 * lines, (room - bank) / rows_of_boxes - 10)
        if tall > 72:
            cats_html = cats_html.replace(
                f'style="{box_style}', f'style="{box_style}min-height:{tall:.0f}px;'
            )
            tile_cls += " ws-tile-large"
    tiles_html = "".join(
        f'<span class="{tile_cls}"{tile_style}>'
        f'{_pictured(tile_art, i, pic_px, _h(t if isinstance(t, str) else t.get("word", "")))}'
        "</span>"
        for i, t in enumerate(tiles)
    )

    instructions = _h(data.get("instructions", "Cut or write each word into the correct category."))
    col_style = f"grid-template-columns:repeat({col_count},1fr);"

    return f"""
{_sheet_head(data, title, primary, instructions, bool(tile_art))}
<div class="word-sort-categories" style="{col_style}">
{cats_html}
</div>
<div class="ws-tile-bank">
  <div class="ws-tile-bank-label">{caption}</div>
  <div class="ws-tiles">{tiles_html}</div>
</div>
"""


def _render_writing_scaffold(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Writing Scaffold")
    topic = data.get("topic", "")
    sections = data.get("sections", [])

    topic_html = ""
    if topic:
        topic_html = f'<div style="font-size:11pt;font-weight:bold;margin-bottom:8px;color:{primary};">Topic: {_h(topic)}</div>'

    secs_html = ""
    for sec in sections:
        label = sec.get("label", "") if isinstance(sec, dict) else str(sec)
        starter = sec.get("starter", "") if isinstance(sec, dict) else ""
        lines = sec.get("lines", 3) if isinstance(sec, dict) else 3

        starter_html = ""
        if starter:
            starter_html = f'<div class="scaffold-starter">{_h(starter)}</div>'

        secs_html += (
            f'<div class="scaffold-section">'
            f'<div class="scaffold-part-label" style="color:{primary};">{_h(label)}</div>'
            f"{starter_html}"
            f"{_answer_lines(lines)}"
            f"</div>"
        )

    instructions = _h(data.get("instructions", "Use the sections below to organize your writing."))

    def height(s: float) -> float:
        def section(sec: Any) -> float:
            sec = sec if isinstance(sec, dict) else {}
            starter = _text_rows(sec.get("starter", ""), 13.34 * s, 700) * 20 * s
            return (
                20 * s + 2 + (starter + 12 if starter else 0) + sec.get("lines", 3) * (22 * s + 3)
            )

        named = _text_rows(f"Topic: {topic}", 14.67 * s * 1.08, 720) * 22 * s + 8 if topic else 0
        return named + sum(section(sec) + 6 + 12 * s for sec in sections)

    body = f"{topic_html}\n{secs_html}"
    return f"""
{_sheet_head(data, title, primary, instructions)}
{_grown(body, _type_scale(data, height))}
"""


def _render_t_chart(data: dict, primary: str, light: str) -> str:
    """Two or three headed columns of blank rows. ``row_height_in`` makes the rows taller than the
    default 0.25 in (the packet sets it when the sheet has room)."""
    title = data.get("title", "T-Chart")
    columns = data.get("columns", ["Column A", "Column B"])
    row_count = data.get("row_count", 8)
    word_bank = data.get("word_bank", [])

    wb_html = ""
    if word_bank:
        tiles = "".join(f'<span class="ws-tile">{_h(w)}</span>' for w in word_bank)
        wb_html = (
            f'<div class="t-chart-word-bank">'
            f'<div class="t-chart-word-bank-label">Word Bank:</div>'
            f'<div class="ws-tiles" style="margin-top:4px;">{tiles}</div>'
            f"</div>"
        )

    col_headers = "".join(f'<th style="background:{primary};">{_h(c)}</th>' for c in columns)
    tall = data.get("row_height_in")
    cell = f'<td style="height:{float(tall):g}in;"></td>' if tall else "<td></td>"
    rows = "".join("<tr>" + cell * len(columns) + "</tr>" for _ in range(row_count))

    instructions = _h(data.get("instructions", "Fill in the T-Chart."))

    return f"""
{_sheet_head(data, title, primary, instructions)}
{wb_html}
<table class="t-chart">
  <thead><tr>{col_headers}</tr></thead>
  <tbody>{rows}</tbody>
</table>
"""


def _render_bar_graph(data: dict, primary: str, light: str) -> str:
    """Render a bar graph.

    Two modes, chosen by whether ``values`` is supplied:
      * ``values`` omitted / None  -> a blank grid the student fills in (colours the bars).
      * ``values`` given           -> pre-filled coloured bars for the student to *read*.

    Data keys: title, instructions, categories (list[str]), values (list[int|float]|None),
    y_max, y_step, x_label, y_label, height_in, show_values (bool), questions (list).
    """
    title = data.get("title", "Bar Graph")
    categories = data.get("categories", [])
    values = data.get("values")
    y_max = data.get("y_max", 10) or 10
    y_step = data.get("y_step", 1) or 1
    x_label = data.get("x_label", "")
    y_label = data.get("y_label", "")
    height_in = data.get("height_in", 2.5)
    show_values = data.get("show_values", False)
    questions = data.get("questions", [])

    steps = max(1, round(y_max / y_step))

    # Horizontal gridlines + y-axis tick labels, aligned by percentage from the top.
    gridlines_html = ""
    ticks_html = ""
    for i in range(steps + 1):
        value = round(i * y_step, 4)
        value_label = int(value) if float(value).is_integer() else value
        top_pct = (1 - (value / y_max)) * 100
        gridlines_html += f'<div class="bg-gridline" style="top:{top_pct:.4f}%;"></div>'
        ticks_html += f'<div class="bg-tick" style="top:{top_pct:.4f}%;">{value_label}</div>'

    # Bars, one lane per category.
    lanes_html = ""
    for idx in range(len(categories)):
        bar = ""
        if values is not None and idx < len(values) and values[idx] is not None:
            v = values[idx]
            h_pct = max(0.0, min(100.0, (v / y_max) * 100))
            v_disp = int(v) if float(v).is_integer() else v
            val_lbl = f'<span class="bg-bar-val">{_h(v_disp)}</span>' if show_values else ""
            bar = (
                f'<div class="bg-bar" style="height:{h_pct:.4f}%;'
                f'background:{light};border-color:{primary};">{val_lbl}</div>'
            )
        lanes_html += f'<div class="bg-lane">{bar}</div>'

    xlabels_html = "".join(f'<div class="bg-xlabel">{_h(c)}</div>' for c in categories)

    ytitle_html = f'<div class="bg-ytitle">{_h(y_label)}</div>'
    xtitle_html = (
        f'<div class="bg-xrow"><div class="bg-xspacer"></div>'
        f'<div class="bg-xtitle">{_h(x_label)}</div></div>'
        if x_label
        else ""
    )

    default_instr = (
        "Read the bars to answer the questions."
        if values is not None
        else "Colour in a bar for each group to show how many you counted."
    )
    instructions = _h(data.get("instructions", default_instr))

    return f"""
{_sheet_head(data, title, primary, instructions)}
<div class="bg-wrap">
  <div class="bg-flex">
    {ytitle_html}
    <div class="bg-ticks">{ticks_html}</div>
    <div class="bg-plot" style="height:{height_in}in;">
      {gridlines_html}
      <div class="bg-lanes">{lanes_html}</div>
    </div>
  </div>
  <div class="bg-xrow"><div class="bg-xspacer"></div><div class="bg-xlabels">{xlabels_html}</div></div>
  {xtitle_html}
</div>
{_graph_questions(questions)}
"""


def _singular(noun: str) -> str:
    """'birds' -> 'bird', 'puppies' -> 'puppy', 'boxes' -> 'box'. A guess for the common
    regular plurals; a pictograph can name its own with ``unit_singular``."""
    words = noun.split(" ")
    w = words[-1]
    low = w.lower()
    if low.endswith("ies") and len(w) > 3:
        w = w[:-3] + "y"
    elif low.endswith(("ches", "shes", "xes", "sses", "zes")):
        w = w[:-2]
    elif low.endswith("s") and not low.endswith(("ss", "us", "is")):
        w = w[:-1]
    return " ".join(words[:-1] + [w])


def _render_pictograph(data: dict, primary: str, light: str) -> str:
    """Render a pictograph (picture graph).

    Two modes per row, chosen by whether ``symbols`` is supplied:
      * blank -> a strip of empty cells for the student to draw symbols in.
      * given -> that many symbol icons drawn for the student to *read*.

    Data keys: title, instructions, symbol (emoji/char), per_symbol (int), unit_label,
    rows (list of {label, symbols}), blank (bool, force all rows blank), max_symbols (int
    width of blank strips), questions (list).
    """
    title = data.get("title", "Pictograph")
    symbol = data.get("symbol", "⭐")
    per_symbol = data.get("per_symbol", 1)
    unit_label = data.get("unit_label", "")
    rows = data.get("rows", [])
    blank = data.get("blank", False)
    max_symbols = data.get("max_symbols", 10)
    questions = data.get("questions", [])

    per_disp = int(per_symbol) if float(per_symbol).is_integer() else per_symbol
    week_picture = art.find(data["picture"]) if data.get("picture") else None
    row_pictures = [
        (art.find(r["picture"]) if isinstance(r, dict) and r.get("picture") else None)
        or week_picture
        for r in rows
    ]
    # A drawing of several things would read as more than one symbol.
    row_pictures = [p if p and not p.several else None for p in row_pictures]
    most = max([int(r.get("symbols") or 0) for r in rows if isinstance(r, dict)] or [0])
    drawn = min(58, 400 // max(1, len(rows)) - 12, 540 // max(1, most) - 4)
    fitted: tuple[float, float] | None = None
    if any(row_pictures) and (room := _room_px(data)) is not None:
        asked = sum(
            24 * math.ceil(len(q.get("prompt", "")) / 72) + 31 * int(q.get("response_lines", 1)) + 9
            for q in questions
        )
        each = (room - 44 - 50 - asked) / max(1, len(rows)) - 14
        # Without their squares' margins, and as wide as the longest row allows. Every mark in the
        # graph takes the same width, so a longer row always means more.
        found = [art.ink(p) for p in row_pictures if p]
        mark_high = max(28.0, min(80.0, each))
        widest = max(w / h for _x, _y, w, h in found) * mark_high
        mark_wide = min(550 / max(1, most) - 5, 120.0, widest)
        mark_high = min(mark_high, max(mark_wide * h / w for _x, _y, w, h in found))
        fitted = (mark_wide, mark_high)
    row_symbols = {r.get("symbol") for r in rows if isinstance(r, dict) and r.get("symbol")}
    shown = "picture" if row_symbols or any(row_pictures) else symbol  # rows' own symbols
    key_text = f"Key:  each {shown} = {per_disp}"
    if unit_label:
        unit = unit_label
        if per_disp == 1:
            unit = data.get("unit_singular") or _singular(unit_label)
        key_text += f" {unit}"
    key_html = (
        f'<div class="pg-key" style="background:{light};color:{primary};">{_h(key_text)}</div>'
    )

    rows_html = ""
    for row, row_picture in zip(rows, row_pictures, strict=True):
        label = row.get("label", "") if isinstance(row, dict) else str(row)
        count = row.get("symbols") if isinstance(row, dict) else None
        if blank or count is None:
            cells = "".join('<span class="pg-cell"></span>' for _ in range(max_symbols))
            symbols_html = cells
        else:
            mark = (row.get("symbol") if isinstance(row, dict) else None) or symbol
            if row_picture and fitted:
                one = art.trimmed(row_picture, *fitted, cls="pg-pic")
            else:
                one = art.image(row_picture, drawn) if row_picture else _h(mark)
            symbols_html = one * int(count)
        rows_html += (
            f'<div class="pg-row">'
            f'<div class="pg-label">{_h(label)}</div>'
            f'<div class="pg-symbols">{symbols_html}</div>'
            f"</div>"
        )

    default_instr = (
        "Draw the right number of pictures in each row to match the key."
        if blank
        else "Count the pictures in each row. Remember the key!"
    )
    instructions = _h(data.get("instructions", default_instr))

    return f"""
{_sheet_head(data, title, primary, instructions, any(row_pictures))}
{key_html}
<div class="pg-table{" pg-drawn" if any(row_pictures) else ""}">{rows_html}</div>
{_graph_questions(questions)}
"""


# ── Content blocks (layout-agnostic) ───────────────────────────────────────
#
# These are composable page fragments rather than whole worksheets: a journal
# page is assembled from several of them.  They carry no day header of their
# own — the layout supplies that.


def _render_story_panel(data: dict, primary: str, light: str) -> str:
    """Narrative panel — the recurring-character beat that opens each day."""
    who = data.get("who", "")
    who_html = f'<span class="fx-who">{_h(who)}</span>' if who else ""
    return f'<div class="fx-story">{who_html}{_paragraphs(data.get("text", ""))}</div>'


def _render_doing_card(data: dict, primary: str, light: str) -> str:
    """Hands-on / outdoor activity, styled so it reads as not-desk-work."""
    label = data.get("label", "Go and do")
    text = data.get("text", "")
    return (
        f'<div class="fx-doing"><span class="fx-doing-label">{_h(label)}</span>' f"{_h(text)}</div>"
    )


def _render_note_box(data: dict, primary: str, light: str) -> str:
    return f'<div class="fx-note">{_h(data.get("text", ""))}</div>'


def _render_logo_badge(data: dict, primary: str, light: str) -> str:
    """
    A real vehicle-make logo with a small caption underneath — e.g. "Today's
    Truck: Peterbilt". ``src`` is expected to be a data URI the caller builds
    from a locally-embedded asset (never a remote/user-supplied URL).
    """
    src = data.get("src", "")
    alt = data.get("alt", "")
    caption = data.get("caption", "")
    cap_html = f'<div class="fx-logo-cap">{_h(caption)}</div>' if caption else ""
    return (
        f'<div class="fx-logo-badge" style="border-color:{primary};">'
        f'<img src="{_h(src)}" alt="{_h(alt)}" class="fx-logo-img">'
        f"{cap_html}</div>"
    )


def _render_cut_line(data: dict, primary: str, light: str) -> str:
    return '<div class="fx-cutline"></div>'


def _type_scale(data: dict, height: Callable[[float], float]) -> float:
    """How much larger than its plain size a page's type prints for a child up to grade 5: the
    most at which ``height`` (of the page below its instructions) keeps it on the sheet."""
    grade, room = data.get("grade"), _room_px(data, roomy=False)
    if grade is None or grade > 5 or room is None:
        return 1.0
    sizes = [1.5, 1.4, 1.3, 1.2, 1.1] if grade <= 2 else [1.3, 1.2, 1.1]
    return next((s for s in sizes if height(s) + 18 <= room), 1.0)  # 18: larger instructions


def _text_rows(text: str, size: float, wide: float) -> int:
    return math.ceil(picture_pages.text_width(text, size) * 1.06 / wide) if text else 0


def _grown(body: str, scale: float) -> str:
    return f'<div class="grown" style="--s:{scale:g}">{body}</div>' if scale > 1 else body


def _task_scale(data: dict, tasks: list) -> float:
    """``_type_scale`` of a page of tasks. 1 when one holds a figure, whose height isn't known."""
    if any(t.get("figure") for t in tasks):
        return 1.0
    wide = 720 - 34

    def height(s: float) -> float:
        prompt, detail = 13.34 * s, 12.67 * s
        return 12 + sum(
            max(25, _text_rows(t.get("prompt", ""), prompt * 1.08, wide) * prompt * 1.35 + 4)
            + (_text_rows(t["detail"], detail, wide) * detail * 1.4 + 4 if t.get("detail") else 0)
            + (float(t["drawing_height_in"]) * 96 + 10 if t.get("drawing_height_in") else 0)
            + int(t.get("response_lines") or 0) * (22 * s + 3) + 6 + 11 * s
            for t in tasks
        )  # fmt: skip

    return _type_scale(data, height)


def _render_task_list(data: dict, primary: str, light: str) -> str:
    """Numbered tasks. Each task may embed a figure block via ``figure`` and, with
    ``drawing_height_in``, a blank box to draw in above its answer lines."""
    tasks = data.get("tasks", [])
    start = int(data.get("start_number", 1))
    out = []
    for i, task in enumerate(tasks, start):
        prompt = task.get("prompt", "")
        detail = task.get("detail", "")
        detail_html = f'<div class="fx-task-detail">{_h(detail)}</div>' if detail else ""

        fig_html = ""
        figure = task.get("figure")
        if figure:
            fig_html = _render_block(figure.get("kind", ""), figure.get("data", {}), primary, light)

        answer = ""
        if task.get("drawing_height_in"):
            answer = (
                f'<div class="fx-draw" style="height:{float(task["drawing_height_in"]):g}in;'
                'border:1.5px solid #888;border-radius:4px;margin:4px 0 6px;"></div>'
            )
        if task.get("response_lines"):
            answer += _answer_lines(int(task["response_lines"]))

        out.append(
            f'<div class="fx-task">'
            f'<div class="fx-badge" style="background:{primary};">{i}</div>'
            f'<div class="fx-task-body">'
            f'<div class="fx-task-prompt">{_h(prompt)}</div>'
            f"{detail_html}{fig_html}{answer}"
            f"</div></div>"
        )
    scale = _task_scale(data, tasks)
    if scale > 1:
        return f'<div class="fx-tasks big" style="--s:{scale:g}">{"".join(out)}</div>'
    return "".join(out)


def _render_speed_math(data: dict, primary: str, light: str) -> str:
    """
    Warm-up / speed drill: a dense grid of short problems with answer slots.

    ``title`` defaults to empty so the block doubles as a bare problem grid inside
    a numbered task; pass one explicitly for a standalone warm-up.
    """
    title = data.get("title", "")
    instructions = data.get("instructions", "")
    problems = data.get("problems", [])
    columns = int(data.get("columns", 4))
    answer_style = data.get("answer_style", "blank")  # "blank" | "box"
    timer = data.get("timer", "")

    timer_html = f'<div class="fx-timer">{_h(timer)}</div>' if timer else ""
    inst_html = f'<div class="fx-drill-inst">{_h(instructions)}</div>' if instructions else ""
    slot_cls = "fx-drill-box" if answer_style == "box" else "fx-drill-blank"

    # Head is suppressed entirely when unlabelled, so the block can be reused as a
    # bare problem grid inside a numbered task without printing an empty rule.
    head_html = ""
    if title or instructions or timer:
        head_html = (
            f'<div class="fx-drill-head" style="border-color:{primary};">'
            f'<div class="fx-drill-title" style="color:{primary};">{_h(title)}</div>'
            f"{inst_html}{timer_html}</div>"
        )

    items = []
    for i, prob in enumerate(problems, 1):
        if isinstance(prob, dict) and "q" not in prob and {"a", "op", "b"} <= prob.keys():
            text = f"{prob['a']} {prob['op']} {prob['b']} ="  # typed hosted form (WeekDoc)
        else:
            text = prob.get("q", "") if isinstance(prob, dict) else str(prob)
        items.append(
            f'<div class="fx-drill-item">'
            f'<span class="fx-drill-num">{i}.</span>'
            f'<span class="fx-drill-q">{_h(text)}</span>'
            f'<span class="{slot_cls}"></span>'
            f"</div>"
        )

    return (
        f'<div class="fx-drill">{head_html}'
        f'<div class="fx-drill-grid" style="grid-template-columns:repeat({columns},1fr);">'
        f'{"".join(items)}</div></div>'
    )


def _render_fraction_strips(data: dict, primary: str, light: str) -> str:
    """
    Fraction strip kit.  Equal division is done by ``flex: 1 1 0`` so the
    browser splits the strip exactly — no arithmetic, no rounding drift.
    """
    strips = data.get("strips", [])
    width_in = float(data.get("width_in", 6.0))
    height_in = float(data.get("height_in", 0.44))
    show_labels = data.get("show_labels", True)

    def asks(strip: dict) -> bool:
        """A strip that asks the child to name its shaded part: a shaded strip that isn't a
        cut-out piece (fill_all). The ``answer`` field never changes what prints."""
        return bool(strip.get("shade") and not strip.get("fill_all"))

    if any(asks(st) for st in strips):
        # Leave room on the line for the write-in blank; every strip keeps the same length so
        # the pieces still compare.
        width_in = min(width_in, 5.8)

    rows = []
    for strip in strips:
        denom = int(strip.get("denominator", 1))
        label = strip.get("label", "")
        shade = set(strip.get("shade", []))
        color = strip.get("color", "")
        piece_label = strip.get("piece_label")
        if piece_label is None:
            # A strip that asks for its fraction prints no piece labels: "1/3 1/3 1/3" over a
            # shaded strip leaves the child only counting.
            piece_label = f"1/{denom}" if show_labels and denom <= 8 and not asks(strip) else ""

        cells = []
        for idx in range(denom):
            bg = ""
            if idx in shade and color:
                bg = f"background:{color};"
            elif color and strip.get("fill_all"):
                bg = f"background:{color};"
            cells.append(f'<span style="{bg}">{_h(piece_label)}</span>')

        label_html = f'<div class="fx-strip-label">{_h(label)}</div>' if label else ""
        blank = '<span class="fx-strip-blank"></span>' if asks(strip) else ""
        rows.append(
            f'<div class="fx-strip-row">{label_html}'
            f'<div class="fx-strip" style="width:{width_in}in;height:{height_in}in;">'
            f'{"".join(cells)}</div>{blank}</div>'
        )
    return f'<div class="fx-strips">{"".join(rows)}</div>'


def _render_fraction_circles(data: dict, primary: str, light: str) -> str:
    """Circles divided into equal wedges via conic-gradient (360/n degree stops)."""
    circles = data.get("circles", [])
    size_in = float(data.get("size_in", 1.5))

    cells = []
    for circ in circles:
        parts = max(1, int(circ.get("parts", 1)))
        caption = circ.get("caption", "")
        shaded = int(circ.get("shaded", 0))
        shade_color = circ.get("shade_color", "#dbeafe")

        wedge = 360.0 / parts
        spokes = f"repeating-conic-gradient(#111 0 0.7deg, transparent 0.7deg {wedge:g}deg)"
        if shaded > 0:
            stop = wedge * shaded
            fill = f"conic-gradient({shade_color} 0 {stop:g}deg, #fff {stop:g}deg 360deg)"
        else:
            fill = "conic-gradient(#fff 0 360deg)"

        cap = f'<div class="fx-caption">{_h(caption)}</div>' if caption else ""
        cells.append(
            f'<div class="fx-circle-cell">'
            f'<div class="fx-circle" style="width:{size_in}in;height:{size_in}in;'
            f'background:{spokes},{fill};"></div>{cap}</div>'
        )
    return f'<div class="fx-circles">{"".join(cells)}</div>'


def _render_fraction_area(data: dict, primary: str, light: str) -> str:
    """
    Area/region models — a square partitioned by CSS grid.

    ``cols``/``rows`` give an equal partition.  ``cols_spec``/``rows_spec`` take a
    list of relative weights instead (e.g. ``[3, 1, 1, 1]``) to produce a shape cut
    into the right *number* of parts that are deliberately **not** equal — the
    distractors needed to test whether a student is checking for equal parts rather
    than just counting pieces.

    ``write_in`` prints a short blank by the caption of each shaded grid, for a page that asks
    the child to write its fraction (the packet sets it from the page's instructions).
    """
    grids = data.get("grids", [])
    size_in = float(data.get("size_in", 1.9))

    cells = []
    for grid in grids:
        cols_spec = grid.get("cols_spec")
        rows_spec = grid.get("rows_spec")
        cols = max(1, int(grid.get("cols", 2)))
        rows = max(1, int(grid.get("rows", 2)))

        if cols_spec:
            col_css = " ".join(f"{float(w):g}fr" for w in cols_spec)
            cols = len(cols_spec)
        else:
            col_css = f"repeat({cols},1fr)"
        if rows_spec:
            row_css = " ".join(f"{float(w):g}fr" for w in rows_spec)
            rows = len(rows_spec)
        else:
            row_css = f"repeat({rows},1fr)"

        shaded = set(grid.get("shaded", []))
        color = grid.get("shade_color", "#dbeafe")
        caption = grid.get("caption", "")

        squares = "".join(
            f'<div style="background:{color};"></div>' if i in shaded else "<div></div>"
            for i in range(cols * rows)
        )
        cap = f'<div class="fx-caption">{_h(caption)}</div>' if caption else ""
        if data.get("write_in") and shaded and "__" not in str(caption):
            cap = (
                '<div class="fx-caption" style="display:flex;align-items:flex-end;gap:6px;">'
                f'<span>{_h(caption)}</span> <span class="fx-area-blank" style="width:0.8in;'
                'height:0.32in;border-bottom:1.5px solid #111;"></span></div>'
            )
        cells.append(
            f"<div>"
            f'<div class="fx-area" style="width:{size_in}in;height:{size_in}in;'
            f"grid-template-columns:{col_css};"
            f'grid-template-rows:{row_css};">{squares}</div>{cap}</div>'
        )
    return f'<div class="fx-areas">{"".join(cells)}</div>'


def _render_fraction_number_line(data: dict, primary: str, light: str) -> str:
    """0-to-1 number lines partitioned into equal fractional steps."""
    lines = data.get("lines", [])
    width_in = float(data.get("width_in", 6.0))

    out = []
    for line in lines:
        denom = max(1, int(line.get("denominator", 2)))
        prompt = line.get("prompt", "")
        show_labels = line.get("show_labels", True)
        end_label = line.get("end_label", "1")
        start_label = line.get("start_label", "0")

        ticks = []
        for i in range(denom):
            lab = ""
            if show_labels:
                text = start_label if i == 0 else f"{i}/{denom}"
                lab = f'<div class="fx-nl-lab">{_h(text)}</div>'
            end = ""
            if i == denom - 1 and show_labels:
                end = f'<div class="fx-nl-lab end">{_h(end_label)}</div>'
            ticks.append(f'<div class="fx-nl-tick">{lab}{end}</div>')

        prompt_html = f'<div class="fx-nl-prompt">{_h(prompt)}</div>' if prompt else ""
        out.append(
            f'<div class="fx-nl-wrap">{prompt_html}'
            f'<div class="fx-nl" style="width:{width_in}in;">{"".join(ticks)}</div></div>'
        )
    return "".join(out)


def _render_heart_bar(data: dict, primary: str, light: str) -> str:
    """Themed half-unit bar: N hearts, each split in two."""
    hearts = int(data.get("hearts", 5))
    filled = int(data.get("filled_halves", 0))
    width_in = float(data.get("width_in", 5.0))
    height_in = float(data.get("height_in", 0.4))
    caption = data.get("caption", "")

    cells = []
    for i in range(hearts):
        left = "on" if filled >= i * 2 + 1 else ""
        right = "on" if filled >= i * 2 + 2 else ""
        cells.append(
            f'<div class="fx-heart" style="height:{height_in}in;">'
            f'<span class="{left}"></span><span class="{right}"></span></div>'
        )
    cap = f'<div class="fx-caption">{_h(caption)}</div>' if caption else ""
    return f'<div class="fx-hearts" style="width:{width_in}in;">{"".join(cells)}</div>{cap}'


def _render_color_key(data: dict, primary: str, light: str) -> str:
    """Colour-by-fraction key: swatch + fraction + colour name."""
    entries = data.get("entries", [])
    rows = []
    for entry in entries:
        frac = entry.get("fraction", "")
        name = entry.get("color_name", "")
        hexv = entry.get("hex", "#ffffff")
        rows.append(
            f'<div><span class="fx-sw" style="background:{hexv};"></span>'
            f"<b>{_h(frac)}</b> &rarr; {_h(name)}</div>"
        )
    return f'<div class="fx-key">{"".join(rows)}</div>'


def _render_color_task(data: dict, primary: str, light: str) -> str:
    """A figure plus its colour key, side by side."""
    figure = data.get("figure", {})
    fig_html = _render_block(figure.get("kind", ""), figure.get("data", {}), primary, light)
    key_html = _render_color_key({"entries": data.get("entries", [])}, primary, light)
    return f'<div class="fx-row">{fig_html}{key_html}</div>'


def _render_calibration_ruler(data: dict, primary: str, light: str) -> str:
    """Printed ruler for verifying the page printed at 100% scale."""
    inches = int(data.get("inches", 6))
    note = data.get(
        "note",
        "Check this against a real ruler. If it is not exactly "
        f"{inches} inches long, reprint at 100% (Actual Size) with "
        '"Fit to page" turned OFF — otherwise the pieces will not match.',
    )
    ticks = "".join(f"<div>{i}</div>" for i in range(1, inches + 1))
    return (
        f'<div class="fx-ruler" style="width:{inches}in;">{ticks}</div>'
        f'<div class="fx-note">{_h(note)}</div>'
    )


def _render_compare_pairs(data: dict, primary: str, light: str) -> str:
    """
    Grid of ``left [ ] right`` comparison prompts.

    Written as a real grid rather than a run-on text line so the pairs stay
    visually separate — a string like "3/8 ___ 5/8   2/6 ___ 5/6" collapses its
    whitespace in HTML and reads as one continuous blob.
    """
    pairs = data.get("pairs", [])
    columns = int(data.get("columns", 3))
    items = []
    for pair in pairs:
        left = pair.get("left", "") if isinstance(pair, dict) else str(pair)
        right = pair.get("right", "") if isinstance(pair, dict) else ""
        items.append(
            f'<div class="fx-cmp">'
            f'<span class="fx-cmp-side">{_h(left)}</span>'
            f'<span class="fx-cmp-box"></span>'
            f'<span class="fx-cmp-side">{_h(right)}</span>'
            f"</div>"
        )
    return (
        f'<div class="fx-cmp-grid" style="grid-template-columns:repeat({columns},1fr);">'
        f'{"".join(items)}</div>'
    )


def _render_rich_text(data: dict, primary: str, light: str) -> str:
    """
    Headed prose sections with optional bullets and key/value rows — the
    workhorse block for teacher guides and answer keys.
    """
    sections = data.get("sections", [])
    out = []
    for sec in sections:
        heading = sec.get("heading", "")
        text = sec.get("text", "")
        bullets = sec.get("bullets", [])
        rows = sec.get("rows", [])

        head_html = ""
        if heading:
            head_html = (
                f'<div class="fx-rt-head" style="color:{primary};'
                f'border-color:{primary};">{_h(heading)}</div>'
            )

        body = _paragraphs(text)
        if bullets:
            items = "".join(f"<li>{_h(b)}</li>" for b in bullets)
            body += f"<ul>{items}</ul>"
        if rows:
            trs = "".join(
                f"<tr><th>{_h(r.get('k', ''))}</th><td>{_h(r.get('v', ''))}</td></tr>" for r in rows
            )
            body += f'<table class="fx-rt-table">{trs}</table>'

        out.append(f'<div class="fx-rt">{head_html}{body}</div>')
    return "".join(out)


def _render_cut_cards(data: dict, primary: str, light: str) -> str:
    """Grid of cut-apart cards (number-line pegs, fraction cards)."""
    cards = data.get("cards", [])
    cols = int(data.get("columns", 6))
    tiles = "".join(f'<div class="fx-card">{_h(c)}</div>' for c in cards)
    return (
        f'<div class="fx-cards" style="grid-template-columns:repeat({cols},1fr);">' f"{tiles}</div>"
    )


# ── Parent Prep Sheet (prepCheckList) ──────────────────────────────────────

_PREP_CSS = """\
<style>
  .pc-intro { font-size: 10.5pt; margin: 4px 0 10px; color: #333; }
  .pc-card { border: 1.5px solid; border-radius: 6px; padding: 7px 11px; margin: 0 0 9px; page-break-inside: avoid; break-inside: avoid; }
  .pc-top { font-size: 10pt; font-weight: bold; margin-bottom: 3px; }
  .pc-prompt { font-size: 11pt; margin-bottom: 3px; }
  .pc-good { font-size: 10pt; color: #333; margin-bottom: 5px; }
  .pc-good b { font-weight: bold; }
  .pc-ticks { display: flex; gap: 22px; font-size: 10.5pt; }
  .pc-box { display: inline-block; width: 13px; height: 13px; border: 1.5px solid #333; margin-right: 6px; vertical-align: -2px; }
</style>"""
# Only printed with a gather list, so prep sheets without one stay byte-for-byte the same.
_GATHER_CSS = """\
<style>
  .pc-gather { margin: 4px 0 14px; page-break-inside: avoid; break-inside: avoid; }
  .pc-gather-h { font-size: 12pt; font-weight: bold; margin-bottom: 4px; }
  .pc-gather-item { font-size: 10.5pt; margin-bottom: 3px; }
  .pc-gather-days { color: #555; }
</style>"""

PREP_RESULT_LABELS = ("Got it", "Shaky", "Missed")


def _render_prep_check_list(data: dict, primary: str, light: str) -> str:
    """
    Parent Prep Sheet: one card per check with the day, what to ask or do, what a good
    answer sounds like, and Got it / Shaky / Missed tick boxes the parent fills in.

    ``checks`` items: ``{day, prompt, pass_criteria}`` (extra keys such as ``id``, ``kind`` or
    ``standard_id`` are ignored here; they matter for stored results, not for paper).

    ``gather`` (optional) items: ``{item, days}``, where ``days`` says when it is needed
    ("Monday, Wednesday" or "all week"). They print first, as a tick list headed
    "Gather before Monday".
    """
    title = data.get("title", "Parent Prep Sheet")
    intro = data.get("instructions", "")
    checks = data.get("checks", []) or []
    gather = data.get("gather", []) or []

    cards = []
    for check in checks:
        day_primary, _ = get_day_palette(str(check.get("day", "")))
        ticks = "".join(
            f'<span><span class="pc-box"></span>{_h(label)}</span>' for label in PREP_RESULT_LABELS
        )
        cards.append(
            f'<div class="pc-card" style="border-color:{day_primary};">'
            f'<div class="pc-top" style="color:{day_primary};">'
            f'{_h(check.get("day", ""))}</div>'
            f'<div class="pc-prompt">{_h(check.get("prompt", ""))}</div>'
            f'<div class="pc-good"><b>A good answer sounds like:</b> '
            f'{_h(check.get("pass_criteria", ""))}</div>'
            f'<div class="pc-ticks">{ticks}</div>'
            f"</div>"
        )

    gather_html = ""
    if gather:
        items = "".join(
            f'<div class="pc-gather-item"><span class="pc-box"></span>{_h(g.get("item", ""))}'
            + (f' <span class="pc-gather-days">({_h(g["days"])})</span>' if g.get("days") else "")
            + "</div>"
            for g in gather
        )
        gather_html = (
            f'{_GATHER_CSS}<div class="pc-gather"><div class="pc-gather-h">Gather before Monday</div>'
            f"{items}</div>"
        )
    intro_html = f'<div class="pc-intro">{_h(intro)}</div>' if intro else ""
    return f"{_PREP_CSS}\n{_title_block(title, primary)}\n{gather_html}{intro_html}{''.join(cards)}"


def _hour_hand_position(art: dict) -> float:
    """Where a clock art's hour hand points, on a 0-12 scale.

    A whole ``hour`` is a time, so the hand moves on with the minutes (12:30 -> 12.5). A
    fractional ``hour`` is already a position. ``hour_hand`` overrides both, to draw it wrong.
    """
    if art.get("hour_hand") is not None:
        return float(art["hour_hand"])
    hour = float(art.get("hour", 12))
    return hour + int(art.get("minute", 0)) / 60 if hour.is_integer() else hour


def _svg_clock(hour: float, minute: int, missing: str | None, starter: bool = False) -> str:
    """Inline-SVG analog clock face (prints crisply, no image assets).

    *hour* is where the hour hand points (12.5 = halfway from 12 to 1); see _hour_hand_position.
    Numerals are drawn last so hands never cover them. Starter scaffolds
    push numerals inward so the 12-tick doesn't strike through "12".
    """
    r, cx, cy = 70, 80, 80
    num_inset = 32 if starter else 24
    parts = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="white" stroke="black" stroke-width="3"/>']
    for n in range(12):
        a = math.radians(n * 30)
        long = n % 3 == 0
        r1 = r - (12 if long else 6)
        x1, y1 = cx + r1 * math.sin(a), cy - r1 * math.cos(a)
        x2, y2 = cx + r * math.sin(a), cy - r * math.cos(a)
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="black" stroke-width="{3 if long else 1}"/>'
        )

    def hand(angle_deg: float, length: float, w: int) -> None:
        a = math.radians(angle_deg)
        parts.append(
            f'<line x1="{cx}" y1="{cy}" x2="{cx + length * math.sin(a):.1f}" '
            f'y2="{cy - length * math.cos(a):.1f}" stroke="black" stroke-width="{w}" '
            f'stroke-linecap="round"/>'
        )

    if missing not in ("minute", "both"):
        hand((minute % 60) / 60 * 360, r - 18, 4)
    if missing not in ("hour", "both"):
        hand((hour % 12) / 12 * 360, r - 38, 7)
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="4" fill="black"/>')
    for label, n in (("12", 0), ("3", 3), ("6", 6), ("9", 9)):
        a = math.radians(n * 30)
        tx, ty = cx + (r - num_inset) * math.sin(a), cy - (r - num_inset) * math.cos(a)
        hw = 11 if len(label) == 2 else 8
        parts.append(
            f'<rect x="{tx - hw:.1f}" y="{ty - 8:.1f}" width="{hw * 2}" '
            f'height="18" fill="white"/>'
        )
        parts.append(
            f'<text x="{tx:.1f}" y="{ty + 5:.1f}" text-anchor="middle" '
            f'font-size="13" font-family="Arial">{label}</text>'
        )
    return f'<svg width="160" height="160" viewBox="0 0 160 160">{"".join(parts)}</svg>'


def _svg_dots(rows: int, cols: int) -> str:
    """Inline-SVG filled-circle array grid."""
    gap, rad = 26, 8
    w, h = cols * gap, rows * gap
    parts = []
    for rr in range(rows):
        for cc in range(cols):
            parts.append(
                f'<circle cx="{cc * gap + rad + 2}" cy="{rr * gap + rad + 2}" '
                f'r="{rad}" fill="black"/>'
            )
    return (
        f'<svg width="{w + 4}" height="{h + 4}" viewBox="0 0 {w + 4} {h + 4}">'
        f'{"".join(parts)}</svg>'
    )


def _tf_is_color(fill: str) -> bool:
    """True when *fill* is a CSS color (name or hex), not an emoji glyph."""
    fill = (fill or "black").strip()
    return fill.startswith("#") or fill.isalpha()


def _svg_ten_frame(filled: int, fill: str = "black") -> str:
    """Inline-SVG 5x2 ten-frame; first *filled* cells (row-major) are filled.

    A counter tally prints under the frame so the pair reads at a glance.
    *fill* is a CSS color (colored dot) or an emoji character (glyph in
    each filled cell).
    """
    cell, rad = 26, 8
    w, h = 5 * cell, 2 * cell
    label_h = 18
    parts = [
        f'<rect x="1.5" y="1.5" width="{w - 3}" height="{h - 3}" rx="6" '
        f'fill="white" stroke="black" stroke-width="3"/>'
    ]
    for i in range(1, 5):
        parts.append(
            f'<line x1="{i * cell}" y1="1.5" x2="{i * cell}" y2="{h - 1.5}" '
            f'stroke="black" stroke-width="1"/>'
        )
    parts.append(
        f'<line x1="1.5" y1="{cell}" x2="{w - 1.5}" y2="{cell}" '
        f'stroke="black" stroke-width="1"/>'
    )
    for rr in range(2):
        for cc in range(5):
            idx = rr * 5 + cc
            cx, cy = cc * cell + cell // 2, rr * cell + cell // 2
            if idx < filled:
                if _tf_is_color(fill):
                    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{rad}" fill="{_h(fill)}"/>')
                else:
                    parts.append(
                        f'<text x="{cx}" y="{cy}" text-anchor="middle" '
                        f'dominant-baseline="central" font-size="15">{_h(fill)}</text>'
                    )
            else:
                parts.append(
                    f'<circle cx="{cx}" cy="{cy}" r="{rad}" fill="white" '
                    f'stroke="#aaa" stroke-width="1"/>'
                )
    parts.append(
        f'<text x="{w // 2}" y="{h + 13}" text-anchor="middle" font-size="12" '
        f'font-family="Arial" font-weight="bold">{filled}</text>'
    )
    return (
        f'<svg width="{w}" height="{h + label_h}" viewBox="0 0 {w} {h + label_h}">'
        f'{"".join(parts)}</svg>'
    )


def _svg_reading_clock(hour: int, minute: int) -> str:
    """A clock face to tell the time from: all twelve numbers and a tick for every minute."""

    def at(angle_deg: float, radius: float) -> tuple[float, float]:
        a = math.radians(angle_deg)
        return 100 + radius * math.sin(a), 100 - radius * math.cos(a)

    parts = ['<circle cx="100" cy="100" r="94" fill="white" stroke="black" stroke-width="3"/>']
    for n in range(60):
        five = n % 5 == 0
        (x1, y1), (x2, y2) = at(n * 6, 84 if five else 88), at(n * 6, 94)
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="black" stroke-width="{2.5 if five else 1}"/>'
        )
    for n in range(1, 13):
        x, y = at(n * 30, 71)
        parts.append(
            f'<text x="{x:.1f}" y="{y + 6:.1f}" text-anchor="middle" font-size="17" '
            f'font-weight="bold">{n}</text>'
        )
    # The hour hand moves on between numbers as the minutes pass.
    for name, angle, length, width in (
        ("hour", 30 * (hour % 12) + 0.5 * minute, 36, 8),
        ("minute", 6 * minute, 60, 3.5),  # stops short of the numbers
    ):
        x, y = at(angle, length)
        parts.append(
            f'<line class="rc-{name}" x1="100" y1="100" x2="{x:.1f}" y2="{y:.1f}" '
            f'stroke="black" stroke-width="{width}" stroke-linecap="round"/>'
        )
    parts.append('<circle cx="100" cy="100" r="6" fill="black"/>')
    return f'<svg class="rc-face" viewBox="0 0 200 200">{"".join(parts)}</svg>'


def _render_read_clock(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "What Time Is It?")
    clocks = data.get("clocks", [])
    instructions = _h(
        data.get("instructions", "Look at each clock. Write the time on the line below it.")
    )
    items = "".join(
        f'<div class="rc-item"><div class="rc-num">{idx}.</div>'
        f'{_svg_reading_clock(int(c["hour"]), int(c["minute"]))}'
        '<div class="rc-answer"><span></span>:<span></span></div></div>'
        for idx, c in enumerate(clocks, start=1)
    )
    columns = 2 if len(clocks) <= 4 else 3
    return f"""
{_sheet_head(data, title, primary, instructions)}
<div class="rc-grid" style="grid-template-columns:repeat({columns},1fr);">{items}</div>
"""


def _render_ten_frame(data: dict, primary: str, light: str) -> str:
    mode = data.get("mode")
    problems = data.get("problems", [])

    def makes_ten(prob: dict) -> bool:
        """Only a sum past ten has a make-ten step (8 + 5 = 8 + 2 + 3). A week stored before
        ``mode`` existed gets the step only on such sums."""
        if mode == "add":
            return False
        return int(prob.get("addend_a", 0)) + int(prob.get("addend_b", 0)) > 10

    any_ten = any(makes_ten(p) for p in problems)
    title = data.get("title", "Make Ten!" if any_ten else "Add with Ten Frames")
    show_answers = data.get("show_answers", False)
    equation_lines = int(data.get("equation_lines", 2))

    cards_html = ""
    for idx, prob in enumerate(problems, start=1):
        a = int(prob.get("addend_a", 0))
        b = int(prob.get("addend_b", 0))
        total = a + b
        head = f"{a} + {b} = {total}" if show_answers else f"{a} + {b} = ______"
        label = prob.get("label", "")
        label_html = f'<div class="tf-label">{_h(label)}</div>' if label else ""
        frames = (
            '<div class="tf-frames">'
            + _svg_ten_frame(a, prob.get("fill_a", "black"))
            + _svg_ten_frame(b, prob.get("fill_b", "black"))
            + "</div>"
        )
        if not makes_ten(prob):
            proof = ""  # nothing to make ten from: the sum is the whole task
        elif show_answers:
            # Single source of truth: the model's make-ten proof logic.
            prob_model = TenFrameProblem.from_mapping(prob)
            key_lines = "".join(
                f'<div class="tf-key">{_h(eq)}</div>' for eq in prob_model.proof_equations()
            )
            proof = f'<div class="tf-proof-label">Make ten:</div>{key_lines}'
        else:
            proof = '<div class="tf-proof-label">Make ten:</div>' + _answer_lines(equation_lines)
        cards_html += (
            f'<div class="tf-card" style="border-color:{primary};">'
            f'<div class="tf-prompt">{idx}. {_h(head)}</div>'
            f"{label_html}{frames}{proof}</div>"
        )

    instructions = _h(
        data.get(
            "instructions",
            (
                (
                    "Move counters to fill the first ten-frame to ten. "
                    "Write the make-ten proof on the lines."
                )
                if any_ten
                else "Count the counters in both frames. Write how many in all."
            ),
        )
    )

    return f"""
{_sheet_head(data, title, primary, instructions)}
{cards_html}
"""


def _svg_partitions(
    parts: int,
    broken: int | None = None,
    shaded=None,
    starter: bool = False,
    blank: bool = False,
) -> str:
    """Inline-SVG circle partitioned into wedges (fraction picture).

    broken: index of one mis-sized (unequal) wedge — the bug to circle.
    shaded: wedge index (or list) filled as the "shaded fraction".
    starter: draw the CORRECT equal partition shape for tracing over
    (paired with .ea-starter's 0.5 opacity).
    blank: draw a bare circle outline only — the student partitions it.
    """
    r, cx, cy = 70, 80, 80
    if blank:
        return (
            f'<svg width="160" height="160" viewBox="0 0 160 160">'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="white" '
            f'stroke="black" stroke-width="3"/></svg>'
        )
    stroke = "#8a8a8a" if starter else "black"
    step = 360.0 / parts
    edges = [i * step for i in range(parts + 1)]
    if not starter and broken is not None and 0 <= broken < parts:
        d = step * 0.38
        edges[broken] -= d
        edges[broken + 1] += d
    shade = (
        []
        if starter
        else (
            [int(s) for s in shaded]
            if isinstance(shaded, (list, tuple))
            else ([int(shaded)] if shaded is not None else [])
        )
    )
    out = []
    for i in shade:
        if not 0 <= i < parts:
            continue
        a1, a2 = math.radians(edges[i]), math.radians(edges[i + 1])
        x1, y1 = cx + r * math.sin(a1), cy - r * math.cos(a1)
        x2, y2 = cx + r * math.sin(a2), cy - r * math.cos(a2)
        large = 1 if (edges[i + 1] - edges[i]) > 180 else 0
        out.append(
            f'<path d="M {cx} {cy} L {x1:.1f} {y1:.1f} '
            f'A {r} {r} 0 {large} 1 {x2:.1f} {y2:.1f} Z" '
            f'fill="#b9b9b9" stroke="none"/>'
        )
    for a in edges[:parts]:
        aa = math.radians(a)
        out.append(
            f'<line x1="{cx}" y1="{cy}" x2="{cx + r * math.sin(aa):.1f}" '
            f'y2="{cy - r * math.cos(aa):.1f}" stroke="{stroke}" stroke-width="2"/>'
        )
    out.append(
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{stroke}" ' f'stroke-width="3"/>'
    )
    return f'<svg width="160" height="160" viewBox="0 0 160 160">{"".join(out)}</svg>'


def _html_decimal_stack(scaffold: dict, filled: bool) -> str:
    """Guided rewrite grid: decimal-aligned digit slots with helper zeroes.

    Decimal points are pre-printed in their own column; short terms carry
    faint dotted helper zeroes to trace. In key mode (*filled*) the answer
    row carries its digits.
    """
    grid = decimal_stack_rows(scaffold, filled=filled)

    def _cell(char: str, kind: str) -> str:
        if kind == "spacer":
            return "<td></td>"
        if kind == "point":
            return '<td class="ea-dec-point">.</td>'
        if kind == "pad":
            return '<td class="ea-dec-pad">0</td>'
        if kind == "write":
            return '<td class="ea-dec-write"></td>'
        return f'<td class="ea-dec-given">{_h(char)}</td>'

    def _row(cells: list, plus: bool = False) -> str:
        tds = "".join(_cell(ch, kind) for ch, kind in cells)
        prefix = '<td class="ea-dec-plus">+</td>' if plus else "<td></td>"
        return f"<tr>{prefix}{tds}</tr>"

    ncols = len(grid["terms"][0]) + 1 if grid["terms"] else 1
    terms = "".join(
        _row(cells, plus=(i == len(grid["terms"]) - 1)) for i, cells in enumerate(grid["terms"])
    )
    rule = f'<tr class="ea-dec-rule"><td colspan="{ncols}"></td></tr>'
    answer = _row(grid["answer"])
    caption = ""
    if grid["has_pads"] and not filled:
        caption = (
            '<div class="ea-dec-caption">Gray 0s are helpers — trace them. '
            "Decimal points stay in their column.</div>"
        )
    return (
        "<div>Fix (line up the decimals):</div>"
        f'<table class="ea-dec-grid">{terms}{rule}{answer}</table>'
        f"{caption}"
    )


def _render_error_audit(data: dict, primary: str, light: str) -> str:
    title = data.get("title", "Bug Hunt")
    theme = data.get("theme_label", "Bug Hunter")
    legend = data.get("legend", [])
    specimens = data.get("specimens", [])
    fix_mode = data.get("fix_mode", "rewrite")
    verify = data.get("verify", True)
    adversarial = data.get("adversarial", False)
    show_answers = data.get("show_answers", False)
    fix_lines = int(data.get("fix_lines", 2))
    columns = int(data.get("columns", 1))

    legend_label = "Choose a mistake to make:" if adversarial else "What went wrong?"

    def art_html(art: dict | None) -> str:
        if not art:
            return ""
        if art.get("kind") == "clock":
            return (
                '<div class="ea-art">'
                + _svg_clock(
                    _hour_hand_position(art),
                    int(art.get("minute", 0)),
                    art.get("missing"),
                )
                + "</div>"
            )
        if art.get("kind") == "dots":
            return (
                '<div class="ea-art">'
                + _svg_dots(int(art.get("rows", 2)), int(art.get("cols", 2)))
                + "</div>"
            )
        if art.get("kind") == "partitions":
            return (
                '<div class="ea-art">'
                + _svg_partitions(
                    int(art.get("parts", 2)),
                    art.get("broken"),
                    art.get("shaded"),
                )
                + "</div>"
            )
        return ""

    cards_html = ""
    for idx, spec in enumerate(specimens, start=1):
        prompt = _h(spec.get("prompt", ""))
        lines = "".join(f"<div>{_h(ln)}</div>" for ln in spec.get("lines", []))
        if show_answers:
            stage = ""
            if spec.get("bug_location"):
                stage += f"<div><b>Bug:</b> {_h(spec['bug_location'])}</div>"
            if spec.get("diagnosis"):
                stage += f"<div><b>Diagnosis:</b> {_h(spec['diagnosis'])}</div>"
            if spec.get("fix_text") and fix_mode == "rewrite":
                stage += f"<div><b>Fix:</b> {_h(spec['fix_text'])}</div>"
            if fix_mode == "redraw":
                art = spec.get("art") or {}
                if art.get("kind") == "partitions":
                    sart = spec.get("starter_art") or {}
                    parts = int(sart.get("parts", art.get("parts", 2)))
                    stage += (
                        '<div><b>Fixed shape:</b></div><div class="ea-art">'
                        + _svg_partitions(parts)
                        + "</div>"
                    )
        else:
            stage = '<div class="ea-check"><span class="ea-box"></span>I circled the mistake</div>'
            if legend:
                stage += f'<div class="ea-legend-label">{_h(legend_label)}</div>'
                for entry in legend:
                    stage += (
                        '<div class="ea-check ea-indent">'
                        f'<span class="ea-box"></span>{_h(entry)}</div>'
                    )
            if fix_mode == "rewrite":
                if spec.get("fix_scaffold"):
                    stage += _html_decimal_stack(spec["fix_scaffold"], filled=show_answers)
                else:
                    stage += "<div>Fix:</div>" + _answer_lines(fix_lines)
            elif fix_mode == "redraw":
                art = spec.get("art") or {}
                if spec.get("blank_fix_circle") and art.get("kind") == "partitions":
                    scaffold = '<div class="ea-art">' + _svg_partitions(2, blank=True) + "</div>"
                    stage += (
                        "<div>Redraw it fixed — draw the lines in the circle:</div>" f"{scaffold}"
                    )
                else:
                    scaffold = ""
                    if art.get("kind") == "clock":
                        scaffold = (
                            '<div class="ea-starter">'
                            + _svg_clock(12, 0, "both", starter=True)
                            + "</div>"
                        )
                    elif art.get("kind") == "partitions":
                        sart = spec.get("starter_art") or art
                        scaffold = (
                            '<div class="ea-starter">'
                            + _svg_partitions(int(sart.get("parts", 2)), starter=True)
                            + "</div>"
                        )
                    stage += f"<div>Redraw it fixed:</div>{scaffold}" + (
                        '<div class="ea-redrawbox"></div>'
                        if not scaffold
                        else '<div class="ea-redrawbox ea-with-starter"></div>'
                    )
            if verify:
                stage += (
                    '<div class="ea-check">' '<span class="ea-box"></span>I checked my fix</div>'
                )
        cards_html += (
            f'<div class="ea-card" style="border-color:{primary};">'
            f'<div class="ea-prompt">{idx}. {prompt}</div>'
            f"{art_html(spec.get('art'))}"
            f'<div class="ea-specimen">{lines}</div>'
            f"{stage}</div>"
        )

    instructions = _h(
        data.get(
            "instructions",
            "There is a mistake in each one. Circle it, say what went wrong, "
            "fix it, then check your fix.",
        )
    )

    if columns == 2:
        cards_html = f'<div class="ea-cards-2">{cards_html}</div>'

    return f"""
{_sheet_head(data, title, primary, instructions)}
<div class="ea-badge" style="border-color:{primary};color:{primary};">{_h(theme)}</div>
{cards_html}
"""


_VENN_CSS = """\
<style>
  .venn-diagram { text-align: center; margin: 6px 0; }
  .venn-svg { display: block; width: 100%%; max-width: 640px; margin: 0 auto; }
  .venn-wordbank { border: 1.5px dashed #aaa; border-radius: 4px; padding: 7px 9px; margin-top: 10px; }
  .venn-wordbank-title { font-size: 9pt; font-style: italic; margin-bottom: 5px; }
  .venn-chip { display: inline-block; border: 1px solid #555; border-radius: 3px; padding: 2px 8px; margin: 2px; font-size: 9.5pt; background: white; }
  .venn-circle-label { font-size: 11pt; font-weight: bold; fill: #222; }
  .venn-lens-label { font-size: 9pt; font-weight: bold; fill: #555; }
  .venn-item { font-size: 9pt; fill: #333; }
</style>"""

_NL_CSS = """\
<style>
  .nl-tasks { display: flex; flex-direction: column; gap: 18px; }
  .nl-task { }
  .nl-prompt { font-size: 10pt; margin-bottom: 4px; }
  .nl-svg { display: block; width: 100%; max-width: 780px; margin: 0 auto; }
  .nl-axis { stroke: #111; stroke-width: 2.5; }
  .nl-tick { stroke: #666; stroke-width: 1.5; }
  .nl-label { font-size: 10pt; fill: #222; text-anchor: middle; }
  .nl-blank { fill: white; stroke: #777; stroke-width: 1.5; }
  .nl-mark { }
  .nl-jump { fill: none; stroke-width: 2.2; }
  .nl-jump-label { font-size: 10pt; font-weight: bold; fill: #222; text-anchor: middle; }
</style>"""

_SM_CSS = """\
<style>
  .sm-story-title { display: flex; align-items: flex-end; gap: 6px; margin: 4px 0 12px; font-size: 12pt; }
  .sm-story-title-line { flex: 1; border-bottom: 2px solid #444; height: 1.15em; }
  .sm-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .sm-box { border: 2px solid #646464; border-radius: 4px; overflow: hidden; page-break-inside: avoid; break-inside: avoid; }
  .sm-box-label { font-weight: bold; font-size: 12pt; text-align: center; padding: 4px 8px; border-bottom: 2px solid #646464; }
  .sm-box-body { padding: 6px 10px 10px; }
  .sm-prompt { font-style: italic; font-size: 9.5pt; color: #505050; margin-bottom: 6px; }
  .sm-line { border-bottom: 1px solid #b4b4b4; height: 24px; }
  .sm-answer { color: #1d4ed8; font-size: 10.5pt; white-space: pre-wrap; padding: 2px 0 8px; }
</style>"""

_SEQ_CSS = """\
<style>
  .seq-activity { font-size: 13pt; font-weight: bold; color: #1e3a8a; margin: 8px 0 4px; }
  .seq-scissors { font-size: 9pt; font-style: italic; color: #a0a0a0; margin-bottom: 10px; }
  .seq-cards { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .seq-card { display: flex; align-items: center; gap: 10px; padding: 12px; background: #fcfcfc; border: 2px dashed #646464; border-radius: 4px; min-height: 0.9in; page-break-inside: avoid; break-inside: avoid; }
  .seq-num { flex: 0 0 auto; width: 34px; height: 34px; border: 2px solid #3c3c3c; border-radius: 3px; display: flex; align-items: center; justify-content: center; font-size: 13pt; font-weight: bold; }
  .seq-num-answer { color: #c81e1e; }
  .seq-image { flex: 0 0 auto; width: 0.7in; height: 0.7in; object-fit: contain; }
  .seq-picture { flex: 0 0 auto; }
  .seq-text { font-size: 12pt; font-weight: bold; line-height: 1.35; }
  @media print { .seq-card { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }
</style>"""

_LD_CSS = """\
<style>
  .ld-diagram { position: relative; border: 2px solid #555; border-radius: 6px; min-height: 2.5in; margin: 8px 0 12px; overflow: hidden; }
  .ld-diagram img { width: 100%; display: block; }
  .ld-diagram-placeholder { color: #aaa; font-size: 16pt; text-align: center; padding: 1.2in 0; }
  .ld-callout { position: absolute; width: 24px; height: 24px; border-radius: 50%; background: white; border: 2px solid #222; color: #222; display: flex; align-items: center; justify-content: center; font-size: 10pt; font-weight: bold; transform: translate(-50%, -50%); }
  .ld-word-bank { border-radius: 4px; padding: 7px 9px; margin: 8px 0; }
  .ld-word-bank-title { font-size: 9pt; font-weight: bold; margin-bottom: 5px; }
  .ld-word-bank-tiles { display: flex; flex-wrap: wrap; gap: 5px; }
  .ld-word-tile { border: 1.5px solid; border-radius: 3px; padding: 2px 8px; font-size: 9.5pt; background: white; white-space: nowrap; }
  .ld-word-tile-hint { font-size: 8pt; color: #888; margin-left: 4px; }
  .ld-labels { margin-top: 10px; }
  .ld-label-slot { display: flex; align-items: center; gap: 6px; margin-bottom: 5px; font-size: 10.5pt; }
  .ld-label-number { font-weight: bold; flex: 0 0 18px; text-align: right; }
  .ld-label-blank { flex: 1 0 1.4in; min-width: 1.4in; border-bottom: 1.5px solid #777; height: 22px; }
  .ld-label-answer { color: #c81e1e; font-weight: bold; }
  .ld-diagram.ld-draw { min-height: 4in; }
  .ld-draw-how { font-size: 10.5pt; margin: 0 0 4px; }
  .ld-label-clue { flex: 0 1 auto; color: #555; font-size: 10pt; }
</style>"""

# Constants
_TRACE_OPACITIES = (1.0, 0.65, 0.40, 0.20)
_PC_PLACEHOLDER_PALETTE = ["#e6194b", "#3cb44b", "#ffe119", "#4363d8", "#f58231", "#911eb4"]
_PC_LEGEND_MAX = 6


def _escape_attr(text: object) -> str:
    """Escape for use inside an SVG attribute (quotes included)."""
    return _html.escape(str(text), quote=True)


def _svg_venn(
    left_label: str,
    right_label: str,
    both_label: str,
    left_items: list[str],
    right_items: list[str],
    both_items: list[str],
    primary: str,
) -> str:
    """Render the two overlapping circles as inline SVG.

    Layout: viewBox 700x430. Circles r=150 with centers (250, 230) and
    (450, 230) so the overlap is centred on x=350. Circle labels sit above
    the rims; item texts are stacked vertically inside each region, offset
    so the three columns never collide.
    """
    r = 150
    cy = 240
    left_cx, right_cx = 250, 450
    center_x = (left_cx + right_cx) // 2  # 350, centre of overlap

    line_h = 22

    # Region label anchors: above each circle rim, overlap label at top of lens
    label_y = cy - r - 12

    # Item columns: left-only region ~x=165, overlap ~x=350, right-only ~x=535
    def item_texts(items: list[str], x: int, y_start: int) -> str:
        parts = []
        y = y_start
        for it in items:
            parts.append(
                f'<text class="venn-item" x="{x}" y="{y}" ' f'text-anchor="middle">{_h(it)}</text>'
            )
            y += line_h
        return "".join(parts)

    left_txt = item_texts(left_items, left_cx - 85, cy - 20)
    both_txt = item_texts(both_items, center_x, cy - 20)
    right_txt = item_texts(right_items, right_cx + 85, cy - 20)

    both_label_txt = (
        f'<text class="venn-lens-label" x="{center_x}" y="{label_y + 26}" '
        f'text-anchor="middle">{_h(both_label)}</text>'
        if both_label
        else ""
    )

    return (
        '<svg class="venn-svg" viewBox="0 0 700 430" '
        'xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="{_escape_attr(f"Venn diagram: {left_label} / {right_label}")}">'
        # left circle (translucent primary fill)
        f'<circle class="venn-circle venn-circle-left" cx="{left_cx}" cy="{cy}" '
        f'r="{r}" fill="{primary}" fill-opacity="0.25" stroke="{primary}" '
        'stroke-width="2.5"/>'
        # right circle
        f'<circle class="venn-circle venn-circle-right" cx="{right_cx}" cy="{cy}" '
        f'r="{r}" fill="{primary}" fill-opacity="0.25" stroke="{primary}" '
        'stroke-width="2.5"/>'
        # region labels
        f'<text class="venn-circle-label" x="{left_cx}" y="{label_y}" '
        f'text-anchor="middle">{_h(left_label)}</text>'
        f'<text class="venn-circle-label" x="{right_cx}" y="{label_y}" '
        f'text-anchor="middle">{_h(right_label)}</text>'
        f"{both_label_txt}"
        # pre-filled items
        f"{left_txt}{both_txt}{right_txt}"
        "</svg>"
    )


def _render_venn_diagram(data: dict, primary: str, light: str) -> str:
    """Render a vennDiagramWorksheet payload as an HTML fragment."""
    title = data.get("title", "Venn Diagram")
    instructions = data.get(
        "instructions",
        "Sort the words from the word bank into the correct section of " "the Venn diagram.",
    )
    left_label = data.get("left_label", "Left")
    right_label = data.get("right_label", "Right")
    both_label = data.get("both_label", "Both")
    left_items = list(data.get("left_items") or [])
    right_items = list(data.get("right_items") or [])
    both_items = list(data.get("both_items") or [])

    # Word bank: entries may be dicts with text/category, or plain strings.
    word_bank_raw = data.get("word_bank") or []
    texts: list[str] = []
    for entry in word_bank_raw:
        if isinstance(entry, dict):
            texts.append(str(entry.get("text", "")))
        elif hasattr(entry, "text"):
            texts.append(str(entry.text))
        else:
            texts.append(str(entry))
    bank_texts = [t for t in texts if t]

    # Shuffled display order (deterministic seed so print output is stable).
    display = list(bank_texts)
    random.Random(20261003).shuffle(display)

    diagram = _svg_venn(
        left_label,
        right_label,
        both_label,
        left_items,
        right_items,
        both_items,
        primary,
    )

    chips = "".join(f'<span class="venn-chip">{_h(t)}</span>' for t in display)
    wordbank = (
        f'<div class="venn-wordbank" style="border-color:{primary};">'
        f'<div class="venn-wordbank-title" style="color:{primary};">'
        "Word Bank</div>"
        f"{chips}</div>"
        if bank_texts
        else ""
    )

    return f"""\
{_sheet_head(data, title, primary, _h(instructions))}
{_VENN_CSS}
<div class="venn-diagram">{diagram}</div>
{wordbank}
"""


def _hw_image_html(item: dict) -> str:
    """Image sprite or a blank drawing placeholder."""
    path = item.get("image_path")
    if path:
        return f'<img class="hw-image" src="{_h(path)}" alt="{_h(item.get("text", ""))}">'
    return '<div class="hw-image-blank"></div>'


def _hw_cell(item: dict, primary: str) -> str:
    """One practice cell: picture, traceable word, ruled write lines."""
    sub = item.get("sub_label")
    sub_html = f'<div class="hw-sublabel">{_h(sub)}</div>' if sub else ""

    bottom_rail = False
    meta = item.get("metadata")
    if isinstance(meta, dict):
        bottom_rail = bool(meta.get("bottom_rail", False))
    write_cls = "hw-write hw-bottom-rail" if bottom_rail else "hw-write"

    return (
        f'<div class="hw-cell" style="border-color:{primary};">'
        f"{_hw_image_html(item)}"
        f'<div class="hw-trace">{_h(item.get("text", ""))}</div>'
        f'<div class="{write_cls}"></div>'
        f"{sub_html}"
        "</div>"
    )


def _render_handwriting(data: dict, primary: str, light: str) -> str:
    """Render a handwriting worksheet as an HTML fragment.

    Data keys (matching HandwritingWorksheet): title, instructions, items
    (list of {text, image_path, sub_label}), rows, cols, day_label.
    """
    title = data.get("title", "Handwriting Practice")
    instructions_text = data.get(
        "instructions", "Look at the picture and practice writing the word on the lines."
    )
    items = data.get("items", [])
    rows = int(data.get("rows", 4) or 4)
    cols = int(data.get("cols", 2) or 2)

    # Grid of practice cells, capped at rows*cols like the old image renderer.
    cells = "".join(_hw_cell(item, primary) for item in items[: rows * cols])
    grid_style = f"grid-template-columns:repeat({cols},1fr);"

    return f"""{_sheet_head(data, title, primary, _h(instructions_text))}
<div class="hw-grid" style="{grid_style}">
{cells}
</div>
"""


def _pc_placeholder_colors(grid_size: int) -> list[list[str]]:
    """Deterministic diagonal-rainbow pattern for a grid given no ``colors``."""
    n = max(1, int(grid_size))
    return [
        [_PC_PLACEHOLDER_PALETTE[(r + c) % len(_PC_PLACEHOLDER_PALETTE)] for c in range(n)]
        for r in range(n)
    ]


def _svg_pixel_grid(colors: list, grid_size: int, cell_px: int) -> str:
    """Inline-SVG pixel grid of bordered cells.

    *colors* is a 2D list (rows of columns) of fill colours.  Cells with no
    colour (None/[] *colors*, or a ragged matrix) stay white: the blank copy
    grid the student fills in.
    """
    n = max(1, int(grid_size))
    size = max(1, int(cell_px))
    w = n * size

    parts = []
    for r in range(n):
        for c in range(n):
            fill = colors[r][c] if colors and r < len(colors) and c < len(colors[r]) else None
            paint = f'fill="{_h(fill)}" stroke="#333"' if fill else 'fill="white" stroke="#777"'
            parts.append(
                f'<rect x="{c * size}" y="{r * size}" width="{size}" height="{size}" '
                f'{paint} stroke-width="0.5"/>'
            )
    return (
        f'<svg class="pc-grid" width="{w}" height="{w}" viewBox="0 0 {w} {w}" '
        f'shape-rendering="crispEdges">{"".join(parts)}</svg>'
    )


def _pc_cell_px(grid_size: int) -> int:
    """Cell side in px: target ~336px per grid so two fit side by side when printed."""
    n = max(1, int(grid_size))
    return max(6, min(18, 336 // n))


def _pc_legend(colors: list, primary: str, light: str) -> str:
    """Colour key showing the distinct colours used in the reference grid."""
    counts = Counter(cell for row in colors for cell in row if cell)
    if not counts:
        return ""
    swatches = "".join(
        f'<span class="pc-legend-item">'
        f'<span class="pc-swatch" style="background:{_h(color)};"></span>'
        f"Colour {i}</span>"
        for i, (color, _count) in enumerate(counts.most_common(_PC_LEGEND_MAX), start=1)
    )
    return (
        f'<div class="pc-legend">'
        f'<div class="pc-legend-title" style="color:{primary};">Colour Key — use these colours:</div>'
        f'<div class="pc-legend-row">{swatches}</div>'
        "</div>"
    )


def _render_pixel_copy(data: dict, primary: str, light: str) -> str:
    """Render a pixel copy worksheet as an HTML fragment.

    Two grids side by side: the coloured reference (left) and the blank copy
    grid (right), plus a colour legend below.  Data keys: title, instructions,
    colors (rows of hex strings), grid_size, day_label (injected by the dispatch
    wrapper).  Without ``colors`` the reference shows a placeholder pattern; an
    ``image_path`` is ignored (no image is read).
    """
    title = data.get("title", "Pixel Copy")
    instructions = _h(
        data.get(
            "instructions", "Look at the colors on the left. Copy them to the grid on the right!"
        )
    )
    grid_size = int(data.get("grid_size", 24) or 24)

    ref_colors = data.get("colors") or _pc_placeholder_colors(grid_size)
    cell_px = _pc_cell_px(grid_size)

    ref_svg = _svg_pixel_grid(ref_colors, grid_size, cell_px)
    blank_svg = _svg_pixel_grid([], grid_size, cell_px)

    grids = f"""
<div class="pc-grids">
  <div class="pc-grid-box">
    <div class="pc-grid-label" style="color:{primary};">Reference</div>
    {ref_svg}
  </div>
  <div class="pc-grid-box">
    <div class="pc-grid-label" style="color:{primary};">Your Copy</div>
    {blank_svg}
  </div>
</div>
{_pc_legend(ref_colors, primary, light)}
"""

    return f"""
{_sheet_head(data, title, primary, instructions)}
{grids}
"""


def _trace_row(char: str) -> str:
    """One ruled line with four fading trace letters ('trace-a-long')."""
    chars = "".join(
        f'<span class="abc-trace-char" style="color:rgba(0,0,0,{op:.2f});">{_h(char)}</span>'
        for op in _TRACE_OPACITIES
    )
    return f'<div class="abc-rule"><div class="abc-trace-row">{chars}</div></div>'


def _free_line() -> str:
    """Ruled line with nothing on it — free practice."""
    return '<div class="abc-rule"></div>'


def _spacing_line(letter: str) -> str:
    """Spacing practice row of '__  __' starter blanks."""
    pairs = "".join("<span>__&nbsp;&nbsp;__</span>" for _ in range(8))
    return (
        f'<div class="abc-practice-label">Write {_h(letter)} {_h(letter.lower())} '
        f"in the blanks to practice spacing:</div>"
        f'<div class="abc-spacing-row">{pairs}</div>'
    )


def _words_column(heading: str, words: list, primary: str, light: str) -> str:
    items = "".join(f'<div class="abc-word">&#8226;&nbsp;&nbsp;{_h(w)}</div>' for w in words)
    return (
        f'<div class="abc-words-col" style="border-color:{primary};background:{light};">'
        f'<div class="abc-words-title" style="color:{primary};">{_h(heading)}</div>'
        f"{items}"
        f"</div>"
    )


def _render_alphabet(data: dict, primary: str, light: str) -> str:
    """Render an alphabet worksheet fragment.

    Data keys: letter, starting_words, containing_words,
    character_image_path (optional), title, instructions, day_label.
    """
    # Factory upper-cases the letter; normalize raw data the same way.
    letter = str(data.get("letter", "A") or "A")[:1].upper()
    starting_words = list(data.get("starting_words", []) or [])
    containing_words = list(data.get("containing_words", []) or [])
    character_image_path = data.get("character_image_path") or ""
    title = data.get("title", "Alphabet Practice")

    # Centerpiece: large uppercase + lowercase pair, optional character image.
    img_html = ""
    if character_image_path:
        img_html = (
            f'<img class="abc-image" src="{_h(character_image_path)}" '
            f'alt="{_h(letter)} character">'
        )
    centerpiece = (
        f'<div class="abc-centerpiece">'
        f'<span class="abc-letter" style="color:{primary};">'
        f"{_h(letter)}{_h(letter.lower())}</span>"
        f"{img_html}"
        f"</div>"
    )

    practice = (
        f'<div class="abc-practice">'
        f'<div class="abc-practice-label">Trace and write the letter '
        f"{_h(letter)}:</div>"
        f"{_trace_row(letter)}"  # Line 1: uppercase, fading
        f"{_trace_row(letter.lower())}"  # Line 2: lowercase, fading
        f'<div class="abc-practice-label">Now write it on your own:</div>'
        f"{_free_line()}"  # Line 3: free practice
        f"{_spacing_line(letter)}"  # Line 4: spacing blanks
        f"</div>"
    )

    words = (
        '<div class="abc-words"><div class="abc-words-grid">'
        + _words_column(f"Words that start with {letter}", starting_words, primary, light)
        + _words_column(f"Words that have {letter} in them", containing_words, primary, light)
        + "</div></div>"
    )

    instructions = _h(data.get("instructions", "Practice your letters and reading words!"))

    return f"""\
{_sheet_head(data, title, primary, instructions)}
{centerpiece}
{practice}
{words}
"""


def _render_sequencing(data: dict, primary: str, light: str) -> str:
    """Sequencing worksheet. Data keys: title, instructions, activity_name,
    steps (list of {text, image_path?, correct_order?}), show_answers.
    """
    title = data.get("title", "Put It in Order!")
    activity_name = data.get("activity_name", "Activity")
    steps = data.get("steps", []) or []
    show_answers = bool(data.get("show_answers", False))

    instructions = _h(
        data.get(
            "instructions",
            "Cut out each step below. Paste them in the correct order "
            "on another sheet of paper.",
        )
    )

    # The page's own instructions say whether the cards are cut out or only numbered; without
    # any, the default above has the child cut them.
    cut = not data.get("instructions") or _asks_to_cut(data["instructions"])
    scissors = (
        '<div class="seq-scissors">&#9986; - - - - - - Cut here '
        "- - - - - - - - - - - - - - - - - - - -</div>"
    )
    card_cls, card_line = ("seq-card", "") if cut else ("seq-card seq-card-number", "solid")
    card_style = f"border-color:{primary}44;" + (f"border-style:{card_line};" if card_line else "")

    drawn = any(isinstance(s, dict) and s.get("picture") and art.find(s["picture"]) for s in steps)
    pic_px = 118 if len(steps) <= 6 else 96 if len(steps) <= 8 else 70
    if drawn and (room := _room_px(data)) is not None:
        rows = math.ceil(len(steps) / 2)
        pic_px = max(56, min(164, int((room - 40 - (28 if cut else 0)) / rows) - 44))

    cards_html = ""
    for step in steps:
        if not isinstance(step, dict):
            step = {"text": step}
        text = _h(step.get("text", ""))
        correct_order = step.get("correct_order")
        image_path = step.get("image_path")

        # Number box: filled with the correct order in answer-key mode,
        # blank otherwise (mirrors the old image renderer).
        num_inner = ""
        num_cls = "seq-num"
        if show_answers and correct_order is not None:
            num_inner = _h(str(correct_order))
            num_cls = "seq-num seq-num-answer"
        num_box = f'<div class="{num_cls}">{num_inner}</div>'

        img_html = ""
        if image_path:
            img_html = f'<img class="seq-image" src="{_h(image_path)}" alt="">'
        elif step.get("picture") and (found := art.find(step["picture"])):
            img_html = art.image(found, pic_px, cls="seq-picture")

        cards_html += (
            f'<div class="{card_cls}" style="{card_style}">'
            f"{num_box}{img_html}"
            f'<div class="seq-text">{text}</div>'
            f"</div>"
        )

    cards = f'<div class="seq-cards">{cards_html}</div>' if cards_html else ""

    return f"""\
{_SEQ_CSS}
{_sheet_head(data, title, primary, instructions, drawn)}
<div class="seq-activity" style="color:{primary};">Activity: {_h(activity_name)}</div>
{scissors if cut else ""}
{cards}
"""


def _fib_segment_fields(seg: Any) -> tuple[str | None, int | None, bool]:
    """Return (text, gap, newline) for a FillBlankSegment or a plain dict."""
    if isinstance(seg, dict):
        return (
            seg.get("text"),
            int(seg["gap"]) if seg.get("gap") is not None else None,
            bool(seg.get("newline", False)),
        )
    return (
        getattr(seg, "text", None),
        getattr(seg, "gap", None),
        bool(getattr(seg, "newline", False)),
    )


def _render_fill_in_the_blank(data: dict, primary: str, light: str) -> str:
    """Render a fill-in-the-blank worksheet as an HTML fragment.

    Mirrors the old image renderer: text flows inline, each gap is an underlined
    slot with its gray "(n)" number above the line, newline segments become
    paragraph breaks, and the word bank appears as a dashed box of shuffled
    tiles below the passage. With show_answers, each gap slot carries the
    red answer text instead of the blank.
    """
    title = data.get("title", "Fill in the Blank")
    segments = data.get("segments", []) or []
    word_bank = list(data.get("word_bank", []) or [])
    answers = data.get("answers", {}) or {}
    show_answers = bool(data.get("show_answers", False))

    # -- Passage ------------------------------------------------------------
    para_parts: list[str] = []
    paras_html: list[str] = []
    for seg in segments:
        text, gap, newline = _fib_segment_fields(seg)
        if newline:
            paras_html.append("".join(para_parts))
            para_parts = []
        elif text is not None:
            para_parts.append(f'<span class="fib-text">{_h(text)}</span>')
        elif gap is not None:
            ans = answers.get(str(gap))
            if show_answers and ans is not None:
                para_parts.append(
                    f'<span class="fib-gap fib-gap-filled">'
                    f'<span class="fib-answer">{_h(ans)}</span></span>'
                )
            else:
                para_parts.append(
                    f'<span class="fib-gap">'
                    f'<span class="fib-gap-num">({int(gap)})</span>'
                    f"</span>"
                )
    paras_html.append("".join(para_parts))

    paras = "".join(f'<p class="fib-para">{body}</p>' for body in paras_html if body)
    passage_html = f'<div class="fib-passage">{paras}</div>'

    # -- Word bank (shuffled display order) ----------------------------------
    wb_html = ""
    if word_bank:
        shuffled = word_bank[:]
        random.shuffle(shuffled)
        tiles = "".join(f'<span class="fib-wb-tile">{_h(w)}</span>' for w in shuffled)
        wb_html = (
            f'<div class="fib-word-bank">'
            f'<div class="fib-wb-label">Word Bank — write each word in the correct blank above:</div>'
            f'<div class="fib-wb-tiles">{tiles}</div>'
            f"</div>"
        )

    instructions = _h(data.get("instructions", "Use the word bank to fill in the blanks."))

    return f"""\
{_sheet_head(data, title, primary, instructions)}
{passage_html}
{wb_html}
"""


def _story_title_row() -> str:
    return (
        '<div class="sm-story-title">'
        "<b>Story&nbsp;Title:</b>"
        '<div class="sm-story-title-line"></div>'
        "</div>"
    )


def _field_box(field: dict, show_answers: bool, light: str, primary: str) -> str:
    label = _h(field.get("label", ""))
    prompt = field.get("prompt") or ""
    lines = max(1, int(field.get("lines", 2)))
    value = field.get("value") or ""

    prompt_html = f'<div class="sm-prompt">{_h(prompt)}</div>' if prompt else ""

    if show_answers and value:
        body = f'<div class="sm-answer">{_h(value)}</div>'
    else:
        body = "".join('<div class="sm-line"></div>' for _ in range(lines))

    return (
        f'<div class="sm-box">'
        f'<div class="sm-box-label" style="background:{light};'
        f'border-bottom-color:{primary};color:{primary};">{label}</div>'
        f'<div class="sm-box-body">{prompt_html}{body}</div>'
        f"</div>"
    )


def _render_story_map(data: dict, primary: str, light: str) -> str:
    """Render a story map worksheet as an HTML fragment."""
    title = data.get("title", "Story Map")
    show_answers = bool(data.get("show_answers", False))
    fields = data.get("fields", [])

    story_title_html = _story_title_row() if data.get("story_title_field", True) else ""

    boxes = "".join(
        _field_box(f if isinstance(f, dict) else vars(f), show_answers, light, primary)
        for f in fields
    )
    grid_html = f'<div class="sm-grid">{boxes}</div>' if boxes else ""

    instructions = _h(data.get("instructions", "Fill in each box about the story you read."))

    return f"""{_SM_CSS}
{_sheet_head(data, title, primary, instructions)}
{story_title_html}
{grid_html}
"""


def _fmt_num(value: float) -> str:
    """Format a tick value the same way the old image renderer labelled ticks."""
    return str(int(value)) if float(value) == int(value) else str(value)


def _task_get(task: Any, key: str, default: Any = None) -> Any:
    """Read a field from a task that is either a plain dict or a dataclass."""
    if isinstance(task, dict):
        return task.get(key, default)
    return getattr(task, key, default)


def _svg_number_line(task: Any, show_answers: bool, primary: str) -> str:
    """Render one task as an SVG number line fragment.

    Horizontal axis with arrow tips, tick marks every ``step`` from
    ``start`` to ``end`` (inclusive), numeric labels below each tick,
    blank write-in boxes for hidden positions (unless ``show_answers``),
    and filled marks above ``mark_positions`` ticks.

    Optional ``jumps`` — a list of ``{"from": a, "to": b, "label": str}`` —
    draws an arrowed hop arc above the line for each entry (forward or
    backward), used to model addition and subtraction as movement. Set
    ``hop_space: True`` to reserve the same headroom with no arcs drawn, so
    the student has room to draw their own hops.
    """
    start = float(_task_get(task, "start", 0))
    end = float(_task_get(task, "end", 10))
    step = float(_task_get(task, "step", 1)) or 1.0
    hidden = [float(x) for x in _task_get(task, "hidden_positions", []) or []]
    marks = [float(x) for x in _task_get(task, "mark_positions", []) or []]

    # Tick values — same drift-guarded loop as the old image renderer.
    positions: list[float] = []
    val = start
    while val <= end + step * 0.001:
        positions.append(round(val, 10))
        val += step
    if len(positions) < 2:
        return ""

    jumps = [j for j in (_task_get(task, "jumps", []) or []) if isinstance(j, dict)]

    # Hop arcs need headroom above the axis.
    arc_room = 36.0 if jumps or _task_get(task, "hop_space", False) else 0.0
    W = 760.0
    H = 88.0 + arc_room
    pad_x = 18.0
    line_y = 40.0 + arc_room
    label_y = 78.0 + arc_room
    mark_r = 6.0

    x1, x2 = pad_x, W - pad_x
    spacing = (x2 - x1) / (len(positions) - 1)

    parts: list[str] = [
        f'<svg class="nl-svg" viewBox="0 0 {W:.0f} {H:.0f}" '
        f'xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="Number line from {_fmt_num(start)} to {_fmt_num(end)}">',
        # Axis with arrow tips on both ends.
        f'<line class="nl-axis" x1="{x1 - 8:.1f}" y1="{line_y:.1f}" '
        f'x2="{x2 + 8:.1f}" y2="{line_y:.1f}"/>',
        f'<polygon class="nl-axis" fill="#111" points="'
        f"{x2 + 14:.1f},{line_y:.1f} {x2 + 4:.1f},{line_y - 5.5:.1f} "
        f'{x2 + 4:.1f},{line_y + 5.5:.1f}"/>',
        f'<polygon class="nl-axis" fill="#111" points="'
        f"{x1 - 14:.1f},{line_y:.1f} {x1 - 4:.1f},{line_y - 5.5:.1f} "
        f'{x1 - 4:.1f},{line_y + 5.5:.1f}"/>',
    ]

    for i, pos in enumerate(positions):
        tx = x1 + i * spacing
        parts.append(
            f'<line class="nl-tick" x1="{tx:.2f}" y1="{line_y - 8:.1f}" '
            f'x2="{tx:.2f}" y2="{line_y + 8:.1f}"/>'
        )

        is_hidden = any(abs(pos - h) < 0.001 for h in hidden)
        is_marked = any(abs(pos - m) < 0.001 for m in marks)

        if is_marked:
            parts.append(
                f'<circle class="nl-mark" cx="{tx:.2f}" cy="{line_y - 20:.1f}" '
                f'r="{mark_r:.1f}" fill="{primary}"/>'
            )

        if is_hidden and not show_answers:
            # Blank write-in box instead of the number.
            box_w = 30.0
            parts.append(
                f'<rect class="nl-blank" x="{tx - box_w / 2:.2f}" y="{label_y - 22:.1f}" '
                f'width="{box_w:.1f}" height="26" rx="2"/>'
            )
        else:
            parts.append(
                f'<text class="nl-label" x="{tx:.2f}" y="{label_y:.1f}">'
                f"{_h(_fmt_num(pos))}</text>"
            )

    def x_of(value: float) -> float:
        return x1 + (value - start) / step * spacing

    for jump in jumps:
        a = float(jump.get("from", start))
        b = float(jump.get("to", start))
        if a == b:
            continue
        ax, bx = x_of(a), x_of(b)
        top = line_y - 10
        lift = min(arc_room + 4, 22 + abs(bx - ax) * 0.18)
        cx, cy = (ax + bx) / 2, top - lift * 2  # quadratic control point
        parts.append(
            f'<path class="nl-jump" d="M{ax:.2f},{top:.1f} '
            f'Q{cx:.2f},{cy:.1f} {bx:.2f},{top:.1f}" stroke="{primary}"/>'
        )
        # Arrowhead along the curve's end tangent (end minus control point).
        tx, ty = bx - cx, top - cy
        norm = math.hypot(tx, ty) or 1.0
        ux, uy = tx / norm, ty / norm
        px, py = -uy, ux
        parts.append(
            f'<polygon fill="{primary}" points="{bx:.2f},{top:.1f} '
            f"{bx - 9 * ux + 4.5 * px:.2f},{top - 9 * uy + 4.5 * py:.1f} "
            f'{bx - 9 * ux - 4.5 * px:.2f},{top - 9 * uy - 4.5 * py:.1f}"/>'
        )
        label = jump.get("label")
        if label:
            parts.append(
                f'<text class="nl-jump-label" x="{cx:.2f}" y="{top - lift - 4:.1f}">'
                f"{_h(label)}</text>"
            )

    parts.append("</svg>")
    return "".join(parts)


def _render_number_line(data: dict, primary: str, light: str) -> str:
    """Render a number line worksheet as an HTML fragment."""
    title = data.get("title", "Number Line")
    tasks = data.get("tasks", []) or []
    show_answers = bool(data.get("show_answers", False))

    default_instr = (
        "Write the missing numbers on each number line."
        if show_answers
        else "Fill in the missing numbers on each number line."
    )
    instructions = _h(data.get("instructions", default_instr))

    task_html = ""
    for idx, task in enumerate(tasks, 1):
        prompt = _task_get(task, "prompt") or ""
        prompt_html = f'<div class="nl-prompt"><strong>{idx}.</strong> {_h(prompt)}</div>'
        svg = _svg_number_line(task, show_answers, primary)
        if not svg:
            continue
        task_html += f'<div class="nl-task">{prompt_html}{svg}</div>'

    return f"""\
{_sheet_head(data, title, primary, instructions)}
{_NL_CSS}
<div class="nl-tasks">
{task_html}
</div>
"""


def _label_dicts(labels: list) -> list[dict]:
    """Normalize label entries (dicts or objects) to plain dicts."""
    out: list[dict] = []
    for item in labels:
        if isinstance(item, dict):
            out.append(item)
        else:
            out.append(
                {
                    "number": getattr(item, "number", None),
                    "answer": getattr(item, "answer", ""),
                    "hint": getattr(item, "hint", None),
                }
            )
    return out


def _diagram_html(labels: list[dict], image_path: str | None, primary: str) -> str:
    """Diagram box: image if provided, else a blank drawing space, with callout dots."""
    if image_path:
        inner = f'<img src="{_h(image_path)}" alt="Diagram">'
    else:
        inner = '<div class="ld-diagram-placeholder"></div>'  # blank: the child draws here

    # Numbered callout circles spread across the box, mirroring the old image layout
    n = len(labels)
    dots: list[str] = []
    for idx, lbl in enumerate(labels):
        frac = (idx + 0.5) / max(n, 1)
        left = frac * 100
        top = 35 + (idx % 2) * 30  # stagger two rows, as a percentage
        dots.append(
            f'<div class="ld-callout" style="left:{left:.2f}%;top:{top}%;"'
            f' data-number="{_h(lbl.get("number", idx + 1))}">'
            f"{_h(lbl.get('number', idx + 1))}</div>"
        )

    return f'<div class="ld-diagram">{inner}{"".join(dots)}' f"</div>"


def _word_bank_html(labels: list[dict], primary: str, light: str, hints: bool = True) -> str:
    """Shuffled tile bank of the label answers (plus optional hints).

    ``hints=False`` prints the words alone: on a drawing page the clues sit on the numbered
    lines, so a tile that carried its own clue would give the answer away."""
    tiles = [
        {"answer": lbl.get("answer", ""), "hint": lbl.get("hint") if hints else None}
        for lbl in labels
    ]
    random.shuffle(tiles)

    tile_html = "".join(
        f'<span class="ld-word-tile" style="border-color:{_h(primary)};">'
        f"{_h(t['answer'])}"
        + (f'<span class="ld-word-tile-hint">{_h(t["hint"])}</span>' if t["hint"] else "")
        + "</span>"
        for t in tiles
    )

    return (
        f'<div class="ld-word-bank" style="background:{_h(light)};">'
        f'<div class="ld-word-bank-title" style="color:{_h(primary)};">Word Bank:</div>'
        f'<div class="ld-word-bank-tiles">{tile_html}</div>'
        f"</div>"
    )


def _label_slot(label: dict, show_answers: bool, clue: bool = False) -> str:
    """One numbered slot: '3. ______________' or the answer in answer mode.

    ``clue=True`` prints the label's hint before the blank ('1. wiggles to swim: ______'), so the
    number means one part whatever way the child drew the picture."""
    number = _h(label.get("number", ""))
    if show_answers:
        body = f'<span class="ld-label-answer">{_h(label.get("answer", ""))}</span>'
    else:
        body = '<span class="ld-label-blank"></span>'
    hint = label.get("hint")
    clue_html = f'<span class="ld-label-clue">{_h(hint)}:</span>' if clue and hint else ""
    return (
        f'<div class="ld-label-slot">'
        f'<span class="ld-label-number">{number}.</span>'
        f"{clue_html}{body}</div>"
    )


def _render_labeled_diagram(data: dict, primary: str, light: str) -> str:
    """Render a labeled diagram worksheet as an HTML fragment."""
    title = data.get("title", "Labeled Diagram")
    show_answers = bool(data.get("show_answers", False))
    word_bank = bool(data.get("word_bank", False))
    image_path = data.get("image_path")
    labels = _label_dicts(data.get("labels", []))

    if image_path:
        diagram = _diagram_html(labels, image_path, primary)
        how = ""
    else:
        # No picture: the child draws it. Numbers printed at fixed spots in an empty box would
        # point at nothing (and at the wrong part when the drawing faces the other way), so the
        # box stays empty and each number is defined by its clue on the line below.
        diagram = '<div class="ld-diagram ld-draw"></div>'
        how = (
            '<div class="ld-draw-how">Write each number on your drawing, next to the part '
            "its clue tells about.</div>"
        )
    bank = _word_bank_html(labels, primary, light, hints=bool(image_path)) if word_bank else ""
    slots = "".join(_label_slot(lbl, show_answers, clue=not image_path) for lbl in labels)
    labels_html = f'<div class="ld-labels">{slots}</div>' if slots else ""

    instructions = _h(data.get("instructions", "Label each part of the diagram."))

    return f"""{_LD_CSS}
{_sheet_head(data, title, primary, instructions)}
{how}
{diagram}
{bank}
{labels_html}
"""


def _render_two_operand(data: dict, primary: str, light: str) -> str:
    """Render a two-operand math worksheet as an HTML fragment.

    Vertical stacks: each problem is right-aligned digits with an
    operator line, underline, and answer box.
    """
    title = data.get("title", "Two-Operand Practice")
    problems = data.get("problems", []) or []

    problems_html = ""
    for i, prob in enumerate(problems, 1):
        if isinstance(prob, dict):
            a = _h(str(prob.get("operand_one", "")))
            b = _h(str(prob.get("operand_two", "")))
            op = _h(str(prob.get("operator", "+")))
        else:
            a = _h(str(getattr(prob, "operand_one", "")))
            b = _h(str(getattr(prob, "operand_two", "")))
            op_val = getattr(prob, "operator", "+")
            op = _h(str(op_val.value if hasattr(op_val, "value") else op_val))

        width = max(len(a), len(b))
        problems_html += (
            f'<div class="to-problem">'
            f'<span class="to-num">{i}.</span>'
            f'<div class="to-stack">'
            f'<div class="to-row">{a.rjust(width)}</div>'
            f'<div class="to-row"><span class="to-op">{op}</span>{b.rjust(width)}</div>'
            f'<div class="to-underline" style="width:{width * 1.2}em;"></div>'
            f'<div class="to-answer-box"></div>'
            f"</div></div>"
        )

    instructions = _h(data.get("instructions", "Solve each problem. Show your work if needed."))

    return f"""\
{_sheet_head(data, title, primary, instructions)}
<div class="to-grid">{problems_html}</div>
"""


# ── Letter (incoming letter / reply / envelope) ────────────────────────────

_LETTER_CSS = """\
<style>
  .lt-card { position: relative; border: 2px solid; border-radius: 6px; padding: 12px 18px 10px; margin: 6px 0 12px; font-family: Georgia, 'Palatino Linotype', 'Book Antiqua', serif; font-size: 12pt; line-height: 1.55; page-break-inside: avoid; break-inside: avoid; }
  .lt-card.parchment { background: #f7edd3; border-color: #b9975b; box-shadow: inset 0 0 18px rgba(150, 110, 40, 0.18); }
  .lt-place { text-align: right; padding-right: 40px; font-style: italic; font-size: 10pt; color: #555; margin-bottom: 4px; }
  .lt-greeting, .lt-closing { font-style: italic; }
  .lt-body p { margin: 0 0 7px; text-indent: 1.5em; }
  .lt-signoff { margin-left: 55%; margin-top: 4px; }
  .lt-signature { font-weight: bold; font-style: italic; font-size: 13pt; }
  .lt-seal { position: absolute; top: -12px; right: -10px; width: 46px; height: 46px; border-radius: 50%; background: radial-gradient(circle at 35% 35%, #d64545, #8f1414 70%); color: #f7d9a8; font-weight: bold; font-size: 18pt; display: flex; align-items: center; justify-content: center; box-shadow: 0 1px 3px rgba(0,0,0,.45); font-family: Georgia, serif; }
  .lt-reply { margin-top: 4px; }
  .lt-reply-label { font-size: 10pt; font-weight: bold; color: #666; margin-bottom: 2px; }
  .lt-write { font-size: 13pt; margin: 6px 0 2px; }
  .lt-line { position: relative; border-bottom: 1.5px solid #9a9a9a; height: 34px; }
  .lt-starter { position: absolute; left: 1.5em; bottom: 3px; color: #9a9a9a; font-size: 12.5pt; }
  .lt-closing-row { display: flex; justify-content: flex-end; gap: 14px; align-items: baseline; margin-top: 12px; font-size: 11.5pt; }
  .lt-closing-row .lt-choice { border: 1.5px solid #bbb; border-radius: 12px; padding: 0 9px; font-style: italic; }
  .lt-sign-line { margin-left: 55%; border-bottom: 1.5px solid #9a9a9a; height: 34px; margin-top: 4px; }
  .lt-sign-hint { margin-left: 55%; font-size: 8.5pt; color: #888; }
  .lt-extras { display: flex; gap: 12px; margin-top: 12px; page-break-inside: avoid; break-inside: avoid; }
  .lt-box { flex: 1; border: 1.5px dashed; border-radius: 5px; padding: 6px 10px; }
  .lt-box-title { font-size: 9.5pt; font-weight: bold; margin-bottom: 4px; }
  .lt-tile { display: inline-block; border: 1px solid #999; border-radius: 3px; padding: 1px 7px; margin: 2px 4px 2px 0; font-size: 11pt; background: #fff; }
  .lt-check { font-size: 10.5pt; margin: 2px 0; }
  .lt-check-box { display: inline-block; width: 13px; height: 13px; border: 1.5px solid #333; margin-right: 7px; vertical-align: -1px; }
  .lt-envelope { break-before: page; page-break-before: always; }
  .lt-env-svg { width: 100%; height: auto; display: block; }
  .lt-env-svg text { font-family: 'Trebuchet MS', Arial, sans-serif; }
  @media screen { .lt-envelope { border-top: 2px dashed #bbb; margin-top: 0.4in; padding-top: 0.3in; } }
</style>"""


def _svg_envelope(to_text: str, from_text: str, primary: str) -> str:
    """Cut-and-fold envelope: solid outline to cut, dashed lines to fold.

    The printed centre panel is the envelope front (stamp, From, To); the four
    flaps fold BACK, away from the printed side, so the address stays visible.
    """
    outline = (
        "170,10 570,10 630,200 730,230 730,570 630,600 "
        "590,860 150,860 110,600 10,570 10,230 110,200"
    )
    folds = [(110, 200, 630, 200), (630, 200, 630, 600), (630, 600, 110, 600), (110, 600, 110, 200)]
    parts = [
        '<svg class="lt-env-svg" viewBox="0 0 740 870" xmlns="http://www.w3.org/2000/svg" '
        'role="img" aria-label="Cut-out envelope with fold lines">',
        f'<polygon points="{outline}" fill="#fff" stroke="#222" stroke-width="2.5"/>',
    ]
    for x1, y1, x2, y2 in folds:
        parts.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#888" '
            f'stroke-width="1.6" stroke-dasharray="9 6"/>'
        )

    def label(x: float, y: float, text: str, rotate: int = 0, size: int = 13) -> str:
        rot = f' transform="rotate({rotate} {x} {y})"' if rotate else ""
        return (
            f'<text x="{x}" y="{y}" font-size="{size}" fill="#888" text-anchor="middle"{rot}>'
            f"{_h(text)}</text>"
        )

    parts += [
        label(370, 105, "TOP FLAP: fold back last and seal it shut", size=14),
        label(370, 740, "BOTTOM FLAP: fold back, then glue the edges", size=14),
        label(60, 400, "fold back", rotate=-90),
        label(680, 400, "fold back", rotate=90),
        # Stamp box
        f'<rect x="538" y="216" width="76" height="90" fill="none" stroke="{primary}" '
        f'stroke-width="2" stroke-dasharray="5 4"/>',
        label(576, 256, "draw a", size=12),
        label(576, 272, "stamp", size=12),
        # From (top-left)
        f'<text x="128" y="234" font-size="14" font-weight="bold" fill="{primary}">From:</text>',
        '<line x1="178" y1="236" x2="400" y2="236" stroke="#999" stroke-width="1.3"/>',
        '<line x1="128" y1="266" x2="400" y2="266" stroke="#999" stroke-width="1.3"/>',
        # To (centre)
        f'<text x="230" y="420" font-size="18" font-weight="bold" fill="{primary}">To:</text>',
        '<line x1="268" y1="422" x2="560" y2="422" stroke="#999" stroke-width="1.5"/>',
        '<line x1="230" y1="467" x2="560" y2="467" stroke="#999" stroke-width="1.5"/>',
        '<line x1="230" y1="512" x2="560" y2="512" stroke="#999" stroke-width="1.5"/>',
    ]
    if from_text:
        parts.append(f'<text x="182" y="230" font-size="14" fill="#333">{_h(from_text)}</text>')
    if to_text:
        parts.append(f'<text x="274" y="416" font-size="17" fill="#333">{_h(to_text)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _render_letter(data: dict, primary: str, light: str) -> str:
    """Render a letter worksheet: an incoming letter, a reply frame, or both.

    Fields (all optional except that at least one of incoming/reply should be present):
      style: "plain" (default) or "parchment" (tinted card with a wax seal)
      incoming: {place_date, greeting, body (paragraphs split on blank lines),
                 closing, signature, seal}  — or a plain string used as the body
      reply: {greeting, paragraphs: [{starter, lines}], closing_options, signature_line}
      word_bank: spelling-helper words; checklist: self-edit items rendered as checkboxes
      envelope: true, or {to, from} to pre-print either line; adds a cut-and-fold
                envelope on its own printed page
    """
    title = data.get("title", "Letter")
    style = data.get("style", "plain")
    incoming = data.get("incoming")
    reply = data.get("reply")
    word_bank = data.get("word_bank", []) or []
    checklist = data.get("checklist", []) or []
    envelope = data.get("envelope")

    instructions = _h(data.get("instructions", "Read the letter, then write a letter back."))

    incoming_html = ""
    if incoming:
        if isinstance(incoming, str):
            incoming = {"body": incoming}
        parchment = style == "parchment"
        card_style = "" if parchment else f"background:{light};border-color:{primary};"
        signature = incoming.get("signature", "")
        seal_html = ""
        if parchment:
            seal_char = incoming.get("seal") or (signature[:1] if signature else "✦")
            seal_html = f'<div class="lt-seal">{_h(seal_char)}</div>'
        place = incoming.get("place_date")
        body_html = _paragraphs(str(incoming.get("body", "")))
        greeting = incoming.get("greeting")
        closing = incoming.get("closing")
        incoming_html = (
            f'<div class="lt-card{" parchment" if parchment else ""}" style="{card_style}">'
            f"{seal_html}"
            + (f'<div class="lt-place">{_h(place)}</div>' if place else "")
            + (f'<div class="lt-greeting">{_h(greeting)}</div>' if greeting else "")
            + f'<div class="lt-body">{body_html}</div>'
            + '<div class="lt-signoff">'
            + (f'<div class="lt-closing">{_h(closing)}</div>' if closing else "")
            + (f'<div class="lt-signature">{_h(signature)}</div>' if signature else "")
            + "</div></div>"
        )

    reply_html = ""
    if reply:
        greeting = reply.get("greeting", "Dear ________________,")
        rows = ""
        for para in reply.get("paragraphs", []) or [{"lines": 6}]:
            starter = para.get("starter", "") if isinstance(para, dict) else str(para)
            n_lines = max(1, int(para.get("lines", 2) if isinstance(para, dict) else 2))
            first = f'<span class="lt-starter">{_h(starter)}</span>' if starter else ""
            rows += f'<div class="lt-line">{first}</div>'
            rows += '<div class="lt-line"></div>' * (n_lines - 1)
        closing_opts = reply.get("closing_options", []) or []
        closing_html = ""
        if closing_opts:
            choices = "".join(f'<span class="lt-choice">{_h(c)}</span>' for c in closing_opts)
            closing_html = f'<div class="lt-closing-row"><span>Circle one:</span>{choices}</div>'
        sign_html = ""
        if reply.get("signature_line", True):
            sign_html = (
                '<div class="lt-sign-line"></div><div class="lt-sign-hint">sign your name</div>'
            )
        reply_html = (
            f'<div class="lt-reply">'
            f'<div class="lt-reply-label" style="color:{primary};">Your letter</div>'
            f'<div class="lt-write">{_h(greeting)}</div>'
            f"{rows}{closing_html}{sign_html}</div>"
        )

    extras = ""
    if word_bank:
        tiles = "".join(f'<span class="lt-tile">{_h(w)}</span>' for w in word_bank)
        extras += (
            f'<div class="lt-box" style="border-color:{primary};">'
            f'<div class="lt-box-title" style="color:{primary};">Words to help you spell</div>'
            f"{tiles}</div>"
        )
    if checklist:
        items = "".join(
            f'<div class="lt-check"><span class="lt-check-box"></span>{_h(c)}</div>'
            for c in checklist
        )
        extras += (
            f'<div class="lt-box" style="border-color:{primary};">'
            f'<div class="lt-box-title" style="color:{primary};">Check your letter</div>'
            f"{items}</div>"
        )
    extras_html = f'<div class="lt-extras">{extras}</div>' if extras else ""

    envelope_html = ""
    if envelope:
        env = envelope if isinstance(envelope, dict) else {}
        envelope_html = (
            f'<div class="lt-envelope">'
            f'<div class="ws-title" style="color:{primary};border-bottom-color:{primary};">'
            f"Make an Envelope</div>"
            f'<div class="ws-instructions">&#9986; Cut along the solid line. Fold the four flaps '
            f"BACK on the dashed lines, side flaps first. Glue the bottom flap, tuck your letter "
            f"inside, and seal the top. (Fold your letter in half the long way, then in thirds, "
            f"so it fits.)</div>"
            f'{_svg_envelope(env.get("to", ""), env.get("from", ""), primary)}'
            f"</div>"
        )

    return f"""{_LETTER_CSS}
{_sheet_head(data, title, primary, instructions)}
{incoming_html}
{reply_html}
{extras_html}
{envelope_html}
"""


# ── Dispatch table ─────────────────────────────────────────────────────────


def _shape_svg(shape_type: str, color: str, size: int = 84, flipped: bool = False) -> str:
    """Return an inline <svg> drawing one real CSS/SVG-proportioned plane figure."""
    stroke = 'stroke="#222" stroke-width="4" stroke-linejoin="round"'
    if shape_type == "circle":
        inner = f'<circle cx="50" cy="50" r="42" fill="{color}" {stroke}/>'
    elif shape_type == "square":
        inner = f'<rect x="10" y="10" width="80" height="80" fill="{color}" {stroke}/>'
    elif shape_type == "rectangle":
        inner = f'<rect x="4" y="24" width="92" height="52" fill="{color}" {stroke}/>'
    elif shape_type == "triangle":
        inner = f'<polygon points="50,8 92,90 8,90" fill="{color}" {stroke}/>'
    else:
        inner = ""
    tr = ' style="transform:scaleX(-1);"' if flipped else ""
    return f'<svg viewBox="0 0 100 100" width="{size}" height="{size}"{tr}>{inner}</svg>'


def _render_shape_id(data: dict, primary: str, light: str) -> str:
    """Real CSS/SVG-drawn plane figures: naming gallery, attribute count, attribute
    sort, or a mirror-image matching puzzle. Data keys: title, instructions, mode
    ("gallery" | "attributes" | "sort" | "mirror_match"), shapes, word_bank, categories.
    """
    title = data.get("title", "Shapes")
    mode = data.get("mode", "gallery")
    shapes = data.get("shapes", [])
    instructions = _h(data.get("instructions", "Look at each shape."))

    body = ""
    if mode == "gallery":
        cards = ""
        for sh in shapes:
            svg = _shape_svg(sh["type"], sh.get("color", light))
            label = sh.get("label")
            label_html = (
                f'<div class="shid-label-filled">{_h(label)}</div>'
                if label
                else '<div class="shid-blank"></div>'
            )
            cards += (
                f'<div class="shid-card" style="border-color:{primary};">{svg}{label_html}</div>'
            )
        bank_html = ""
        word_bank = data.get("word_bank")
        if word_bank:
            tiles = "".join(f'<div class="ws-tile">{_h(w)}</div>' for w in word_bank)
            bank_html = (
                '<div class="ws-tile-bank"><div class="ws-tile-bank-label">Word bank</div>'
                f'<div class="ws-tiles">{tiles}</div></div>'
            )
        body = f'<div class="shid-gallery">{cards}</div>{bank_html}'
    elif mode == "attributes":
        cards = ""
        for sh in shapes:
            svg = _shape_svg(sh["type"], sh.get("color", light), size=78)
            cards += (
                f'<div class="shid-card" style="border-color:{primary};">{svg}'
                '<div class="shid-attr-row">Sides: ____&nbsp;&nbsp; Corners: ____</div></div>'
            )
        body = f'<div class="shid-gallery">{cards}</div>'
    elif mode == "pattern":
        cards = ""
        for sh in shapes:
            if sh.get("blank"):
                cards += (
                    f'<div class="shid-card shid-pattern-blank" style="border-color:{primary};">'
                    "?</div>"
                )
            else:
                svg = _shape_svg(sh["type"], sh.get("color", light), size=72)
                cards += f'<div class="shid-card" style="border-color:{primary};">{svg}</div>'
        body = f'<div class="shid-gallery">{cards}</div>'
    elif mode == "sort":
        letters = "ABCDEFGHIJ"
        bank_items = ""
        for i, sh in enumerate(shapes):
            svg = _shape_svg(sh["type"], sh.get("color", light), size=56)
            bank_items += f'<div class="shid-bank-item">{svg}<div class="shid-letter">{letters[i]}</div></div>'
        categories = data.get("categories", [])
        cat_html = ""
        for c in categories:
            cat_html += (
                f'<div class="ws-category" style="border-color:{primary};">'
                f'<div class="ws-category-label">{_h(c)}</div>'
                '<div class="shid-write-line">Letters: ______________</div>'
                "</div>"
            )
        n_cols = max(1, len(categories))
        body = (
            f'<div class="shid-bank-row">{bank_items}</div>'
            f'<div class="word-sort-categories" style="grid-template-columns:repeat({n_cols},1fr);">'
            f"{cat_html}</div>"
        )
    elif mode == "mirror_match":
        rows_html = ""
        for row in shapes:
            ref = _shape_svg(row["type"], row.get("color", light), size=60)
            opts = ""
            for opt in row.get("options", []):
                opt_svg = _shape_svg(
                    opt["type"],
                    opt.get("color", row.get("color", light)),
                    size=60,
                    flipped=opt.get("flipped", False),
                )
                opts += f'<div class="shid-mirror-opt">{opt_svg}</div>'
            rows_html += (
                f'<div class="shid-mirror-row"><div class="shid-mirror-ref">{ref}</div>'
                f'<div class="shid-mirror-eq">=</div><div class="shid-mirror-opts">{opts}</div></div>'
            )
        body = rows_html

    return f"""
{_sheet_head(data, title, primary, instructions)}
{body}
"""


def _render_picture_sequence(data: dict, primary: str, light: str) -> str:
    """Ordered-step cards with a blank number box for the student to fill in.
    Data keys: title, instructions, steps (list of {emoji, text}, pre-shuffled by the caller).
    """
    title = data.get("title", "Put It In Order")
    steps = data.get("steps", [])
    instructions = _h(
        data.get("instructions", "Write 1, 2, 3... in the boxes to put these in order.")
    )

    cards = ""
    pictures = [art.find(st["picture"]) if st.get("picture") else None for st in steps]
    cls = "pseq-card pseq-drawn" if any(pictures) else "pseq-card"
    for st, found in zip(steps, pictures, strict=True):
        mark = (
            art.image(found, 190 if len(steps) == 3 else 150, cls="pseq-pic")
            if found
            else f'<div class="pseq-emoji">{_h(st.get("emoji") or "")}</div>'
        )
        cards += (
            f'<div class="{cls}" style="border-color:{primary};">'
            '<div class="pseq-number-box"></div>'
            f"{mark}"
            f'<div class="pseq-text">{_h(st.get("text", ""))}</div>'
            "</div>"
        )

    return f"""
{_sheet_head(data, title, primary, instructions, any(pictures))}
<div class="pseq-row">{cards}</div>
"""


def _render_mirror_message(data: dict, primary: str, light: str) -> str:
    """A CSS-mirrored ('transform: scaleX(-1)') letter activity. Data keys: title,
    instructions, mode ("intro" | "trace"), letters (intro mode), phrase + reveal_note (trace mode).
    """
    title = data.get("title", "Mirror Message")
    mode = data.get("mode", "trace")
    instructions = _h(data.get("instructions", ""))

    if mode == "intro":
        items = ""
        for ch in data.get("letters", []):
            items += (
                '<div class="mm-intro-pair">'
                f'<div class="mm-intro-normal">{_h(ch)}</div>'
                '<div class="mm-intro-arrow">&rarr;</div>'
                f'<div class="mm-intro-mirrored" style="border-color:{primary};color:{primary};">'
                f"{_h(ch)}</div></div>"
            )
        body = f'<div class="mm-intro-row">{items}</div>'
    else:
        boxes = ""
        for ch in data.get("phrase", ""):
            if ch == " ":
                boxes += '<div class="mm-space"></div>'
            else:
                boxes += (
                    f'<div class="mm-box" style="border-color:{primary};">'
                    f'<span class="mm-letter">{_h(ch)}</span></div>'
                )
        body = f'<div class="mm-trace-row">{boxes}</div>'
        reveal = data.get("reveal_note")
        if reveal:
            body += f'<div class="mm-reveal-note">{_h(reveal)}</div>'

    return f"""
{_sheet_head(data, title, primary, instructions)}
{body}
"""


def _picture_page(kind: str):
    """A picture page: the taller head, then what ``picture_pages`` lays out."""

    def render(data: dict, primary: str, light: str) -> str:
        instructions = data.get("instructions") or picture_pages.DEFAULT_INSTRUCTIONS[kind]
        page = {k: v for k, v in data.items() if k not in _INJECTED}
        room = data.get("room_px") or picture_pages.DEFAULT_ROOM
        return (
            f"{picture_pages.CSS}\n"
            f"{_sheet_head(data, data.get('title', ''), primary, _h(instructions), roomy=True)}\n"
            f"{picture_pages.PAGES[kind](page, primary, _tint(light), room)}"
        )

    return render


# What the packet adds to a page's data for the renderer; never part of the stored week.
_INJECTED = ("day_label", "head_picture", "room_px")


_RENDERERS = {
    **{kind: _picture_page(kind) for kind in picture_pages.PAGES},
    "readingWorksheet": _render_reading,
    "featureMatrixWorksheet": _render_feature_matrix,
    "treeMapWorksheet": _render_tree_map,
    "oddOneOutWorksheet": _render_odd_one_out,
    "matchingWorksheet": _render_matching,
    "causeEffectWorksheet": _render_cause_effect,
    "frayerModelWorksheet": _render_frayer_model,
    "wordSortWorksheet": _render_word_sort,
    "writingScaffoldWorksheet": _render_writing_scaffold,
    "tChartWorksheet": _render_t_chart,
    "errorAuditWorksheet": _render_error_audit,
    "tenFrameWorksheet": _render_ten_frame,
    "readClockWorksheet": _render_read_clock,
    "barGraphWorksheet": _render_bar_graph,
    "pictographWorksheet": _render_pictograph,
    "shapeIdWorksheet": _render_shape_id,
    "pictureSequenceWorksheet": _render_picture_sequence,
    "mirrorMessageWorksheet": _render_mirror_message,
    # Composable content blocks (see "Content blocks" above)
    "storyPanel": _render_story_panel,
    "doingCard": _render_doing_card,
    "noteBox": _render_note_box,
    "cutLine": _render_cut_line,
    "taskList": _render_task_list,
    "speedMath": _render_speed_math,
    "fractionStrips": _render_fraction_strips,
    "fractionCircles": _render_fraction_circles,
    "fractionArea": _render_fraction_area,
    "fractionNumberLine": _render_fraction_number_line,
    "heartBar": _render_heart_bar,
    "colorKey": _render_color_key,
    "colorTask": _render_color_task,
    "calibrationRuler": _render_calibration_ruler,
    "cutCards": _render_cut_cards,
    "richText": _render_rich_text,
    "comparePairs": _render_compare_pairs,
    "logoBadge": _render_logo_badge,
    "vennDiagramWorksheet": _render_venn_diagram,
    "handwritingWorksheet": _render_handwriting,
    "pixelCopyWorksheet": _render_pixel_copy,
    "alphabetWorksheet": _render_alphabet,
    "sequencingWorksheet": _render_sequencing,
    "fillInBlankWorksheet": _render_fill_in_the_blank,
    "storyMapWorksheet": _render_story_map,
    "numberLineWorksheet": _render_number_line,
    "labeledDiagramWorksheet": _render_labeled_diagram,
    "twoOperandWorksheet": _render_two_operand,
    "letterWorksheet": _render_letter,
    "prepCheckList": _render_prep_check_list,
    "mathWorksheet": _render_two_operand,  # legacy math kind → HTML two-operand
}

#: Worksheet kinds that have an HTML renderer.
HTML_SUPPORTED_KINDS: frozenset[str] = frozenset(_RENDERERS)


def _render_block(kind: str, data: dict, primary: str, light: str) -> str:
    """Render one block by kind, returning '' for unknown kinds."""
    renderer = _RENDERERS.get(kind)
    if renderer is None:
        logger.warning("render_page: unknown block kind %r skipped", kind)
        return ""
    return renderer(data, primary, light)


def render_worksheet_html(kind: str, data: dict, day_label: str = "") -> str | None:
    """Return an HTML fragment for *kind* populated with *data*, or None if unsupported."""
    renderer = _RENDERERS.get(kind)
    if renderer is None:
        return None
    primary, light = get_day_palette(day_label)
    # Inject day_label so renderers can include the header
    enriched = {**data, "day_label": day_label}
    # Whole worksheets print a day bar; content blocks don't, so their titles stay as written.
    if day_label and kind.endswith("Worksheet") and isinstance(data.get("title"), str):
        enriched["title"] = _without_day_prefix(data["title"], day_label)
    return renderer(enriched, primary, light)


def render_page(
    blocks: list[tuple[str, dict]],
    meta: dict | None = None,
    layout: str = "classic",
) -> str:
    """
    Render a sequence of ``(kind, data)`` blocks into one page fragment, wrapped
    in the named layout's chrome.

    ``meta`` carries layout-level page data (title, subtitle, day_index, status);
    see ``worksheet_layouts`` for the recognised keys.  Unknown block kinds are
    skipped rather than raising, so a typo degrades to a missing block instead of
    a failed run.
    """
    meta = dict(meta or {})
    day_label = meta.get("day_label", "")
    primary, light = get_day_palette(day_label)
    inner = "".join(_render_block(kind, data, primary, light) for kind, data in blocks)
    return get_layout(layout).render_page(inner, meta, primary, light)


def build_print_packet_html(
    pages: list[tuple[str, str]],
    packet_title: str = "Weekly Worksheets",
    layout: str = "classic",
    audience: Audience = "child",
) -> str:
    """
    Assemble a full printable HTML document from a list of (day_label, html_fragment) tuples.

    ``layout`` selects the page-chrome stylesheet to include alongside the base
    CSS.  Block CSS is always included; it is namespaced under ``.fx-`` so it
    cannot affect the historical worksheet types.

    ``audience`` picks the typeface: ``"child"`` (Andika, for beginning readers) or ``"adult"``
    (Recursive). Fonts are embedded, so the page loads nothing over the network.

    Opens the browser print dialog automatically when loaded.
    """
    page_divs = []
    for i, (_day_label, fragment) in enumerate(pages):
        is_last = i == len(pages) - 1
        cls = "page last-page" if is_last else "page"
        page_divs.append(f'<div class="{cls}">{fragment}</div>')

    body = "\n".join(page_divs)
    pictures = art.definitions(body)  # each drawing once, before the pages that refer to it
    if pictures:
        body = f"{pictures}\n{body}"
    # Auto-trigger print dialog; close tab after printing if opened as popup
    body += '\n<script>window.addEventListener("load", () => window.print());</script>'

    css = _CSS + "\n" + _BLOCK_CSS + "\n" + _font_css(audience)
    layout_css = get_layout(layout).css
    if layout_css:
        css += "\n" + layout_css

    return _HTML_WRAPPER.format(title=_h(packet_title), css=css, body=body)
