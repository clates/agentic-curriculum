"""Page review of a finished week: how its printed pages look, from pictures of them.

The gate and the page check prove a week is complete and fits on paper. Neither can tell that a
pictograph draws cardinals as blue birds. A second model looks at each printed sheet, one call
per day, against a fixed checklist (labels that point at nothing, pictures that contradict the
words, nowhere to write an answer, a mostly empty sheet, a task a child this age can't do alone).
It needs Chromium for the pictures (``page_check.chromium_screenshotter``) and a model that reads
images. Whether the words are true is the fact audit's job (``audit.py``).

Findings are flags, not blocks: they go on the run record's warnings, which the admin review
screen shows, and the week is saved as written. A reviewer model raises some false alarms, so
nothing here sends a week back. A review that fails (provider error, budget) is recorded and
never fails the week. ``AUTHOR_REVIEW``: "flag" (default) or "off". The model is the "review"
task in ``llm/models.json``.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Annotated, Any, Callable, Literal

from pydantic import BaseModel, Field, StringConstraints


from llm import LLMClient
from llm.errors import LLMError
from llm.ledger import UsageContext
from llm.structured import generate_structured
from weekdoc import WeekDoc
from weekdoc.render import packet_sheet_labels

REVIEW_TASK = "review"
REVIEW_MODES = ("flag", "off")
MAX_FLAGS = 25

Quote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class PageFinding(BaseModel):
    sheet: Quote  # the sheet's name as given
    problem: Quote
    severity: Literal["blocks the child", "worth a look"]


class PageReview(BaseModel):
    findings: list[PageFinding] = Field(max_length=20)


PAGES_SYSTEM = (
    "You look at printed worksheet pages for a {grade} child the way a careful parent would "
    "before printing them. Report only real problems a parent would want fixed."
)

PAGES_TASK = """These are the printed sheets for {day}, in order: {names}. For each sheet, check:
1. Does every number, arrow or label point at something on the page?
2. Does any picture, symbol or colour contradict the words (a cardinal drawn as a blue bird)?
3. Is there a place to write or mark every answer the page asks for?
4. Is the sheet mostly empty paper?
5. Can a {grade} child do it with what is printed (and the day's materials), without a missing piece?
6. Is anything cut off, overlapping or unreadable?
Name the sheet exactly as given. Return {{"findings": []}} when the sheets are fine.

The day's data, for what each page means to ask:
{data}"""


@dataclass
class ReviewOutcome:
    status: str  # "ran", "partial", "off", "failed"
    flags: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    cost_usd: float = 0.0


def _image_part(png: bytes) -> dict[str, Any]:
    url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    return {"type": "image_url", "image_url": {"url": url}}


def _pages_messages(
    day: str, names: list[str], pngs: list[bytes], day_data: dict[str, Any], grade: str
) -> list[dict[str, Any]]:
    text = PAGES_TASK.format(
        day=day,
        names="; ".join(names),
        grade=grade,
        data=json.dumps(day_data, ensure_ascii=False),
    )
    return [
        {"role": "system", "content": PAGES_SYSTEM.format(grade=grade)},
        {"role": "user", "content": [{"type": "text", "text": text}, *map(_image_part, pngs)]},
    ]


def review_mode(value: str | None) -> str:
    mode = (value or "flag").strip().lower()
    if mode == "facts":  # the old text-only review: the fact audit does that now
        return "off"
    return mode if mode in REVIEW_MODES else "flag"


def review_week(
    week: WeekDoc,
    *,
    grade: str,
    client: LLMClient,
    usage: UsageContext,
    screenshotter: Callable[[str], list[bytes]] | None = None,
) -> ReviewOutcome:
    """Review the printed pages. Never raises for model or provider failures."""
    out = ReviewOutcome("ran")
    calls = 0
    if screenshotter is None:
        return ReviewOutcome("failed", errors=["page review: no browser for page pictures"])
    try:
        from weekdoc.render import render_packet

        labels = packet_sheet_labels(week)
        pngs = screenshotter(render_packet(week, None))
        if len(pngs) != len(labels):
            raise RuntimeError(f"{len(pngs)} pictures for {len(labels)} sheets")
        dump = week.model_dump(mode="json", by_alias=True)
        for day in dump["days"]:
            idx = [i for i, lab in enumerate(labels) if lab.startswith(day["day"] + " ")]
            if not idx:
                continue
            res = generate_structured(
                REVIEW_TASK,
                _pages_messages(
                    day["day"],
                    [labels[i] for i in idx],
                    [pngs[i] for i in idx],
                    {"title": day["title"], "worksheets": day["worksheets"]},
                    grade,
                ),
                PageReview,
                client=client,
                max_repairs=1,
                usage=usage,
            )
            calls += 1
            out.cost_usd += sum(c.usage.cost_usd or 0.0 for c in res.completions)
            out.flags += [
                f"Page review ({f.severity}): {f.sheet}: {f.problem}" for f in res.parsed.findings
            ]
    except (LLMError, RuntimeError) as exc:
        out.errors.append(f"page review: {type(exc).__name__}: {exc}")
        out.status = "partial" if calls else "failed"
    out.flags = out.flags[:MAX_FLAGS]
    out.cost_usd = round(out.cost_usd, 6)
    return out
