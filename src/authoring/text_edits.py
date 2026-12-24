"""Sentence-sized edits to a written week: find the text, find what says the same, change only it.

A model proposes replacements for exact pieces of text, field by field; code applies them, each on
its own, so nothing else in the week can change. Every place is a JSON pointer into the week.
"""

from __future__ import annotations

import copy
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from weekdoc import WeekDoc

RELATED = 12  # other places shown per statement

# Keys whose strings are machinery (ids, layout, pictures), not words to edit.
SKIP_KEYS = {
    "id", "kind", "item_ref", "standard_id", "standards", "day", "style", "type", "image",
    "image_url", "icon", "svg", "color", "colour", "font", "layout", "schema_version",
    "html_title", "grade_band",
}  # fmt: skip

_PLAIN = str.maketrans(
    {
        **dict.fromkeys("\u2018\u2019\u201a\u201b\u2032", "'"),
        **dict.fromkeys("\u201c\u201d\u201e\u2033", '"'),
        **dict.fromkeys("\u2013\u2014\u2212", "-"),
    }
)
_COMMON = set(
    """a about after all also an and any are as at be because been but by can could did do does down
    each every for from get gets go goes had has have he her here him his how i if in into is it its
    just like long look looks make makes many may me more most much my no not now of off on one only
    or other our out over she so some such than that the their them then there these they thing this
    those through to too two up us use used uses very was we were what when where which while who
    why will with would you your""".split()
)


def normalise(text: str) -> str:
    """Casefolded, quotes and dashes made plain, whitespace collapsed: for comparing text."""
    text = unicodedata.normalize("NFKC", text or "").translate(_PLAIN)
    return re.sub(r"\s+", " ", text).strip().casefold()


def quote_key(quote: str) -> str:
    return normalise(quote).strip(" .\"'")


_ABBREV = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|St|vs|e\.g|i\.e|etc|approx|ca|Fig|No)\.$", re.I)
_SPLIT = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"'”’)\]]))\s+(?=[\"'“‘(\[]?[A-Z0-9{])|\n+")


