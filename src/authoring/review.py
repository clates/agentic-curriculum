"""Second-model review of a finished week: its facts, and how its printed pages look.

The gate and the page check prove a week is complete and fits on paper. Neither can tell that
gills don't take air out of water, that a cup of lemonade costs $0.50 on Wednesday and $2 on
Thursday, or that a pictograph draws cardinals as blue birds. A second model reads for those.

Two reviews, each one call per day or week, run after the week passes every check:

* **facts** (text only): every false, inconsistent or impossible statement, wrong answer-key
  entry, or reading passage that gives away its own answers, read against the plan's
  ``story_facts`` and ``watch_facts``.
* **pages** (pictures): each printed sheet as an image, against a fixed checklist (labels that
  point at nothing, pictures that contradict the words, nowhere to write an answer, a mostly
  empty sheet, a task a child this age can't do alone). Needs Chromium for the pictures
  (``page_check.chromium_screenshotter``) and a model that reads images.

Findings are flags, not blocks: they go on the run record's warnings, which the admin review
screen shows, and the week is saved as written. A reviewer model raises some false alarms, so
nothing here sends a week back. A review that fails (provider error, budget) is recorded and
never fails the week. ``AUTHOR_REVIEW``: "flag" (default) runs both reviews; "facts" runs only
the text review; "off" runs neither. The model is the "review" task in ``llm/models.json``.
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

from .plan import WeekPlan

REVIEW_TASK = "review"
REVIEW_MODES = ("flag", "facts", "off")
MAX_FLAGS = 25

Quote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class FactFinding(BaseModel):
    where: Quote  # day and page title, or "guide Monday", "prep check chk-3"
    says: Quote  # the words, quoted exactly
    problem: Quote
    fix: Quote
    severity: Literal["wrong", "doubtful"]


class FactReview(BaseModel):
    findings: list[FactFinding] = Field(max_length=30)


class PageFinding(BaseModel):
    sheet: Quote  # the sheet's name as given
    problem: Quote
    severity: Literal["blocks the child", "worth a look"]


class PageReview(BaseModel):
    findings: list[PageFinding] = Field(max_length=20)


FACTS_SYSTEM = (
    "You check a printable homeschool week for a {grade} child. You find mistakes; you never "
    "rewrite the week. Report only what you are confident about, and mark anything you are "
    "unsure of as doubtful."
)

FACTS_TASK = """Read the week below (JSON) and list every:
1. statement in a child's page, answer key, prep check or the teacher guide that is false, or misleading for a child of this age;
2. number, price, name, time or place that differs between two places in the week;
3. event that is impossible in the story's own world (someone sees the Moon's phases while standing on the Moon);
4. answer-key entry that does not answer its question;
5. reading passage that states the answer to a question asking the child to find, infer or explain it.
Ignore style, reading level and layout. Quote the words exactly in "says". Say where by day and page title (or "guide Monday", "prep check chk-3"). Return {{"findings": []}} when nothing is wrong.

Facts the plan pinned; every page must use these values:
{story_facts}

Statements children's sources often get wrong about this topic; the week must not say the wrong one:
{watch_facts}

WEEK:
{week}"""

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


def _facts_messages(week: WeekDoc, plan: WeekPlan | None, grade: str) -> list[dict[str, Any]]:
    pinned = plan.story_facts if plan else []
    watch = plan.watch_facts if plan else []
    body = FACTS_TASK.format(
        story_facts="\n".join(f"- {f.fact}: {f.value}" for f in pinned) or "- (none)",
        watch_facts="\n".join(f"- wrong: {f.wrong} / right: {f.right}" for f in watch)
        or "- (none)",
        week=json.dumps(week.model_dump(mode="json", by_alias=True), ensure_ascii=False),
    )
    return [
        {"role": "system", "content": FACTS_SYSTEM.format(grade=grade)},
        {"role": "user", "content": body},
    ]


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
    return mode if mode in REVIEW_MODES else "flag"


def review_week(
    week: WeekDoc,
    plan: WeekPlan | None,
    *,
    grade: str,
    client: LLMClient,
    usage: UsageContext,
    mode: str = "flag",
    screenshotter: Callable[[str], list[bytes]] | None = None,
) -> ReviewOutcome:
    """Run the reviews ``mode`` asks for. Never raises for model or provider failures."""
    if mode == "off":
        return ReviewOutcome("off")
    out = ReviewOutcome("ran")
    calls = 0

    def ask(messages: list[dict[str, Any]], model_cls: type[BaseModel]) -> Any:
        nonlocal calls
        res = generate_structured(
            REVIEW_TASK, messages, model_cls, client=client, max_repairs=1, usage=usage
        )
        calls += 1
        out.cost_usd += sum(c.usage.cost_usd or 0.0 for c in res.completions)
        return res.parsed

    try:
        facts = ask(_facts_messages(week, plan, grade), FactReview)
        out.flags += [
            f"Review ({f.severity}): {f.where}: “{f.says}” {f.problem} Fix: {f.fix}"
            for f in facts.findings
        ]
    except LLMError as exc:
        out.errors.append(f"fact review: {type(exc).__name__}: {exc}")

    if mode == "flag":
        if screenshotter is None:
            out.errors.append("page review: no browser for page pictures")
        else:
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
                    found = ask(
                        _pages_messages(
                            day["day"],
                            [labels[i] for i in idx],
                            [pngs[i] for i in idx],
                            {"title": day["title"], "worksheets": day["worksheets"]},
                            grade,
                        ),
                        PageReview,
                    )
                    out.flags += [
                        f"Page review ({f.severity}): {f.sheet}: {f.problem}"
                        for f in found.findings
                    ]
            except (LLMError, RuntimeError) as exc:
                out.errors.append(f"page review: {type(exc).__name__}: {exc}")

    if out.errors:
        out.status = "partial" if calls else "failed"
    out.flags = out.flags[:MAX_FLAGS]
    out.cost_usd = round(out.cost_usd, 6)
    return out
