"""Deterministic rendering of a stored WeekDoc: packet, teacher guide, parent prep sheet (M2.4).

Rendering happens on demand from stored data and never stores HTML with the child's name in it
(D3). The optional ``{{student_name}}`` token is swapped in for the name before rendering. The
name is plain text at that point: every renderer escapes it like any other text, so a name
like ``<b>`` cannot inject markup. Names the model wrote directly are escaped the same way.

Determinism: the fill-in-the-blank renderer shuffles its word bank with ``random``; each worksheet
is rendered under a seed derived from its id so repeated renders are byte-identical.
"""

from __future__ import annotations

import html
import random
import re
import sys
import zlib
from pathlib import Path
from typing import Any

try:  # package context
    from .. import worksheet_html_renderer as _r
    from ..print_fonts import font_face_css, font_stack
except ImportError:  # scripts put src/ on sys.path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import worksheet_html_renderer as _r  # type: ignore
    from print_fonts import font_face_css, font_stack  # type: ignore

from . import art
from .kinds import HEADLESS_PAGE_KINDS, computed_answers, is_page, item_refs
from .kinds_pictures import PICTURE_KINDS
from .models import WeekDoc

DEFAULT_NAME = "your child"
_TOKEN_RE = re.compile(r"\{\{\s*student_name\s*\}\}")
_MAX_NAME = 40

_DAY_CLASS = {"Tuesday": "tue", "Wednesday": "wed", "Thursday": "thu", "Friday": "fri"}

_GUIDE_CSS = (
    font_face_css("adult")
    + """\
    @page { size: letter; margin: 0.5in 0.6in; }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: """
    + font_stack("adult")
    + """; font-size: 11pt; color: #1B2433; line-height: 1.55; }
    @media screen { body { background: #b0b0b0; padding: 24px; } .page { background: white; max-width: 7.5in; margin: 0 auto 28px; padding: 0.45in 0.5in; box-shadow: 0 4px 18px rgba(0,0,0,.28); min-height: 10.3in; } }
    @media print { body { background: white; padding: 0; } .page { padding: 0; box-shadow: none; } * { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }
    .page { page-break-after: always; break-after: page; }
    .page:last-child { page-break-after: avoid; break-after: avoid; }
    h1 { font-size: 18pt; color: #1d4ed8; border-bottom: 3px solid #1d4ed8; padding-bottom: 5px; margin-bottom: 12px; }
    h2 { font-size: 13pt; color: #fff; background: #1d4ed8; padding: 5px 10px; border-radius: 3px; margin: 14px 0 6px; }
    h2.tue { background: #15803d; }
    h2.wed { background: #9f1239; }
    h2.thu { background: #c2410c; }
    h2.fri { background: #0f766e; }
    h3 { font-size: 11pt; font-weight: bold; color: #444; margin: 8px 0 3px; }
    p, li { font-size: 10pt; margin-bottom: 5px; }
    ul { padding-left: 18px; margin-bottom: 8px; }
    .answer-box { background: #f0f4ff; border-left: 4px solid #1d4ed8; padding: 6px 10px; margin: 4px 0 10px; border-radius: 0 4px 4px 0; font-size: 10pt; }
    .answer-box.tue { background: #f0fff4; border-color: #15803d; }
    .answer-box.wed { background: #fff1f2; border-color: #9f1239; }
    .answer-box.thu { background: #fff7f0; border-color: #c2410c; }
    .answer-box.fri { background: #f0fff8; border-color: #0f766e; }
    .misconception { background: #fff3cd; border-left: 4px solid #d97706; padding: 6px 10px; margin: 4px 0 8px; border-radius: 0 4px 4px 0; font-size: 10pt; }
    .extension { background: #e8f5e9; border-left: 4px solid #15803d; padding: 6px 10px; margin: 4px 0 8px; border-radius: 0 4px 4px 0; font-size: 10pt; }
    .discuss { background: #fce7f3; border-left: 4px solid #9d174d; padding: 6px 10px; margin: 4px 0 8px; border-radius: 0 4px 4px 0; font-size: 10pt; }
"""
)
# Added only to guides that have a script, so older guides stay byte-for-byte the same.
_SAY_CSS = """\
    .say { margin: 4px 0 10px 12px; }
    .say p { font-size: 10.5pt; }
"""
# Double quotation marks only: ' and ’ are also apostrophes ("Let's", "we’ll").
_QUOTES = '"“”'