def sentences(text: str) -> list[str]:
    """Split prose into sentences (a line break also ends one), each with its own text."""
    out: list[str] = []
    for part in filter(None, map(str.strip, _SPLIT.split(text or ""))):
        if out and _ABBREV.search(out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out


def _stem(word: str) -> str:
    word = word.removesuffix("'s")
    for end in ("ies", "es", "s"):
        if word.endswith(end) and len(word) > len(end) + 2:
            return word[: -len(end)] + ("y" if end == "ies" else "")
    return word


def content_stems(text: str) -> frozenset[str]:
    """The stems of a text's meaningful words, for finding text about the same thing."""
    words = re.findall(r"[a-z0-9']+", normalise(text))
    return frozenset(_stem(w) for w in words if w not in _COMMON and len(w) > 1)


def _escape(key: str) -> str:
    return key.replace("~", "~0").replace("/", "~1")


def text_fields(doc: dict[str, Any]) -> list[tuple[str, str]]:
    """(JSON pointer, text) of every string of the week that can be edited, in order."""
    out: list[tuple[str, str]] = []

    def walk(x: Any, ptr: str) -> None:
        if isinstance(x, str):
            if x.strip():
                out.append((ptr, x))
        elif isinstance(x, dict):
            for k, v in x.items():
                if k not in SKIP_KEYS:
                    walk(v, f"{ptr}/{_escape(k)}")
        elif isinstance(x, (list, tuple)):
            for i, v in enumerate(x):
                walk(v, f"{ptr}/{i}")

    walk(doc, "")
    return out


def label(doc: dict[str, Any], ptr: str) -> str:
    """Where a pointer is, in words: "Tuesday · Pip Breathes", "teacher guide, Tuesday"."""
    m = re.match(r"/days/(\d+)(?:/worksheets/(\d+)(/answers)?)?", ptr)
    if m:
        day = doc["days"][int(m.group(1))]
        if m.group(2) is None:
            return f"{day['day']}"
        ws = day["worksheets"][int(m.group(2))]
        title = (ws.get("data") or {}).get("title") or ws.get("kind")
        return f"{day['day']} · {title}" + (" (answer key)" if m.group(3) else "")
    m = re.match(r"/teacher_guide/days/(\d+)", ptr)
    if m:
        return f"teacher guide, {doc['teacher_guide']['days'][int(m.group(1))]['day']}"
    m = re.match(r"/prep_checks/(\d+)", ptr)
    if m:
        return f"prep check, {doc['prep_checks'][int(m.group(1))]['day']}"
    return ptr.split("/")[1].replace("_", " ")


_PROSE_MARKS = re.compile(
    r"[!?\"()\[\]…*]|[.,;:](?!\d)|(?<=\w)-(?=[a-z])|-(?![\w|])"  # not "7.5", "3:30", "-5", "||||"
)


def bare(text: str) -> str:
    """``normalise`` without the punctuation of prose, so that only a change of words, numbers or
    symbols that mean something ("$", "/", tally marks) is a change."""
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", normalise(text)).replace("'", "")
    return " ".join(_PROSE_MARKS.sub(" ", text).split())


def has_quote(text: str, quote: str) -> bool:
    """Whether ``text`` holds the words of ``quote``, whole: "7" is not in "17" or "7.5"."""
    want = bare(quote)
    return bool(want) and bool(
        re.search(
            rf"(?<![\w|])(?<!\d[.,:/]){re.escape(want)}(?![\w|]|[.,:/]\d)",
            bare(text),
        )
    )


def places_quoting(doc: dict[str, Any], quote: str) -> list[tuple[str, str]]:
    """The fields that hold ``quote``."""
    return [(p, t) for p, t in text_fields(doc) if has_quote(t, quote)]


def related_places(
    doc: dict[str, Any], quote: str, skip: set[str], about: str = "", limit: int = RELATED
) -> list[tuple[str, str]]:
    """The fields elsewhere where the same thing is likely to be said again, short ones (an
    answer, a word-bank entry) included: those that share the most telling words with ``quote``.
    Words of ``about`` (why the quote is wrong) count half, and find the same claim in other
    words, as long as the field shares a word with the quote."""
    fields = text_fields(doc)
    stems = [content_stems(t) for _, t in fields]
    seen = Counter(w for st in stems for w in st)
    want = content_stems(quote)
    weigh = {w: 0.5 for w in content_stems(about)} | {w: 1.0 for w in want}
    weight = {w: k * math.log(1 + len(fields) / seen[w]) for w, k in weigh.items() if w in seen}
    scored = []
    for i, st in enumerate(stems):
        said, shared = want & st, weight.keys() & st
        if fields[i][0] in skip or not said:
            continue
        # A long field shares a word by chance; a short one that is all shared words does not.
        if len(shared) >= 2 or len(said) in (len(st), len(want)):
            scored.append((-sum(weight[w] for w in shared), i))
    return [fields[i] for _, i in sorted(scored)[:limit]]


@dataclass
class Applied:
    """What a round changed: one entry per edit, applied or refused with why."""

    done: list[dict[str, Any]] = field(default_factory=list)  # {finding, where, before, after}
    refused: list[dict[str, Any]] = field(default_factory=list)  # the same, and why


def _set(doc: dict[str, Any], pointer: str, value: str) -> None:
    keys = [k.replace("~1", "/").replace("~0", "~") for k in pointer.lstrip("/").split("/")]
    cur: Any = doc
    for k in keys[:-1]:
        cur = cur[int(k)] if isinstance(cur, list) else cur[k]
    cur[int(keys[-1]) if isinstance(cur, list) else keys[-1]] = value


def apply_edits(week: WeekDoc, edits: list[Any]) -> tuple[WeekDoc, Applied]:
    """Each edit (``finding``, ``where``, ``old``, ``new``) on its own: one that names no text
    field, quotes text that is not there or is there twice, empties a field, changes an
    answer that code works out, or makes the week invalid is refused, and the others still count."""
    doc = week.model_dump(mode="json")
    out = Applied()
    for e in edits:
        entry = {"finding": e.finding, "where": e.where, "before": e.old, "after": e.new}
        text = dict(text_fields(doc)).get(e.where)
        if e.old == e.new:
            continue
        if text is None:
            out.refused.append({**entry, "why": "that is not a text field of the week"})
            continue
        if text.count(e.old) != 1:
            why = "is not in that field" if e.old not in text else "is in that field twice"
            out.refused.append({**entry, "why": f"the old text {why}"})
            continue
        new = text.replace(e.old, e.new)
        if not e.new:
            new = re.sub(r"[ \t]{2,}", " ", new).strip()
        if not new.strip():
            out.refused.append({**entry, "why": "it would leave the field empty"})
            continue
        trial = copy.deepcopy(doc)
        _set(trial, e.where, new)
        try:
            kept = WeekDoc.model_validate(trial).model_dump(mode="json")
        except ValidationError as exc:
            out.refused.append({**entry, "why": exc.errors()[0]["msg"]})
            continue
        if (dict(text_fields(kept)).get(e.where) or "").strip() != new.strip():
            why = "code works this answer out from the page's data; change the data instead"
            out.refused.append({**entry, "why": why})
            continue
        doc = kept
        out.done.append(entry)
    return WeekDoc.model_validate(doc), out
