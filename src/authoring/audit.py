"""Fact audit of a finished week: one strong model reads it, and false statements go back.

The gate proves a week is complete and fits on paper. It cannot tell that a footprint is a trace
fossil. Here a model that did not write the week (the ``audit`` task) reads its text once it has
passed the gate and the page check, and lists what is false, misleading or inconsistent. It gets
the week's text and the grade, nothing else.

``AUTHOR_AUDIT``: "repair" (default), "flag" (list only) or "off". In "repair":

1. Findings that are ``false`` at any confidence, or ``misleading`` or ``inconsistent`` with high
   confidence, go to the writer with every other place that seems to say the same thing. It
   returns replacement text for exact fields, or keeps a statement and says why.
2. The changed week must pass the gate and the page check. A day an edit broke gets the day-scoped
   repair; when that fails too, the round's changes are dropped.
3. The auditor reads the changed week again. At most ``MAX_ROUNDS`` rounds of fixes.

A finding is ``fixed`` only when its text changed and the next audit did not raise it again.
Everything else stays open. A week with an open ``false`` finding is ``held``: it is saved, but
not handed to the family until an admin releases it (``job_handlers_real``, ``loop_admin``).

Nothing here can lose a week: every failure ends the audit and leaves the last good week.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterator, Literal

from pydantic import BaseModel, Field

from llm import LLMClient
from llm.errors import CostCapExceeded, LLMError
from llm.ledger import UsageContext
from llm.structured import generate_structured, parse_structured, structured_request
from weekdoc import WeekDoc

from .gate import Problem, describe
from .text_edits import (
    apply_edits,
    has_quote,
    label,
    places_quoting,
    quote_key,
    related_places,
    text_fields,
)

logger = logging.getLogger(__name__)

AUDIT_TASK_NAME = "audit"
AUDIT_MODES = ("repair", "flag", "off")
MAX_ROUNDS = 2  # rounds of fixes; each is followed by one more audit
FIX_MAX_TOKENS = 32000  # hidden reasoning counts towards it
MAX_PLACE_CHARS = 4000

SYSTEM = (
    "You are a meticulous fact-checker for children's educational material. You did not write "
    "it. Judge only truth, not style, difficulty, layout or teaching quality."
)

# The prompt tested on planted errors and clean weeks; test changes before making them.
TASK = """Below is all the reader-facing text of a printable homeschool week for a {grade} child: worksheets, answer keys, prep checks and the parent's teacher guide. List every statement that is:
- "false": wrong about the real world, a wrong arithmetic answer, or an answer key that is wrong for its question;
- "misleading": would leave a child of this age with a wrong idea, beyond the ordinary simplification a good published children's book would use;
- "inconsistent": contradicts another part of the same week (numbers, names, sequence).
Rules: made-up characters, prices and story events are not errors. A fair simplification is not an error. Wrong ideas that the text itself presents as wrong are not errors. Recompute every sum. Report the same error once and give the number of places it appears. Don't pad the list; an empty list is a good answer.
Also count the distinct real-world factual claims the week teaches (rough integer), as "claims".
Reply with only JSON: {{"claims": int, "findings": [{{"type": "false|misleading|inconsistent", "quote": exact words, "where": short location, "places": int, "why": what is true and how you know, "confidence": "high|medium|low", "audience": "child|parent"}}]}}

{text}"""

FIX_TASK = """You wrote a printable homeschool week for a {grade} child. A fact-checker who did not write it found the statements below. Fix each one, and every other place that repeats the same wrong idea, by replacing only the words that need it.

THE WEEK: {about}

{problems}

