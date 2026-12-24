"""Fact audit of a finished week: a strong model reads it, and wrong statements go back.

The gate proves a week is complete and fits on paper. It cannot tell that a footprint is a trace
fossil. Here a model that did not write the week (the ``audit`` task) reads all of its text once
it has passed the gate and the page check, and lists what is false, misleading or inconsistent.
It gets the week's text and the grade. The child's first name is replaced by
``{{student_name}}`` first, and the record keeps it that way.

``AUTHOR_AUDIT``: "repair" (default), "flag" (list only) or "off". In "repair":

1. What is false, or misleading or inconsistent with at least medium confidence, goes to the
   writer with every other place that seems to say the same thing. It returns replacement text
   for exact fields, or keeps a statement with a reason.
2. The changed week must pass the gate and the page check. A day an edit broke gets the day-scoped
   repair; when that fails too, the changes on that day are dropped.
3. The auditor reads the changed week again. When it can't, the changes are undone: text nobody
   audited after a fix never goes out. At most ``MAX_ROUNDS`` rounds of fixes.

A finding is ``fixed`` only when every sentence that held its words has changed and the next
audit did not raise it again (``audit_findings.py``). Everything else stays open.
``audit_findings.holds_week`` says which open findings hold the week: it is saved, but not handed
to the family until an admin releases it (``job_handlers_real``, ``loop_admin``).

When the auditor fails for any reason but the spending cap, the task's backup models are tried in
turn. Only when all fail is the week "not_audited"; if one of them still called something false, the week
is held for a person to look at. Nothing here can lose a week.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Iterator, Literal

from pydantic import BaseModel, Field

from llm import LLMClient
from llm.errors import CostCapExceeded, LLMError, StructuredOutputError
from llm.ledger import UsageContext
from llm.structured import (
    extract_json,
    full_repair_messages,
    parse_structured,
    response_format_for,
    structured_request,
)
from weekdoc import WeekDoc
from weekdoc.kinds import PICTURE_FIELDS
from weekdoc.kinds_pictures import page_in_words, picture_words
from weekdoc.models import STUDENT_NAME_TOKEN

from . import audit_findings as af
from .gate import Problem, describe
from .text_edits import (
    apply_edits,
    has_quote,
    label,
    related_places,
    sentences,
    text_fields,
)

logger = logging.getLogger(__name__)

AUDIT_TASK_NAME = "audit"
AUDIT_MODES = ("repair", "flag", "off")
MAX_ROUNDS = 2  # rounds of fixes; each is followed by one more audit
RESERVE_SHARE = 0.4  # of the run's spending cap, kept from the writing for the audit
MAX_PLACE_CHARS = 4000
MAX_FINDINGS = 30  # more is a model listing true statements, not a bad week

SYSTEM = (
    "You are a meticulous fact-checker for children's educational material. You did not write "
    "it. Judge only truth, not style, difficulty, layout or teaching quality."
)

# The prompt tested on planted errors and clean weeks; test changes before making them.
TASK = """Below is all the reader-facing text of a printable homeschool week for a {grade} child: worksheets, answer keys, prep checks and the parent's teacher guide. List every statement that is:
- "false": wrong about the real world, a wrong arithmetic answer, or an answer key that is wrong for its question;
- "misleading": would leave a child of this age with a wrong idea, beyond the ordinary simplification a good published children's book would use;
- "inconsistent": contradicts another part of the same week (numbers, names, sequence);
- "gives_away": a reading passage that states outright the answer to a question asking the child to infer, predict or explain it. A question that only asks the child to find or recall a detail is fine.
Rules: made-up characters, prices and story events are not errors. A fair simplification is not an error. Wrong ideas that the text itself presents as wrong are not errors. Recompute every sum. "{{{{student_name}}}}" stands for a child's first name, which can also be an ordinary word at the start of a sentence; it is never an error, and a quote copies it as it is. Report the same error once and give the number of places it appears. Don't pad the list; an empty list is a good answer.
Also count the distinct real-world factual claims the week teaches (rough integer), as "claims".
Reply with only JSON: {{"claims": int, "findings": [{{"type": "false|misleading|inconsistent|gives_away", "quote": exact words, "where": short location, "places": int, "why": what is true and how you know, "confidence": "high|medium|low", "audience": "child|parent"}}]}}

{text}"""

FIX_TASK = """You wrote a printable homeschool week for a {grade} child. A fact-checker who did not write it found the statements below. Fix each one, and every other place that repeats the same wrong idea, by replacing only the words that need it.

