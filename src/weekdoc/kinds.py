"""Hosted-kind registry: which worksheet kinds a hosted week may use (M2.2a).

Each registered kind has a typed data model (the renderer's exact field names) and an
enumerator that lists the addressable items on the page (questions, blanks, slots), so
answer keys and gates can refer to ``item_ref`` strings instead of guessing at positions.

A kind with no enumerator must carry a documented ``waiver`` saying why (for example a
narration block that asks nothing). The meta-test in tests/test_weekdoc_kinds.py fails if a
kind has neither.

Item refs are dotted paths into the worksheet's ``data`` (``questions.0``, ``pairs.2.effect``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Callable

from pydantic import BaseModel, ConfigDict, StringConstraints


class UnknownKindError(ValueError):
    """Raised for a worksheet kind that is not in HOSTED_KINDS. Never silently skipped."""


@dataclass(frozen=True)
class ItemRef:
    """One addressable item on a worksheet."""

    ref: str  # dotted path into data, e.g. "questions.0"
    prompt: str  # what is being asked, for gates and answer-key display


Enumerator = Callable[[BaseModel], list[ItemRef]]


class KindData(BaseModel):
    """Base for typed worksheet data: strict, so a misspelled field fails loudly."""

    model_config = ConfigDict(extra="forbid")


_HeadText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class PageHead(KindData):
    """Title and instructions for a page whose renderer prints no head of its own.

    Optional so weeks stored before these fields existed still validate; the authoring gate
    requires both on a new week (``authoring.gate``), and ``render_packet`` prints them in the
    standard page head (day bar, title, name and date, instructions).
    """

    title: _HeadText | None = None
    instructions: _HeadText | None = None


# How a kind prints in a packet (``weekdoc.render.render_packet``).
#
# ATTACHED_KINDS are small blocks, not pages: each prints at the foot of the day's previous page
# (or above the day's first page when it comes first), so a card never sits alone on a sheet.
# HEADLESS_PAGE_KINDS print on their own sheet, but their renderer has no head of its own, so the
# packet adds the standard one. Every other kind is a page that prints its own head.
ATTACHED_KINDS = frozenset(
    {"doingCard", "noteBox", "storyPanel", "heartBar", "colorKey", "logoBadge", "calibrationRuler"}
)
HEADLESS_PAGE_KINDS = frozenset(
    {
        "taskList",
        "richText",
        "cutCards",
        "colorTask",
        "fractionStrips",
        "fractionCircles",
        "fractionArea",
        "fractionNumberLine",
        "speedMath",
        "comparePairs",
    }
)


def is_page(kind: str) -> bool:
    """True for a kind that prints as a sheet of its own (everything not attached)."""
    return kind not in ATTACHED_KINDS


@dataclass(frozen=True)
class HostedKind:
    kind: str
    model: type[KindData]
    enumerate: Enumerator | None = None
    waiver: str | None = None

    def __post_init__(self) -> None:
        if (self.enumerate is None) == (self.waiver is None):
            raise ValueError(f"{self.kind}: provide exactly one of enumerate or waiver")


HOSTED_KINDS: dict[str, HostedKind] = {}


def register(
    kind: str,
    model: type[KindData],
    enumerate: Enumerator | None = None,  # noqa: A002 - mirrors the dataclass field
    waiver: str | None = None,
) -> HostedKind:
    if kind in HOSTED_KINDS:
        raise ValueError(f"kind {kind!r} is already registered")
    entry = HostedKind(kind, model, enumerate, waiver)
    HOSTED_KINDS[kind] = entry
    return entry


def get_kind(kind: str) -> HostedKind:
    try:
        return HOSTED_KINDS[kind]
    except KeyError:
        known = ", ".join(sorted(HOSTED_KINDS))
        raise UnknownKindError(f"unknown worksheet kind {kind!r}; hosted kinds: {known}") from None


def parse_data(kind: str, data: dict[str, Any]) -> BaseModel:
    """Validate ``data`` against the kind's model (raises UnknownKindError / ValidationError)."""
    return get_kind(kind).model.model_validate(data)


def item_refs(kind: str, data: dict[str, Any]) -> list[ItemRef]:
    """List the addressable items for a worksheet. Unknown kinds raise."""
    entry = get_kind(kind)
    parsed = entry.model.model_validate(data)  # typing is enforced even for waived kinds
    return [] if entry.enumerate is None else entry.enumerate(parsed)


# ── Narration blocks ────────────────────────────────────────────────────────


class StoryPanelData(KindData):
    who: str = ""
    text: str


register(
    "storyPanel",
    StoryPanelData,
    waiver="Narrator beat; it asks nothing and has no answer slot.",
)
