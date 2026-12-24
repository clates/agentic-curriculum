"""Sentence-sized fact repair: the writer replaces only the sentences that failed.

The writer (the ``author`` task's model) gets each failing sentence with its page, why it failed
and what the sources say, and the other places in the week that state the same thing, because a
fact in a reading usually comes back in a question, an answer key and the guide. It returns
replacements for exact pieces of text, field by field; code applies them. Nothing else in the
week can change.
"""

from __future__ import annotations

import copy
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from llm import LLMClient
from llm.ledger import UsageContext
from llm.structured import parse_structured, structured_request
from weekdoc import WeekDoc

from .bank import FactBank
from .checks import CONTRADICTED, SentenceResult, all_text, page_context, Sentence, week_about
from .text import content_stems

RELATED = 8  # other places shown per failing sentence
MAX_FIELD = 1500


class Edit(BaseModel):
    where: str = Field(description="JSON pointer of the text field, as given.")
    old: str = Field(min_length=1, description="The exact text to replace, copied from the field.")
    new: str = Field(description="Its replacement; empty to remove it.")


class Edits(BaseModel):
    edits: list[Edit] = Field(max_length=200)


@dataclass
class Applied:
    """What a round changed: one entry per edit, applied or refused with why."""

    done: list[dict[str, str]] = field(default_factory=list)  # {where, before, after}
    refused: list[dict[str, str]] = field(default_factory=list)  # {where, before, after, why}


REPAIR_TASK = """You wrote a homeschool week for a child. A fact check against trusted sources found sentences to fix. Fix each one, and every other place that repeats the same wrong idea, by replacing only the words that need it.

THE WEEK: {about}

{problems}

SOURCED FACTS you may use:
{facts}

RULES
- Reply with ONE JSON object: {{"edits": [{{"where": the field's pointer as given above, "old": the exact text to replace, copied character for character from that field, "new": the replacement}}]}}.
- "old" is one or more whole sentences, or the whole field when it is a short label or answer. Keep everything else in the field as it is.
- "FALSE" sentences must become true. Say what the evidence says, in the same voice, tense and reading level and at about the same length. State no real-world fact, number or cause that is not in the evidence or the sourced facts.
- "NO SOURCE" sentences make a checkable claim nothing backs. Replace the claim with a sourced fact that does the same job on the page, or say it without the unsourced number, cause or claim.
- Under each sentence, OTHER PLACES lists text elsewhere in the week that may say the same thing. Change those that repeat the wrong idea, and any question, answer, word bank or guide note that no longer matches your fix. Leave the rest alone.
- Never leave a question whose answer is no longer on its page, and never change the arithmetic, the story or the layout of a page."""


def related_places(doc: dict[str, Any], failing: SentenceResult) -> list[tuple[str, str]]:
    """The fields elsewhere that share the most telling words with a failing sentence, short
    ones (an answer, a word-bank entry) included."""
    fields = all_text(doc)
    stems = [content_stems(t) for _, t in fields]
    seen = Counter(w for st in stems for w in st)
    want = content_stems(failing.sentence)
    weight = {w: math.log(1 + len(fields) / seen[w]) for w in want if w in seen}
    scored = []
    for i, st in enumerate(stems):
        shared = want & st
        if fields[i][0] == failing.where or not shared:
            continue
        # A long field shares a word by chance; a short one that is all shared words does not.
        close = len(shared) >= 2 or len(shared) == len(st)
        if close:
            scored.append((-sum(weight[w] for w in shared), i))
    return [fields[i] for _, i in sorted(scored)[:RELATED]]


def repair_messages(
    doc: dict[str, Any], failing: list[SentenceResult], bank: FactBank
) -> list[dict[str, Any]]:
    blocks, wanted = [], set()
    for n, r in enumerate(failing, 1):
        tag = "FALSE" if r.result == CONTRADICTED else "NO SOURCE"
        s = Sentence(r.where, r.sentence, r.label)
        lines = [
            f'{n}. {tag}: "{r.sentence}"',
            f"   where: {r.where} ({r.label})",
            f"   on its page: {page_context(doc, s, 400, 200)}",
            f"   why: {r.reason}",
        ]
        if r.evidence:
            lines.append(f"   evidence: {r.evidence[:MAX_FIELD]}")
        others = related_places(doc, r)
        if others:
            lines.append("   OTHER PLACES:")
            lines += [
                f"   - {p}: {json.dumps(t[:MAX_FIELD], ensure_ascii=False)}" for p, t in others
            ]
        blocks.append("\n".join(lines))
        wanted |= content_stems(f"{r.sentence} {r.reason}")
    ranked = sorted(bank.verified(), key=lambda f: -len(wanted & content_stems(f.statement)))
    facts = "\n".join(f"- {f.statement}" for f in ranked[:25])
    text = REPAIR_TASK.format(
        about=week_about(doc), problems="\n\n".join(blocks), facts=facts or "(none)"
    )
    return [{"role": "user", "content": text}]


def ask_edits(
    client: LLMClient, usage: UsageContext, messages: list[dict[str, Any]]
) -> tuple[list[Edit], str | None]:
    """One call to the writer. An unusable reply is no edits and why, never an exception."""
    msgs, fmt = structured_request("author", messages, Edits, client)
    comp = client.complete(
        "repair",
        msgs,
        config_task="author",
        response_format=fmt,
        usage=usage,
        max_tokens=client.config("author").max_tokens,
    )
    parsed, why = parse_structured(comp.text, Edits)
    return (parsed.edits if parsed else []), why


def _set(doc: dict[str, Any], pointer: str, change) -> None:
    keys = [k.replace("~1", "/").replace("~0", "~") for k in pointer.lstrip("/").split("/")]
    cur: Any = doc
    for k in keys[:-1]:
        cur = cur[int(k)] if isinstance(cur, list) else cur[k]
    last = int(keys[-1]) if isinstance(cur, list) else keys[-1]
    cur[last] = change(cur[last])


def apply_edits(week: WeekDoc, edits: list[Edit]) -> tuple[WeekDoc, Applied]:
    """Each edit on its own: one that names no printed field, quotes text that is not there,
    empties a field or makes the week invalid is refused, and the others still count."""
    doc = week.model_dump(mode="json")
    out = Applied()
    for e in edits:
        fields = dict(all_text(doc))
        entry = {"where": e.where, "before": e.old, "after": e.new}
        text = fields.get(e.where)
        if text is None:
            out.refused.append({**entry, "why": "not a text field of the week"})
            continue
        if e.old not in text:
            out.refused.append({**entry, "why": "the old text is not in that field"})
            continue
        if e.old == e.new:
            continue
        new = text.replace(e.old, e.new)
        if not e.new:
            new = re.sub(r"[ \t]{2,}", " ", new).strip()
        if not new.strip():
            out.refused.append({**entry, "why": "it would leave the field empty"})
            continue
        trial = copy.deepcopy(doc)
        _set(trial, e.where, lambda _old, new=new: new)
        try:
            WeekDoc.model_validate(trial)
        except ValidationError as exc:
            out.refused.append({**entry, "why": exc.errors()[0]["msg"]})
            continue
        doc = trial
        out.done.append(entry)
    return WeekDoc.model_validate(doc), out