THE WEEK: {about}

{problems}

RULES
- Reply with ONE JSON object: {{"edits": [{{"finding": its number, "where": the field's pointer as given, "old": the exact text to replace, "new": the replacement}}], "kept": [{{"finding": its number, "where": the field's pointer, "reason": why the text is right there}}]}}.
- "old" is one or more whole sentences copied character for character from that field, or the whole field when it is a short label or answer. Everything else in the field stays as it is.
- The new text must be true, in the same voice, tense and reading level and at about the same length. Add no new facts beyond what the fix needs.
- OTHER PLACES lists text elsewhere in the week that may say the same thing. Change those that repeat the wrong idea, and any question, answer, word bank or guide note that no longer matches your fix. Leave the ones that are already right alone.
- The wrong words must go. Don't leave the quoted sentence standing inside a longer one.
- Never leave a question whose answer is no longer on its page, and never change the story or the layout of a page.
- The fact-checker can be wrong. If a statement is true as written, keep it: put it in "kept" with your reason and make no edit for it.
- A short answer can be wrong in one place and right in others. Where a finding says PLACE UNCLEAR, change only the wrong one and give one "kept" entry, with its "where" and reason, for each place under FOUND IN that you leave."""


class Reported(BaseModel):
    type: Literal["false", "misleading", "inconsistent", "gives_away"]
    quote: str = Field(min_length=1)
    where: str = ""
    places: int = 1
    why: str = ""
    confidence: Literal["high", "medium", "low"]
    audience: Literal["child", "parent"] = "child"


class AuditReply(BaseModel):
    claims: int = 0
    findings: list[Reported]


class Edit(BaseModel):
    finding: int = Field(description="The number of the finding this fixes.")
    where: str = Field(description="JSON pointer of the text field, as given.")
    old: str = Field(min_length=1, description="The exact text to replace, copied from the field.")
    new: str = Field(description="Its replacement; empty to remove it.")


class Kept(BaseModel):
    finding: int
    where: str | None = Field(
        None, description="JSON pointer of the place this is about, when several."
    )
    reason: str = Field(min_length=1)


class FixReply(BaseModel):
    edits: list[Edit] = Field(default_factory=list, max_length=200)
    kept: list[Kept] = Field(default_factory=list)


def auditors(client: LLMClient) -> list[str]:
    """The ``audit`` task's model, then its backups (``fallback_model``, comma-separated)."""
    cfg = client.config(AUDIT_TASK_NAME)
    names = [cfg.model, *(cfg.fallback_model or "").split(",")]
    return list(dict.fromkeys(n.strip() for n in names if n.strip()))


def audit_mode(value: str | None) -> str:
    """``value``, else AUTHOR_AUDIT, as one of AUDIT_MODES; anything else is "repair"."""
    mode = (value or os.environ.get("AUTHOR_AUDIT") or "repair").strip().lower()
    return mode if mode in AUDIT_MODES else "repair"


# ── what the auditor reads ──

_NOT_READ = {
    "id", "kind", "standards", "standard_id", "schema_version", "claims", "tone",
    "week_of", "day_id", "worksheet_id", "style",
}  # fmt: skip


def reader_text(doc: dict[str, Any]) -> str:
    """Every word and number of the week, one line per field, each after its JSON pointer. A
    picture is given in words, and so is what code draws on a picture page: the auditor sees no
    page, and a picture can be as wrong as a sentence."""

    def walk(o: Any, path: str) -> Iterator[str]:
        if isinstance(o, dict):
            for k, v in o.items():
                if k in PICTURE_FIELDS:
                    for i, name in enumerate(v if isinstance(v, list) else [v]):
                        if name:
                            at = f"{path}/{k}/{i}" if isinstance(v, list) else f"{path}/{k}"
                            yield f"{at}: [{picture_words(name)}]"
                elif k not in _NOT_READ:
                    yield from walk(v, f"{path}/{k}")
            if isinstance(o.get("kind"), str) and isinstance(o.get("data"), dict):
                drawn = page_in_words(o["kind"], o["data"])
                if drawn:
                    yield f"{path}/data: [{drawn}]"
        elif isinstance(o, list):
            for i, v in enumerate(o):
                yield from walk(v, f"{path}/{i}")
        elif isinstance(o, (str, int, float)) and not isinstance(o, bool) and str(o).strip():
            yield f"{path}: {o}"

    return "\n".join(walk(doc, ""))