RULES
- Reply with ONE JSON object: {{"edits": [{{"finding": its number, "where": the field's pointer as given, "old": the exact text to replace, "new": the replacement}}], "kept": [{{"finding": its number, "reason": why the text is right}}]}}.
- "old" is one or more whole sentences copied character for character from that field, or the whole field when it is a short label or answer. Everything else in the field stays as it is.
- The new text must be true, in the same voice, tense and reading level and at about the same length. Add no new facts beyond what the fix needs.
- OTHER PLACES lists text elsewhere in the week that may say the same thing. Change those that repeat the wrong idea, and any question, answer, word bank or guide note that no longer matches your fix. Leave the ones that are already right alone.
- Never leave a question whose answer is no longer on its page, and never change the story or the layout of a page.
- The fact-checker can be wrong. If a statement is true as written, keep it: put it in "kept" with your reason and make no edit for it."""


class Finding(BaseModel):
    type: Literal["false", "misleading", "inconsistent"]
    quote: str = Field(min_length=1)
    where: str = ""
    places: int = 1
    why: str = ""
    confidence: Literal["high", "medium", "low"]
    audience: Literal["child", "parent"] = "child"


class AuditReply(BaseModel):
    claims: int = 0
    findings: list[Finding]


class Edit(BaseModel):
    finding: int = Field(description="The number of the finding this fixes.")
    where: str = Field(description="JSON pointer of the text field, as given.")
    old: str = Field(min_length=1, description="The exact text to replace, copied from the field.")
    new: str = Field(description="Its replacement; empty to remove it.")


class Kept(BaseModel):
    finding: int
    reason: str = Field(min_length=1)


class FixReply(BaseModel):
    edits: list[Edit] = Field(default_factory=list, max_length=200)
    kept: list[Kept] = Field(default_factory=list)


def audit_mode(value: str | None) -> str:
    """``value``, else AUTHOR_AUDIT, as one of AUDIT_MODES; anything else is "repair"."""
    mode = (value or os.environ.get("AUTHOR_AUDIT") or "repair").strip().lower()
    return mode if mode in AUDIT_MODES else "repair"


# ── what the auditor reads ──

_NOT_READ = {
    "id", "kind", "standards", "standard_id", "schema_version", "claims", "tone", "type",
    "week_of", "day_id", "worksheet_id", "style",
}  # fmt: skip


def reader_text(week: WeekDoc) -> str:
    """Every word and number of the week, one line per field, each after its JSON pointer."""

    def walk(o: Any, path: str) -> Iterator[str]:
        if isinstance(o, dict):
            for k, v in o.items():
                if k not in _NOT_READ:
                    yield from walk(v, f"{path}/{k}")
        elif isinstance(o, list):
            for i, v in enumerate(o):
                yield from walk(v, f"{path}/{i}")
        elif isinstance(o, (str, int, float)) and not isinstance(o, bool) and str(o).strip():
            yield f"{path}: {o}"

    return "\n".join(walk(week.model_dump(mode="json"), ""))


def _needs_fix(f: Finding) -> bool:
    return f.type == "false" or f.confidence == "high"


def _same(old: dict[str, Any], quote: str, at: list[str]) -> bool:
    """Whether a finding of an earlier audit is this one: the same words (or a sentence and a
    part of it) in the same place."""
    a, b = quote_key(old["quote"]), quote_key(quote)
    short, long = sorted((a, b), key=len)
    if not short or not (a == b or (len(short.split()) >= 4 and short in long)):
        return False
    return not old["at"] or not at or bool(set(old["at"]) & set(at))


def _plain_error(exc: BaseException) -> str:
    if isinstance(exc, CostCapExceeded):
        return "the spending limit was reached"
    return "the model did not give a usable answer"


@dataclass
class AuditStage:
    """One run's audit. ``run`` returns the week to save; the rest is for the run record."""

    mode: str
    grade: str  # "grade 3", "kindergarten"
    client: LLMClient
    usage: UsageContext
    find_problems: Callable[[WeekDoc], list[Problem]]
    repair_structure: Callable[[WeekDoc], WeekDoc | None]
    # Each finding: what the auditor said, ``at`` (the fields that hold the words), ``needs_fix``,
    # ``outcome`` ("open", "fixed", "kept", "not_fixed", "unconfirmed" when changed but not
    # audited again, or "warning" for one that needs no fix), a note on it, and its changes.
    findings: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    audits: int = 0  # audits that gave an answer
    rounds: int = 0  # rounds of fixes asked for
    claims: int = 0
    stopped: str = ""  # why it could not finish, in plain words

    # ── results ──

    @property
    def open(self) -> list[dict[str, Any]]:
        return [f for f in self.findings if f["needs_fix"] and f["outcome"] != "fixed"]

    @property
    def held(self) -> bool:
        return any(f["type"] == "false" for f in self.open)

    @property
    def status(self) -> str:
        if self.mode == "off":
            return "off"
        if not self.audits:
            return "not_audited"
        return "unresolved" if self.open else "passed"

    def record(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "status": self.status,
            "held": self.held,
            "audits": self.audits,
            "rounds": self.rounds,
            "claims": self.claims,
            "findings": self.findings,
            "stopped": self.stopped,
            "errors": self.errors,
        }

    def warnings(self) -> list[str]:
        """What the admin should know, in plain words, the worst first."""
        if self.status == "not_audited":
            return [
                f"Fact check did not run, because {self.stopped}. Nobody has checked this week's "
                "facts: read it before the child does."
            ]
        is_a = {
            "false": "That is false",
            "misleading": "That could mislead a child",
            "inconsistent": "That does not match the rest of the week",
        }
        fate = {
            "open": "It was not fixed.",
            "kept": "The writer kept it:",
            "not_fixed": "It was not fixed:",
            "unconfirmed": "The writer changed it, but the change was not checked again:",
            "warning": "The checker was not sure enough to have it changed.",
        }
        rows = sorted(
            self.open + [f for f in self.findings if not f["needs_fix"]],
            key=lambda f: (not f["needs_fix"], f["type"] != "false"),
        )
        return [
            f"Fact check: {f['label']}: “{f['quote']}” {is_a[f['type']]}. {f['why']} "
            f"{fate[f['outcome']]} {f['note']}".strip()
            for f in rows
        ]

    # ── the run ──

    def run(self, week: WeekDoc) -> WeekDoc:
        """Audit ``week`` and, in "repair" mode, have it fixed. Never raises."""
        if self.mode == "off":
            return week
        self._week = week  # the last week that passes the checks
        try:
            self._run()
        except Exception as exc:  # an audit fault must never lose a written week
            if not isinstance(exc, LLMError):
                logger.exception("fact audit failed")
            self.errors.append(f"{type(exc).__name__}: {exc}")
            self.stopped = _plain_error(exc)
            for f in self.open:
                if f["outcome"] == "open":
                    f["outcome"] = "not_fixed"
                if f["outcome"] == "unconfirmed" or not f["note"]:
                    f["note"] = f"{self.stopped[0].upper()}{self.stopped[1:]}."
        return self._week

    def _run(self) -> None:
        self._audit()
        if self.mode == "flag":
            for f in self.open:
                f["note"] = "Repairs are turned off."
            return
        for _ in range(MAX_ROUNDS):
            todo = [f for f in self.open if f["outcome"] != "kept"]
            if not todo:
                return
            self.rounds += 1
            if self._fix(todo):
                self._audit()

    def _audit(self) -> None:
        """One audit of the current week, merged into the findings."""
        messages = [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": TASK.format(grade=self.grade, text=reader_text(self._week)),
            },
        ]
        reply = generate_structured(
            AUDIT_TASK_NAME,
            messages,
            AuditReply,
            client=self.client,
            max_repairs=1,
            usage=self.usage,
            rungs=("audit", "audit-retry"),
        ).parsed
        self.audits += 1
        self.claims = reply.claims
        doc = self._week.model_dump(mode="json")
        earlier, raised = list(self.findings), []
        for f in reply.findings:
            at = [p for p, _ in places_quoting(doc, f.quote, f.where)]
            now = {
                **f.model_dump(),
                "at": at,
                "label": label(doc, at[0]) if at else f.where or "somewhere in the week",
                "needs_fix": _needs_fix(f),
            }
            old = next((o for o in earlier if _same(o, f.quote, at)), None)
            if old is None:
                outcome = "open" if now["needs_fix"] else "warning"
                old = {**now, "audit": self.audits, "outcome": outcome, "note": "", "changes": []}
                self.findings.append(old)
            else:
                # The words as they stand now; a later, milder verdict never lowers the first.
                sure = "false" if "false" in (old["type"], now["type"]) else now["type"]
                old.update(now, type=sure, needs_fix=old["needs_fix"] or now["needs_fix"])
                if old["needs_fix"] and old["outcome"] != "kept":
                    old["outcome"], old["note"] = "open", ""
            raised.append(id(old))
        fields = dict(text_fields(doc))
        for f in earlier:
            if id(f) in raised or not f["needs_fix"] or f["outcome"] == "fixed":
                continue
            moved = {c["where"] for c in f["changes"] if c["round"] == self.rounds}
            if f["at"]:
                done = any(
                    p in moved or not has_quote(fields.get(p, ""), f["quote"]) for p in f["at"]
                )
            else:
                done = bool(moved)
            if done:
                f["outcome"], f["note"] = "fixed", ""
            elif f["type"] == "inconsistent":  # changing the other side settles it too
                f["note"] = f["note"] if f["outcome"] == "kept" else ""
                f["outcome"] = "fixed"
            elif f["outcome"] == "unconfirmed":
                f["outcome"], f["note"] = "not_fixed", "The writer changed other places only."
        # A doubt about words that are gone is no longer worth a look.
        self.findings = [
            f
            for f in self.findings
            if f["needs_fix"] or id(f) in raised or places_quoting(doc, f["quote"])
        ]

    def _fix(self, todo: list[dict[str, Any]]) -> bool:
        """One round of fixes. True when the week changed and still passes the checks."""
        msgs, fmt = structured_request(
            "author",
            [{"role": "user", "content": fix_prompt(self._week, todo, self.grade)}],
            FixReply,
            self.client,
        )
        limit = self.client.config("author").max_tokens
        comp = self.client.complete(
            "repair",
            msgs,
            config_task="author",  # the week's writer
            response_format=fmt,
            usage=replace(self.usage, rung="audit-fix"),
            max_tokens=min(limit or FIX_MAX_TOKENS, FIX_MAX_TOKENS),
        )
        reply, why = parse_structured(comp.text, FixReply)
        if reply is None:
            self.errors.append(f"audit-fix: {why}")
            for f in todo:
                f["outcome"], f["note"] = "not_fixed", "The writer's answer could not be read."
            return False

        changed, applied = apply_edits(self._week, reply.edits)
        doc = self._week.model_dump(mode="json")
        kept = {k.finding: k.reason for k in reply.kept}
        done = {e["finding"] for e in applied.done}
        for n, f in enumerate(todo, 1):
            refused = next((e["why"] for e in applied.refused if e["finding"] == n), None)
            if n in done:
                f["outcome"], f["note"] = "not_fixed", "The change broke a page and was dropped."
            elif n in kept:
                f["outcome"], f["note"] = "kept", kept[n]
            elif refused:
                f["outcome"], f["note"] = "not_fixed", f"The change could not be used ({refused})."
            else:
                f["outcome"], f["note"] = "not_fixed", "The writer sent no change for it."
        if not applied.done:
            return False

        problems = self.find_problems(changed)
        if problems:
            self.errors.append(f"audit-fix broke a page: {describe(problems)}")
            fixed = self.repair_structure(changed)
            if fixed is None:
                return False
            changed = fixed
        self._week = changed
        for n, f in enumerate(todo, 1):
            if n in done:
                f["outcome"], f["note"] = "unconfirmed", ""
            f["changes"] += [
                {
                    "round": self.rounds,
                    "where": e["where"],
                    "label": label(doc, e["where"]),
                    "before": e["before"],
                    "after": e["after"],
                }
                for e in applied.done
                if e["finding"] == n
            ]
        return True


def fix_prompt(week: WeekDoc, todo: list[dict[str, Any]], grade: str) -> str:
    """What the writer gets: each finding, where it is, and what else may say the same thing."""
    doc = week.model_dump(mode="json")

    def show(places: list[tuple[str, str]]) -> list[str]:
        return [
            f"   - {p} ({label(doc, p)}): {json.dumps(t[:MAX_PLACE_CHARS], ensure_ascii=False)}"
            for p, t in places
        ]

    blocks = []
    for n, f in enumerate(todo, 1):
        found = places_quoting(doc, f["quote"], f["where"])
        lines = [
            f'{n}. {f["type"].upper()}: "{f["quote"]}"',
            f"   the fact-checker says it is at: {f['where']} (counted {f['places']} place(s))",
            f"   why: {f['why']}",
        ]
        if f["outcome"] == "not_fixed" and f["note"]:
            lines.append(f"   your last try failed: {f['note']}")
        if f["changes"]:
            last = f["changes"][-1]
            lines.append(f"   your last change did not settle it: {json.dumps(last['after'])}")
        if found:
            lines += ["   FOUND IN:", *show(found)]
        others = related_places(doc, f["quote"], {p for p, _ in found}, about=f["why"])
        if others:
            lines += ["   OTHER PLACES:", *show(others)]
        blocks.append("\n".join(lines))
    about = " | ".join(str(doc.get(k)) for k in ("title", "narrator", "arc") if doc.get(k))
    return FIX_TASK.format(grade=grade, about=about[:900], problems="\n\n".join(blocks))