class RenderError(ValueError):
    """A stored week could not be rendered (never silently skipped)."""


def clean_name(name: str | None) -> str:
    """Validate a display name; None or blank falls back to a generic phrase."""
    if name is None or not name.strip():
        return DEFAULT_NAME
    name = name.strip()
    if len(name) > _MAX_NAME or any(ord(c) < 32 for c in name):
        raise RenderError("student name must be 1-40 printable characters")
    return name


def substitute_name(value: Any, name: str | None) -> Any:
    """Return ``value`` with every ``{{student_name}}`` replaced (strings, lists, dicts)."""
    return _sub(value, clean_name(name))


def _sub(value: Any, display: str) -> Any:
    if isinstance(value, str):
        return _TOKEN_RE.sub(lambda _m: display, value)
    if isinstance(value, dict):
        return {k: _sub(v, display) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sub(v, display) for v in value]
    return value


def _prepared(week: WeekDoc, name: str | None) -> dict[str, Any]:
    return substitute_name(week.model_dump(mode="json", by_alias=True), name)


# ── Student packet ──────────────────────────────────────────────────────────


# What a headless page says to do when the week gives no instructions (weeks stored before the
# gate asked for them). A comparison grid with no instruction never says to write <, > or =.
_DEFAULT_INSTRUCTIONS = {"comparePairs": "Write <, > or = in each box."}


# T-chart rows: what they always were, and tall enough for a kindergartner's writing.
_ROW_IN, _TALL_ROW_IN = 0.25, 0.5
_SHEET_IN = 10.1  # a Letter sheet less its top and bottom margins