@dataclass(frozen=True)
class NameMask:
    """The child's first name out of a text and back in, however the parent typed it: with its
    capital, or all in capitals. In small letters it may be a word ("will", "may") and stays."""

    typed: str = ""

    @property
    def name(self) -> str:
        return re.sub(r"(?:^|(?<=[\s'’-]))\w", lambda m: m.group().upper(), self.typed.strip())

    def hide(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {k: self.hide(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.hide(v) for v in value]
        if not isinstance(value, str) or not self.name:
            return value
        ways = {self.name, self.name.upper(), self.name.capitalize()}
        ways |= {w.capitalize() if w.isupper() else w for w in ways}
        forms = sorted((r"\s+".join(map(re.escape, w.split())) for w in ways), key=len)
        return re.sub(rf"(?<!\w)(?:{'|'.join(forms)})(?!\w)", STUDENT_NAME_TOKEN, value)

    def show(self, text: str) -> str:
        name = self.name.title() if self.name.isupper() else self.name
        return text.replace(STUDENT_NAME_TOKEN, name) if name else text


def _false_in(text: str) -> list[Reported]:
    """What an answer calls false, even one that is not usable as an audit."""
    try:
        found = extract_json(text).get("findings")
    except (ValueError, AttributeError):
        return []
    out = []
    for f in found if isinstance(found, list) else []:
        if isinstance(f, dict) and f.get("type") == "false" and str(f.get("quote") or "").strip():
            sure = f["confidence"] if f.get("confidence") in af.SURE else "medium"
            where, why = str(f.get("where") or ""), str(f.get("why") or "")
            out.append(
                Reported(type="false", quote=str(f["quote"]), where=where, why=why, confidence=sure)
            )
    return out


def _around(text: str, quotes: Iterable[str]) -> str:
    """The sentences of ``text`` that hold one of ``quotes``, or all of a short text."""
    quotes = list(quotes)
    held = [s for s in sentences(text) if any(has_quote(s, q) for q in quotes)]
    return text if len(text) < 200 or not held else " … ".join(held)


def _day_of(week: WeekDoc, pointer: str) -> int | None:
    """The index of the day a field is on: its pages, its guide day or a prep check of it."""
    m = re.match(r"/(days|teacher_guide/days|prep_checks)/(\d+)", pointer)
    if not m:
        return None
    i = int(m.group(2))
    if m.group(1) == "days":
        return i
    name = (week.prep_checks if m.group(1) == "prep_checks" else week.teacher_guide.days)[i].day
    return next((k for k, d in enumerate(week.days) if d.day == name), None)


def _plain_error(exc: BaseException) -> str:
    if isinstance(exc, CostCapExceeded):
        return "the spending limit was reached"
    return "no checking model gave a usable answer"


@dataclass
class AuditStage:
    """One run's audit. ``run`` returns the week to save; the rest is for the run record."""

    mode: str
    grade: str  # "grade 3", "kindergarten"
    client: LLMClient
    usage: UsageContext
    find_problems: Callable[[WeekDoc], list[Problem]]
    repair_structure: Callable[[WeekDoc], WeekDoc | None]
    first_name: str = ""  # masked before any text goes to the auditor or on the record
    findings: list[af.Finding] = field(default_factory=list)  # see audit_findings.py
    errors: list[str] = field(default_factory=list)
    audits: int = 0  # audits that gave an answer
    read_by: list[str] = field(default_factory=list)  # the model that answered each of them
    rounds: int = 0  # rounds of fixes asked for
    claims: int = 0
    stopped: str = ""  # why it could not finish, in plain words
    refused_edits: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.mask = NameMask(self.first_name)
        self._distrusted: list[Reported] = []  # called false in answers not usable as an audit
        self._touched: set[str] = set()  # fields edited in the week as it stands

    # ── results ──

    @property
    def open(self) -> list[af.Finding]:
        return [f for f in self.findings if af.is_open(f)]

    @property
    def held(self) -> bool:
        return any(map(af.holds_week, self.findings))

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
            "auditor": self.client.config(AUDIT_TASK_NAME).model,
            "read_by": self.read_by,
            "rounds": self.rounds,
            "claims": self.claims,
            "findings": [{**f, "holds_week": af.holds_week(f)} for f in self.findings],
            "refused_edits": self.refused_edits,
            "stopped": self.stopped,
            "errors": self.errors,
        }

    def warnings(self) -> list[str]:
        """What the admin should know, in plain words, the worst first."""
        out = []
        if self.status == "not_audited":
            out = [
                f"Fact check did not run, because {self.stopped}. Nobody has checked this week's "
                "facts: read it before the child does."
            ]
        is_a = {
            "false": "That is false",
            "misleading": "That could mislead a child",
            "inconsistent": "That does not match the rest of the week",
            "gives_away": "That gives away the answer to a question",
        }
        fate = {
            "open": "It was not fixed.",
            "kept": "The writer kept it:",
            "not_fixed": "It was not fixed:",
            "warning": "",
        }
        rows = sorted(
            [f for f in self.findings if f["outcome"] != "fixed"],
            key=lambda f: (
                not af.holds_week(f),
                not f["needs_fix"],
                not f["at"],
                af.TYPES.index(f["type"]),
            ),
        )
        for f in rows[:MAX_FINDINGS]:
            note = f["note"] or ("It was left as it is." if f["outcome"] == "warning" else "")
            said = f"“{f['quote']}” {is_a[f['type']]}. {f['why']} {fate[f['outcome']]} {note}"
            out.append(f"Fact check: {f['label']}: {' '.join(said.split())}")
        for f in self.findings:
            if f.get("copies_left"):
                words = "”, “".join(f["short"])
                out.append(
                    f"Fact check: “{words}” was corrected in {f['label']}. The same words still "
                    f"stand in {f['copies_left']}. Check that they are right there."
                )
        if len(rows) > MAX_FINDINGS:
            out.append(f"Fact check: {len(rows) - MAX_FINDINGS} more are in the run record.")
        return out

    # ── the run ──

    def run(self, week: WeekDoc) -> WeekDoc:
        """Audit ``week`` and, in "repair" mode, have it fixed. Never raises."""
        if self.mode == "off":
            return week
        self._week = week  # the last week that was audited (or, before that, as written)
        try:
            self._run()
        except Exception as exc:  # an audit fault must never lose a written week
            if not isinstance(exc, LLMError):
                logger.exception("fact audit failed")
            self.errors.append(f"{type(exc).__name__}: {exc}")
            self.stopped = _plain_error(exc)
            if not self.audits:
                self._take_distrusted()
            for f in self.open:
                if f["outcome"] == "open":
                    f["outcome"] = "not_fixed"
                if not f["note"]:
                    f["note"] = f"{self.stopped[0].upper()}{self.stopped[1:]}."
        try:
            self._note_copies()
        except Exception as exc:  # only a warning is lost
            logger.exception("fact audit: could not look for copies")
            self.errors.append(f"copies: {type(exc).__name__}: {exc}")
        return self._week

    def _note_copies(self) -> None:
        """Record where a corrected short answer still stands on its day (``copies_left``)."""
        doc = self.mask.hide(self._week.model_dump(mode="json"))
        fields = dict(text_fields(doc))
        for f in self.findings:
            if f["changes"]:
                f["copies_left"] = af.copies_left(f, doc, fields)

    def _run(self) -> None:
        self._audit(self._week, set())
        if self.mode == "flag":
            for f in self.open:
                f["note"] = "Repairs are turned off."
            return
        for _ in range(MAX_ROUNDS):
            todo = [f for f in self.open if f["outcome"] != "kept"]
            if not todo:
                return
            self.rounds += 1
            before, touched = copy.deepcopy(self.findings), set(self._touched)
            changed = self._fix(todo)
            if changed is None:
                continue
            try:
                self._audit(changed, {id(f) for f in todo if f["outcome"] == "changed"})
            except Exception as exc:
                self._undo(before, _plain_error(exc))
                self._touched = touched
                raise
            self._week = changed

    def _take_distrusted(self) -> None:
        """No model gave an audit to trust. What one of them called false is still worth a
        person's look, so it stays open, which holds the week."""
        doc = self.mask.hide(self._week.model_dump(mode="json"))
        fields = dict(text_fields(doc))
        reports = [
            af.report_from(doc, fields, {**r.model_dump(), "audit": 0}) for r in self._distrusted
        ]
        self.findings = af.merge([], reports, doc, fields, set(), set())
        for f in self.findings:
            f["note"] = "The model that said so did not give a usable fact check."

    def _undo(self, before: list[af.Finding], why: str) -> None:
        """Nobody could audit the last changes: the week stays as last audited, and the changes
        are only recorded."""
        for f, old in zip(self.findings, before, strict=True):
            tried = f["changes"][len(old["changes"]) :]
            if f["outcome"] == "changed":
                f["outcome"] = "not_fixed"
                f["note"] = f"The fix was undone, because {why} and it could not be checked."
            f["changes"] = old["changes"]
            if tried:
                f["undone"] = tried

    def _ask(self, model: str, messages: list[dict[str, Any]]) -> AuditReply:
        """One model's answer; an unusable one is asked for once more."""
        fmt = response_format_for(AUDIT_TASK_NAME, AuditReply, self.client, model=model)
        msgs, why, text = messages, "", ""
        for rung in ("audit", "audit-retry"):
            comp = self.client.complete(
                AUDIT_TASK_NAME,
                msgs,
                model=model,
                response_format=fmt,
                usage=replace(self.usage, rung=rung),
            )
            text = comp.text
            reply, error = parse_structured(text, AuditReply)
            found = len(reply.findings) if reply else 0
            if reply is not None and found <= MAX_FINDINGS and (found or reply.claims > 0):
                return reply
            # Kept as each answer arrives: the next call may fail with nothing to read.
            self._distrusted += _false_in(text)
            if found > MAX_FINDINGS:
                why = f"{found} findings is more than any real week has"
                break  # it lists what is right too, and would again
            why = error or "claims is 0, but every week teaches real-world facts: read all of it"
            msgs = full_repair_messages(messages, text, why, comp.finish_reason == "length")
        raise StructuredOutputError(f"{model}: {why}", raw=text, errors=[why], model=model)

    def _read(self, messages: list[dict[str, Any]]) -> AuditReply:
        """The auditor's answer, or the first backup's that gives one. A backup is tried when the
        model before it fails for any reason but the spending cap."""
        last: Exception | None = None
        for model in auditors(self.client):
            try:
                reply = self._ask(model, messages)
            except CostCapExceeded:
                raise
            except Exception as exc:
                self.errors.append(f"{model}: {type(exc).__name__}: {exc}")
                last = exc
                continue
            self.read_by.append(model)
            return reply
        assert last is not None
        raise last

    def _audit(self, week: WeekDoc, edited: set[int]) -> None:
        """One audit of ``week``, joined into the findings."""
        doc = self.mask.hide(week.model_dump(mode="json"))
        reply = self._read(
            [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": TASK.format(grade=self.grade, text=reader_text(doc))},
            ]
        )
        self.audits += 1
        self.claims = reply.claims
        fields = dict(text_fields(doc))
        reports = [
            af.report_from(doc, fields, {**f.model_dump(), "audit": self.audits})
            for f in reply.findings
        ]
        self.findings = af.merge(self.findings, reports, doc, fields, self._touched, edited)
        af.settle_explained(self.findings, doc, fields, self._touched, self.audits)

    def _fix(self, todo: list[af.Finding]) -> WeekDoc | None:
        """One round of fixes: the changed week when it still passes the checks, else None."""
        msgs, fmt = structured_request(
            "author",
            [{"role": "user", "content": self._fix_prompt(todo)}],
            FixReply,
            self.client,
        )
        comp = self.client.complete(
            "repair",
            msgs,
            config_task="author",  # the week's writer, with its own limits
            response_format=fmt,
            usage=replace(self.usage, rung="audit-fix"),
        )
        reply, why = parse_structured(comp.text, FixReply)
        if reply is None:
            self.errors.append(f"audit-fix: {why}")
            for f in todo:
                f["outcome"], f["note"] = "not_fixed", "The writer's answer could not be read."
            return None

        known = range(1, len(todo) + 1)
        usable = [e for e in reply.edits if e.finding in known]
        changed, applied = apply_edits(self._week, usable)
        strays = [
            {"finding": e.finding, "where": e.where, "before": e.old, "after": e.new,
             "why": "there is no finding with that number"}
            for e in reply.edits if e.finding not in known
        ]  # fmt: skip
        self.refused_edits += [
            self.mask.hide({"round": self.rounds, **e}) for e in applied.refused + strays
        ]
        kept: dict[int, str] = {}
        for k in reply.kept:
            reason = self.mask.hide(k.reason)
            kept[k.finding] = " ".join(
                dict.fromkeys([*filter(None, [kept.get(k.finding)]), reason])
            )
            if k.finding in known and k.where:
                left = todo[k.finding - 1].setdefault("left", {})
                left["/" + k.where.strip().lstrip("/")] = reason
        done = {e["finding"] for e in applied.done}
        for n, f in enumerate(todo, 1):
            bad = next((e["why"] for e in applied.refused if e["finding"] == n), None)
            if n in done:
                f["outcome"], f["note"] = "not_fixed", "The change was dropped: it broke a page."
            elif n in kept:
                f["outcome"], f["note"] = "kept", kept[n]
            elif bad:
                f["outcome"], f["note"] = "not_fixed", f"The change could not be used ({bad})."
            else:
                f["outcome"], f["note"] = "not_fixed", "The writer sent no change for it."
        if not applied.done:
            doc = self.mask.hide(self._week.model_dump(mode="json"))
            now = dict(text_fields(doc))
            af.settle_explained(self.findings, doc, now, self._touched, self.audits)
            return None

        problems = self.find_problems(changed)
        if problems:
            broke = describe(problems)[:300]
            self.errors.append(f"audit-fix broke a page: {broke}")
            for n in done:
                todo[n - 1]["note"] = f"The change was dropped: it broke a page ({broke})."
            fixed = self.repair_structure(changed)
            if fixed is None:  # keep the changes on the days that are still whole
                days = {p.scope for p in problems}
                if None in days:
                    return None
                whole = [e for e in usable if _day_of(self._week, e.where) not in days]
                fixed, applied = apply_edits(self._week, whole)
                done = {e["finding"] for e in applied.done}
                if not done or self.find_problems(fixed):
                    return None
            changed = fixed
        doc = self.mask.hide(self._week.model_dump(mode="json"))
        self._touched |= {e["where"] for e in applied.done}
        for n, f in enumerate(todo, 1):
            if n in done:
                f["outcome"], f["note"] = "changed", ""
            f["changes"] = f["changes"] + [
                {
                    "round": self.rounds,
                    "where": e["where"],
                    "label": label(doc, e["where"]),
                    "before": self.mask.hide(e["before"]),
                    "after": self.mask.hide(e["after"]),
                }
                for e in applied.done
                if e["finding"] == n
            ]
        return changed

    def _fix_prompt(self, todo: list[af.Finding]) -> str:
        """What the writer gets: each finding, where it is, and what else may say the same thing.
        The writer wrote the week, so it sees the text as it is, with the child's name."""
        doc = self._week.model_dump(mode="json")
        fields = dict(text_fields(doc))
        hidden = dict(text_fields(self.mask.hide(doc)))
        show = self.mask.show

        def listed(places: list[str]) -> list[str]:
            return [
                f"   - {p} ({label(doc, p)}): "
                f"{json.dumps(fields[p][:MAX_PLACE_CHARS], ensure_ascii=False)}"
                for p in places
            ]

        blocks = []
        for n, f in enumerate(todo, 1):
            quote, why = show(f["quote"]), show(f["why"])
            lines = [
                f'{n}. {f["type"].upper()}: "{quote}"',
                f"   the fact-checker says it is at: {f['where']}",
                f"   why: {why}",
            ]
            if f["outcome"] == "not_fixed" and f["note"]:
                lines.append(f"   your last try failed: {f['note']}")
            if f["changes"]:
                last = json.dumps(show(f["changes"][-1]["after"]), ensure_ascii=False)
                lines.append(f"   your last change did not settle it: {last}")
            found = [p for p in f["at"] if p in fields]
            if found and not all(r["clear"] for r in f["said"]):
                lines.append("   PLACE UNCLEAR: the fact-checker did not single one of these out.")
            if found:
                lines += ["   FOUND IN:", *listed(found)]
            copies = af.copies(f, hidden)
            if copies:
                lines.append(
                    "   SAME WORDS ELSEWHERE (they may be right there; change one only when it "
                    "gives the same wrong answer):"
                )
                lines += [
                    f"   - {p} ({label(doc, p)}): "
                    + json.dumps(_around(fields[p], map(show, f["short"])), ensure_ascii=False)
                    for p in copies
                ]
            others = related_places(doc, quote, {*found, *copies}, about=why)
            if others:
                lines += ["   OTHER PLACES:", *listed([p for p, _ in others])]
            blocks.append("\n".join(lines))
        about = " | ".join(str(doc.get(k)) for k in ("title", "narrator", "arc") if doc.get(k))
        return FIX_TASK.format(grade=self.grade, about=about[:900], problems="\n\n".join(blocks))