def _lines(text: Any, per_line: int) -> int:
    return -(-len(str(text or "")) // per_line)


def _room_in(data: dict[str, Any], foot: list[dict[str, Any]]) -> float | None:
    """The inches a page has under its head and above the day's attached blocks, estimated from
    their words on the generous side; None when a block isn't words (a ruler, a picture)."""
    if any(b["kind"] not in ("doingCard", "noteBox") for b in foot):
        return None
    head = 1.7 + 0.22 * _lines(data.get("instructions"), 90)  # and half an inch to spare
    return _SHEET_IN - head - sum(0.6 + 0.22 * _lines(b["data"].get("text"), 85) for b in foot)


def _t_chart_row_in(data: dict[str, Any], foot: list[dict[str, Any]]) -> float | None:
    """How tall a T-chart's rows can be without a second sheet, or None to leave them as they
    were. ``foot`` is the day's attached blocks."""
    room = _room_in(data, foot)
    if room is None:
        return None
    columns = data["columns"]
    used = 0.15 + 0.22 * max(_lines(c, 80 // len(columns)) for c in columns)
    if data.get("word_bank"):
        used += 0.35
        line = 0.0
        for word in data["word_bank"]:  # tiles, wrapped at the width of the page
            width = 0.35 + 0.085 * len(word)
            if not line or line + width > 7.3:
                used, line = used + 0.3, 0.0
            line += width
    row = min(_TALL_ROW_IN, (room - used) / data.get("row_count", 8))
    return round(row, 2) if row >= _ROW_IN + 0.02 else None


_WRITE_FRACTION = re.compile(r"\bwrite\b[^.;]*\bfractions?\b", re.I)


def _writes_fractions(data: dict[str, Any], foot: list[dict[str, Any]]) -> bool:
    """Whether a fraction-area page prints blanks: it asks the child to write the fractions, and
    the blanks still leave it on one sheet."""
    room = _room_in(data, foot)
    if room is None or not _WRITE_FRACTION.search(data.get("instructions") or ""):
        return False
    size = float(data.get("size_in", 1.9))
    per_row = max(1, int((7.5 + 0.18) / (size + 0.22)))
    return -(-len(data["grids"]) // per_row) * (size + 0.62) <= room


_ONE_GRADE = re.compile(r"\s*(?:grade\s*)?(k|kindergarten|\d{1,2})\s*", re.I)
# Kinds whose type, drawings and boxes grow with the room the sheet has left.
_GROWS = frozenset(
    {
        "readingWorksheet",
        "matchingWorksheet",
        "wordSortWorksheet",
        "sequencingWorksheet",
        "pictographWorksheet",
        "taskList",
        "causeEffectWorksheet",
        "writingScaffoldWorksheet",
    }
)


def _one_grade(grade_band: str) -> int | None:
    """The grade a week is for, 0 for kindergarten; None for a band of grades ("K-1"), whose
    pages keep the look they were written for."""
    m = _ONE_GRADE.fullmatch(grade_band)
    return None if not m else 0 if m.group(1)[0] in "kK" else int(m.group(1))


def _foot_of(worksheets: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    """The attached blocks that print on page ``n`` of a day's worksheets: those after it, up to
    the next page, and on the day's first page also those before it."""
    before = worksheets[:n]
    out = [] if any(is_page(w["kind"]) for w in before) else list(before)
    for w in worksheets[n + 1 :]:
        if is_page(w["kind"]):
            break
        out.append(w)
    return out


def _foot_px(foot: list[dict[str, Any]]) -> float:
    """The height attached blocks take, with room for the credit line; generous for a block that
    isn't words."""
    words = ("doingCard", "noteBox")
    return 20.0 + sum(
        54 + 22 * _lines(b["data"].get("text"), 85) if b["kind"] in words else 260 for b in foot
    )


def _picture_room_px(data: dict[str, Any], foot: list[dict[str, Any]]) -> float:
    """The height a picture page may fill, in CSS pixels: the sheet less its taller head, its
    instructions and the blocks printed at its foot."""
    head = 158 + 28 * _lines(data.get("instructions") or " ", 74)
    if len(str(data.get("title", ""))) > 52:
        head += 30
    return _SHEET_IN * 96 - head - _foot_px(foot)


def _render_worksheet(
    kind: str, data: dict[str, Any], day: str, ws_id: str, picture: str | None = None
) -> str:
    state = random.getstate()
    random.seed(zlib.crc32(ws_id.encode()))
    try:
        if kind in HEADLESS_PAGE_KINDS:
            # The head (day bar, title, name line, instructions) comes from the packet; the
            # block itself prints only its body. speedMath would print its own title box, so
            # it gets the body-only form too.
            body = {k: v for k, v in data.items() if k not in ("title", "instructions")}
            fragment = _r.render_worksheet_html(kind, body, day)
            if fragment and fragment.strip():
                instructions = data.get("instructions") or _DEFAULT_INSTRUCTIONS.get(kind)
                head = _r.page_head_html(day, data.get("title"), instructions, picture or "")
                fragment = f"{head}\n{fragment}"
        else:
            if picture and is_page(kind):
                data = {**data, "head_picture": picture}
            fragment = _r.render_worksheet_html(kind, data, day)
    finally:
        random.setstate(state)
    if not fragment or not fragment.strip():
        raise RenderError(f"worksheet {ws_id!r} ({kind}) rendered nothing")
    return fragment


def draw_worksheet(kind: str, data: dict[str, Any], day: str, ws_id: str) -> str:
    """One worksheet's page on its own, as a check that it can be drawn."""
    return _render_worksheet(kind, data, day, ws_id)


def packet_sheets(doc: dict[str, Any]) -> list[tuple[str, str, str]]:
    """The printed sheets of a prepared week, as (day, html, label) in order.

    A page kind is one sheet. An attached block (a hands-on card, a note) is not a sheet: it
    prints at the foot of the day's previous page, or of the day's next page when it comes
    first. A day with no page at all prints its blocks together on one sheet with a page head.
    ``label`` names the sheet for people and for repair feedback: its title in quotes, else its
    place in the day ("Monday page 2").
    """
    sheets: list[tuple[str, str, str]] = []
    grade = _one_grade(doc.get("grade_band") or "")
    for day in doc["days"]:
        name = day["day"]
        pages: list[list[str]] = []
        labels: list[str] = []
        waiting: list[str] = []  # blocks that came before the day's first page
        foot = [ws for ws in day["worksheets"] if not is_page(ws["kind"])]
        for n, ws in enumerate(day["worksheets"]):
            data = ws["data"]
            here = _foot_of(day["worksheets"], n)
            if ws["kind"] == "tChartWorksheet":
                data = {**data, "row_height_in": _t_chart_row_in(data, foot)}
            elif ws["kind"] == "fractionArea":
                data = {**data, "write_in": _writes_fractions(data, foot)}
            elif ws["kind"] in PICTURE_KINDS:
                data = {**data, "room_px": _picture_room_px(data, here)}
            elif ws["kind"] in _GROWS and grade is not None:
                data = {**data, "grade": grade, "foot_px": _foot_px(here)}
            picture = ws.get("picture") or doc.get("picture")
            fragment = _render_worksheet(ws["kind"], data, name, ws["id"], picture)
            if is_page(ws["kind"]):
                pages.append([fragment] + [_r.attached_html(b) for b in waiting])
                waiting = []
                title = ws["data"].get("title")
                title = title.strip() if isinstance(title, str) else ""
                labels.append(f"{name} “{title}”" if title else f"{name} page {len(pages)}")
            elif pages:
                pages[-1].append(_r.attached_html(fragment))
            else:
                waiting.append(fragment)
        if waiting:  # no page that day to hold them
            head = _r.page_head_html(name, day.get("title"), None, doc.get("picture") or "")
            pages.append([head] + [_r.attached_html(b) for b in waiting])
            labels.append(f"{name} page {len(pages)}")
        sheets += [
            (name, "\n".join(parts), label) for parts, label in zip(pages, labels, strict=True)
        ]
    return sheets


def packet_pages(doc: dict[str, Any]) -> list[tuple[str, str]]:
    """The printed sheets of a prepared week, as (day, html) pairs in order."""
    return [(day, html) for day, html, _label in packet_sheets(doc)]


def packet_sheet_labels(week: WeekDoc) -> list[str]:
    """What each printed sheet is called, in print order (see ``packet_sheets``)."""
    return [label for _day, _html, label in packet_sheet_days(week)]


def packet_sheet_days(week: WeekDoc) -> list[tuple[str, str, str]]:
    """Each printed sheet as (day, html, label), in print order (see ``packet_sheets``)."""
    return packet_sheets(_prepared(week, None))


# The drawings' licence asks for a credit: one quiet line on the last sheet, one in the guide.
_CREDIT_STYLE = "font-size:7pt;line-height:1.2;color:#777;margin-top:8px"


def render_packet(week: WeekDoc, student_name: str | None = None) -> str:
    doc = _prepared(week, student_name)
    pages = packet_pages(doc)
    if any(art.uses_art(page) for _day, page in pages):
        day, last = pages[-1]
        pages[-1] = (day, f'{last}\n<p style="{_CREDIT_STYLE}">{html.escape(art.CREDIT)}</p>')
    return _r.build_print_packet_html(pages, packet_title=doc["packet_title"])


# ── Parent prep sheet ───────────────────────────────────────────────────────


def gather_list(doc: dict[str, Any]) -> list[dict[str, str]]:
    """One line per thing to gather, saying when it is needed.

    The week-wide list comes first ("all week"), then each day's things in day order. The same
    thing named twice (any case or spacing) is one line: a week-wide thing stays "all week";
    a thing several days need lists those days.
    """
    lines: dict[str, dict[str, Any]] = {}
    for item in doc.get("materials") or []:
        lines.setdefault(_key(item), {"item": item, "days": None})
    for day in doc["days"]:
        for item in day.get("materials") or []:
            line = lines.setdefault(_key(item), {"item": item, "days": []})
            if line["days"] is not None and day["day"] not in line["days"]:
                line["days"].append(day["day"])
    return [
        {"item": v["item"], "days": "all week" if v["days"] is None else ", ".join(v["days"])}
        for v in lines.values()
    ]


def _key(item: str) -> str:
    return " ".join(item.casefold().split())


def render_prep_sheet(week: WeekDoc, student_name: str | None = None) -> str:
    doc = _prepared(week, student_name)
    order = [d["day"] for d in doc["days"]]
    checks = sorted(doc["prep_checks"], key=lambda c: order.index(c["day"]))
    data = {
        "title": f"Parent Prep Sheet: {doc['title']}",
        "instructions": "Run each check, then tick Got it, Shaky or Missed.",
        "checks": checks,
    }
    gather = gather_list(doc)
    if gather:
        data["gather"] = gather
    fragment = _r.render_worksheet_html("prepCheckList", data, "")
    return _r.build_print_packet_html(
        [("", fragment)], packet_title=f"Prep Sheet: {doc['title']}", audience="adult"
    )


# ── Teacher guide ───────────────────────────────────────────────────────────

_ENTITY_RE = re.compile(r"(&#?\w+;)")


def _text(raw: str) -> str:
    """Escape guide text, keeping HTML entities (&rarr;) and **bold** / *italic* markup."""
    parts = _ENTITY_RE.split(raw)
    escaped = "".join(p if i % 2 else html.escape(p, quote=False) for i, p in enumerate(parts))
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    return re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", escaped)


# Ids are slugs the author picks ("mon-1"). Only day-prefixed ones are safe to look for in prose:
# an id such as "push-pull" could just as well be ordinary words.
_DAY_ID_RE = re.compile(r"(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*[-_]")


def _name_pages(value: Any, days: list[dict[str, Any]]) -> Any:
    """Return ``value`` with this week's worksheet ids replaced by what the page is called.

    A page is called by its printed title (or a card's label) in quotes, else by its place in the
    day ("Monday page 3"). An id that isn't in the week is left alone: nothing says what it meant.
    """
    names: dict[str, str] = {}
    patterns = []
    for day in days:
        n = 0
        for ws in day["worksheets"]:
            n += 1 if is_page(ws["kind"]) else 0
            if not _DAY_ID_RE.match(ws["id"]):
                continue
            title = ws["data"].get("title") or ws["data"].get("label")
            title = title.strip() if isinstance(title, str) else ""
            names[ws["id"]] = f"“{title}”" if title else f"{day['day']} page {max(n, 1)}"
            wid = rf"(?<![\w-]){re.escape(ws['id'])}(?![\w-])"
            said = re.escape(title or names[ws["id"]])
            # Swallow a title or kind written next to the id, so the page is named once.
            patterns.append(
                rf"(?<!\w)[\"“]?{said}[\"”]?\s*\({wid}\)"
                rf"|(?:[\"“]{wid}[\"”]|{wid})"
                rf"(?:\s*\((?:{said}|{re.escape(ws['kind'])})\)|:\s*{said}(?=\s*(?:$|[.,;:(])))?"
            )
    if not patterns:
        return value
    page_re = re.compile("|".join(f"({p})" for p in patterns), re.IGNORECASE)
    ordered = list(names.values())

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return page_re.sub(lambda m: ordered[m.lastindex - 1], v)
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    return walk(value)


def _meta_line(pairs: list[list[str]]) -> str:
    out = ""
    for i, (label, value) in enumerate(pairs):
        if i:
            out += " &nbsp;|&nbsp;" + ("\n  " if i % 2 == 0 else " ")
        out += f"<strong>{_text(label)}:</strong> {_text(value)}"
    return f"  <p>{out}</p>"


def _quoted(raw: str) -> str:
    """A line the parent reads aloud. Bare words get quotation marks; a line that already has
    them ("Before the sort: “Act it out.”") is printed as written."""
    if any(q in raw for q in _QUOTES):
        return _text(raw)
    return f"“{_text(raw)}”"


def _gather_line(label: str, items: list[str]) -> str:
    return f'  <p class="gather"><strong>{label}:</strong> {", ".join(map(_text, items))}</p>'


def _picture_key(day: dict[str, Any], cls: str) -> list[str]:
    """The answers code worked out for the day's picture pages. They print beside the author's
    own answers because they come from the page's data, so they always match the page."""
    out = []
    for ws in day["worksheets"]:
        settled = computed_answers(ws["kind"], ws["data"])
        if not settled:
            continue
        asked = {r.ref: r.prompt for r in item_refs(ws["kind"], ws["data"])}
        said = []
        for ref, answer in settled.items():
            ask = asked[ref]
            said.append(f"{_text(ask)}{'' if ask[-1:] in '?.!:' else ':'} {_text(answer)}")
        end = [a if a.endswith((".", "!", "?")) else f"{a}." for a in said]
        title = _text(str(ws["data"].get("title", "")))
        out.append(f"    <p><strong>{title}:</strong> {' '.join(end)}</p>")
    if not out:
        return []
    box = "answer-box" + (f" {cls}" if cls else "")
    return ["  <h3>Answers for the picture pages</h3>", f'  <div class="{box}">', *out, "  </div>"]


def render_teacher_guide(week: WeekDoc, student_name: str | None = None) -> str:
    doc = _prepared(week, student_name)
    g = _name_pages(doc["teacher_guide"], doc["days"])
    materials = {d["day"]: d.get("materials") or [] for d in doc["days"]}
    sheets = {d["day"]: d for d in doc["days"]}
    says = False
    pages: list[list[str]] = []
    for i, day in enumerate(g["days"]):
        if i == 0 or day["page_break_before"]:
            pages.append([])
        cls = _DAY_CLASS.get(day["day"], "")
        h2_cls = f' class="{cls}"' if cls else ""
        lines = [f"  <h2{h2_cls}>{_text(day['day'])} — {_text(day['title'])}</h2>"]
        if materials.get(day["day"]):
            lines.append(_gather_line("Gather", materials[day["day"]]))
        for block in day["blocks"]:
            if block["heading"] is not None:
                lines.append(f"  <h3>{_text(block['heading'])}</h3>")
                continue
            div_cls = block["style"]
            if div_cls == "answer":
                div_cls = "answer-box" + (f" {cls}" if cls else "")
            lines.append(f'  <div class="{div_cls}">')
            if div_cls == "say":
                says = True
                lines += [f"    <p>{_quoted(p)}</p>" for p in block["paragraphs"]]
            else:
                lines += [f"    <p>{_text(p)}</p>" for p in block["paragraphs"]]
            lines.append("  </div>")
        if day["day"] in sheets:
            lines += _picture_key(sheets[day["day"]], cls)
        pages[-1].append("\n".join(lines))

    head = [f"  <h1>{_text(g['title'])}</h1>"]
    if g["meta"]:
        head.append(_meta_line(g["meta"]))
    if g["arc"]:
        head.append(f"  <p><strong>How the week builds:</strong> {_text(g['arc'])}</p>")
    if doc.get("materials"):
        head.append(_gather_line("Gather for the week", doc["materials"]))
    pages[0].insert(0, "\n".join(head))

    summary = g["summary"]
    if summary:  # its heading takes the last day's colour
        last_cls = _DAY_CLASS.get(g["days"][-1]["day"], "")
        h2_cls = f' class="{last_cls}"' if last_cls else ""
        items = "\n".join(f"    <li>{_text(it)}</li>" for it in summary["items"])
        parts = [
            '  <hr style="margin: 18px 0; border-color: #ccc;">',
            f"  <h2{h2_cls}>{_text(summary['heading'])}</h2>",
            f"  <p>{_text(summary['intro'])}</p>",
            f'  <ol style="padding-left: 20px; font-size: 10pt; line-height: 2;">\n{items}\n  </ol>',
        ]
        if summary["closing"]:
            parts.append(f'  <p style="margin-top: 10px;">{_text(summary["closing"])}</p>')
        pages[-1].append("\n".join(parts))

    if any(art.uses_art(page) for _day, page in packet_pages(doc)):
        pages[-1].append(f'  <p style="{_CREDIT_STYLE}">{html.escape(art.CREDIT)}</p>')

    body = "\n\n".join('<div class="page">\n' + "\n\n".join(page) + "\n</div>" for page in pages)
    title = _text(g["html_title"] or g["title"])
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n  <meta charset="UTF-8">\n'
        f"  <title>{title}</title>\n  <style>\n{_GUIDE_CSS}{_SAY_CSS if says else ''}  </style>\n"
        "</head>\n<body>\n\n"
        f"{body}\n\n</body>\n</html>"
    )
