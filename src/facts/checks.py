"""Checks every factual sentence of a week against the fact bank, cheapest first.

* **C1** (code): the claim's fact id is in the bank and verified.
* **C2** (code): the claim's sentence is in the text field its JSON pointer names.
* **C3** (code): every number or number word in the sentence fits the fact's numbers, in the
  same unit ("hundreds" is not 1,000 to 7,000; "about a week" fits 3 to 6 days).
* **C4** (code): no known-mistake pattern matches any sentence of the week.
* **M1** (small models): an untagged sentence in child- or parent-facing text is a real-world
  claim, not story, instruction or a question. That is a failure.
* **M2** (small models): the fact's quotes support the sentence as a child would read it.

M1 and M2 ask every model in ``models`` (so agreement can be measured); the deciding pair
decides. When the pair splits, the sentence alone goes to the escalation model. Answers are
cached by sentence, so a repair re-asks only about sentences that changed.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from .bank import Fact, FactBank, pattern_matches
from .events import Caller
from .text import Quantity, normalise, overlaps, quantities, sentences, words
from .votes import (
    CLAIM_SYSTEM,
    DEFAULT_PAIR,
    ESCALATE_TASK,
    ESCALATION_MODEL,
    MATCH_SYSTEM,
    SMALL_MODELS,
    SUPPORT_SYSTEM,
    SmallModel,
    ask_all,
    pair_decision,
    support_item,
    yes,
)

# Keys whose strings are machinery, not text a child or parent reads.
SKIP_KEYS = {
    "id",
    "kind",
    "item_ref",
    "standard_id",
    "standards",
    "day",
    "style",
    "image",
    "image_url",
    "icon",
    "svg",
    "color",
    "colour",
    "font",
    "layout",
    "claims",
    "schema_version",
    "arc",  # the week's summary arc is not printed
    "html_title",
    "grade_band",
    "theme",
}
MIN_WORDS = 4
MAX_FEEDBACK = 60
# A sentence that names a mistake in order to correct it ("Children often think the tail falls
# off", "The tail does not fall off") matches its pattern too. C4 skips it (recorded as "skip"):
# a pattern cannot tell the two apart, and M2 still checks a tagged sentence.
_DEBUNK = re.compile(
    r"\b(?:not|never|no|isn't|aren't|doesn't|don't|didn't|won't|can't|cannot|myth|mistake|"
    r"wrong|actually|often (?:think|say|believe)|think that|instead)\b",
    re.I,
)


@dataclass
class Sentence:
    where: str  # JSON pointer of the field
    text: str
    label: str  # "Tuesday · Pip Breathes", "guide Tuesday", "prep check"


def _escape(key: str) -> str:
    return key.replace("~", "~0").replace("/", "~1")


def resolve(doc: Any, pointer: str) -> Any:
    """RFC 6901 JSON pointer lookup; raises KeyError/IndexError when it names nothing."""
    if pointer in ("", "/"):
        return doc
    cur = doc
    for raw in pointer.lstrip("/").split("/"):
        key = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, list):
            cur = cur[int(key)]
        elif isinstance(cur, dict):
            cur = cur[key]
        else:
            raise KeyError(pointer)
    return cur


def text_fields(doc: dict[str, Any]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []

    def walk(x: Any, ptr: str) -> None:
        if isinstance(x, str):
            if len(words(x)) >= MIN_WORDS:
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


def _label(doc: dict[str, Any], ptr: str) -> str:
    m = re.match(r"/days/(\d+)(?:/worksheets/(\d+))?", ptr)
    if m:
        day = doc["days"][int(m.group(1))]
        if m.group(2) is not None:
            ws = day["worksheets"][int(m.group(2))]
            title = (ws.get("data") or {}).get("title") or ws.get("kind")
            return f"{day['day']} · {title}"
        return f"{day['day']} · materials"
    m = re.match(r"/teacher_guide/days/(\d+)", ptr)
    if m:
        return f"guide {doc['teacher_guide']['days'][int(m.group(1))]['day']}"
    m = re.match(r"/prep_checks/(\d+)", ptr)
    if m:
        return f"prep check {doc['prep_checks'][int(m.group(1))].get('day', '')}".strip()
    return ptr.split("/")[1] if ptr.count("/") else ptr


def week_sentences(doc: dict[str, Any]) -> list[Sentence]:
    out = []
    for ptr, text in text_fields(doc):
        label = _label(doc, ptr)
        for s in sentences(text):
            if len(words(s)) >= MIN_WORDS:
                out.append(Sentence(ptr, s, label))
    return out


def _bare(s: str) -> str:
    return normalise(s).strip(" .!?\"'")


def _unique(items: list[Sentence]) -> list[Sentence]:
    seen: set[str] = set()
    out = []
    for s in items:
        if _bare(s.text) not in seen:
            seen.add(_bare(s.text))
            out.append(s)
    return out


def fact_quotes(fact: Fact) -> str:
    good = [q["text"] for q in fact.quotes if q.get("found") and q.get("supported", True)]
    return " ... ".join(good or [q["text"] for q in fact.quotes])


def numbers_check(sentence: str, fact: Fact) -> tuple[bool, str, list[Quantity]]:
    """C3: every quantity in the sentence fits one in the fact's statement (same unit class)."""
    have = quantities(fact.statement) + [q for n in fact.numbers for q in quantities(n)]
    found = quantities(sentence)
    for q in found:
        if not any(overlaps(q, h) for h in have):
            said = ", ".join(h.text for h in have) or "no number"
            return False, f'says "{q.text}" but fact {fact.id} says {said}', found
    return True, "numbers agree" if found else "no numbers", found


@dataclass
class SentenceResult:
    where: str
    label: str
    sentence: str
    fact: str | None
    ok: bool
    check: str  # the check that failed, or "pass"
    reason: str = ""
    checks: dict[str, str] = field(default_factory=dict)  # check -> "pass"/"fail"/"skip"
    votes: dict[str, Any] = field(default_factory=dict)
    quote: str = ""
    sources: list[str] = field(default_factory=list)
    claim_index: int | None = None
    note: str = ""


@dataclass
class Report:
    results: list[SentenceResult]
    problems: list[str]
    counts: dict[str, int]

    @property
    def ok(self) -> bool:
        return not self.problems

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "counts": self.counts,
            "problems": self.problems,
            "results": [asdict(r) for r in self.results],
        }


class FactChecker:
    def __init__(
        self,
        caller: Caller,
        bank: FactBank,
        *,
        pair: tuple[str, str] = DEFAULT_PAIR,
        models: list[SmallModel] | None = None,
        escalate: SmallModel | None = ESCALATION_MODEL,
        step: str = "week.fact_check",
    ) -> None:
        self.caller = caller
        self.bank = bank
        self.pair = pair
        self.models = models or list(SMALL_MODELS.values())
        if not all(p in {m.id for m in self.models} for p in pair):
            raise ValueError("the deciding pair must be among the voting models")
        self.escalate = escalate
        self.step = step
        self._claim_cache: dict[str, dict[str, Any]] = {}
        self._support_cache: dict[tuple[str, str], dict[str, Any]] = {}
        self._match_cache: dict[str, dict[str, Any]] = {}

    # ── model questions, cached ──────────────────────────────────────────────────────────

    def _decide_all(
        self,
        answers: dict[str, list[str | None]],
        positive,
        system: str,
        items: list[str],
        question: str,
    ) -> list[tuple[bool, str, dict[str, Any]]]:
        """The pair decides each item; the items it splits on go to the escalation model, each
        judged on its own (batched only to save calls)."""
        out: list[tuple[bool, str, dict[str, Any]]] = []
        split: list[int] = []
        for i in range(len(items)):
            votes = {m: a[i] for m, a in answers.items()}
            decision = pair_decision([votes[p] for p in self.pair], positive)
            out.append((decision == "agree_yes", decision, votes))
            if decision == "split" and self.escalate is not None:
                split.append(i)
        if split:
            got = ask_all(
                self.caller,
                [self.escalate],
                system,
                [items[i] for i in split],
                step=self.step,
                question=question + ".escalate",
                batch=10,
                task=ESCALATE_TASK,
            )[self.escalate.id]
            for i, answer in zip(split, got, strict=True):
                votes = {**out[i][2], self.escalate.id: answer}
                out[i] = (positive(answer), "escalated", votes)
        return out

    def classify(self, items: list[Sentence]) -> dict[str, dict[str, Any]]:
        """M1 for each sentence: {"claim": bool, "decision": ..., "votes": {...}}."""
        todo = _unique([s for s in items if _bare(s.text) not in self._claim_cache])
        if todo:
            prompts = [f"[{s.label}] {s.text}" for s in todo]
            answers = ask_all(
                self.caller,
                self.models,
                CLAIM_SYSTEM,
                prompts,
                step=self.step,
                question="claim",
                batch=25,
            )
            decided = self._decide_all(
                answers, lambda a: (a or "").startswith("fact"), CLAIM_SYSTEM, prompts, "claim"
            )
            for s, (claim, decision, votes) in zip(todo, decided, strict=True):
                self._claim_cache[_bare(s.text)] = {
                    "claim": claim,
                    "decision": decision,
                    "votes": votes,
                }
        return {_bare(s.text): self._claim_cache[_bare(s.text)] for s in items}

    def support(self, pairs: list[tuple[str, Fact]]) -> dict[tuple[str, str], dict[str, Any]]:
        """M2 for each (sentence, fact): {"ok": bool, "decision": ..., "votes": {...}}."""
        todo, seen = [], set()
        for s, f in pairs:
            key = (_bare(s), f.id)
            if key not in self._support_cache and key not in seen:
                seen.add(key)
                todo.append((s, f))
        if todo:
            items = [support_item(s, fact_quotes(f)) for s, f in todo]
            answers = ask_all(
                self.caller, self.models, SUPPORT_SYSTEM, items, step=self.step, question="support"
            )
            decided = self._decide_all(answers, yes, SUPPORT_SYSTEM, items, "support")
            for (s, f), (ok, decision, votes) in zip(todo, decided, strict=True):
                self._support_cache[(_bare(s), f.id)] = {
                    "ok": ok,
                    "decision": decision,
                    "votes": votes,
                }
        return {(_bare(s), f.id): self._support_cache[(_bare(s), f.id)] for s, f in pairs}

    def match(self, items: list[Sentence]) -> dict[str, dict[str, Any]]:
        """Retro step: which verified fact each sentence is about (the pair's picks, unioned)."""
        facts = self.bank.verified()
        valid = {f.id for f in facts}
        header = "FACTS:\n" + "\n".join(f"{f.id}: {f.statement}" for f in facts) + "\n\nSENTENCES:"
        todo = _unique([s for s in items if _bare(s.text) not in self._match_cache])
        if todo:
            prompts = [f"[{s.label}] {s.text}" for s in todo]
            answers = ask_all(
                self.caller,
                self.models,
                MATCH_SYSTEM,
                prompts,
                step=self.step,
                question="match",
                batch=15,
                header=header,
            )
            for i, s in enumerate(todo):
                per = {m: a[i] for m, a in answers.items()}
                picks = sorted({per[p] for p in self.pair if per[p] in valid})
                self._match_cache[_bare(s.text)] = {"facts": picks, "votes": per}
        return {_bare(s.text): self._match_cache[_bare(s.text)] for s in items}

    # ── C4 ────────────────────────────────────────────────────────────────────────────────

    def mistakes(self, sentence: str) -> list[Any]:
        return [m for m in self.bank.kept_misconceptions() if pattern_matches(m.pattern, sentence)]

    def _find(self, doc: dict[str, Any], sentence: str) -> str | None:
        """The pointer of the printed text field that holds ``sentence``, if any."""
        bare = _bare(sentence)
        for ptr, text in text_fields(doc):
            if bare and bare in normalise(text):
                return ptr
        return None

    # ── the week check ─────────────────────────────────────────────────────────────────

    def check_week(self, doc: dict[str, Any]) -> Report:
        """Every check on a week with a ``claims`` sidecar."""
        claims = doc.get("claims") or []
        all_sentences = week_sentences(doc)
        results: list[SentenceResult] = []
        problems: list[str] = []
        tagged: set[tuple[str, str]] = set()
        to_support: list[tuple[int, SentenceResult, Fact]] = []

        for i, c in enumerate(claims):
            sent, fid, where = c.get("sentence", ""), c.get("fact", ""), c.get("where", "")
            r = SentenceResult(
                where=where, label="", sentence=sent, fact=fid, ok=True, check="pass", claim_index=i
            )
            results.append(r)
            fact = self.bank.fact(fid)
            if fact is None or not fact.verified:
                r.ok, r.check = False, "C1"
                r.reason = f'fact "{fid}" is not a verified fact in the bank'
                r.checks["C1"] = "fail"
                continue
            r.checks["C1"] = "pass"
            r.sources = sorted({q["source"] for q in fact.quotes})
            r.quote = fact_quotes(fact)
            try:
                field_text = resolve(doc, where)
            except (KeyError, IndexError, ValueError, TypeError):
                field_text = None
            if not isinstance(field_text, str) or _bare(sent) not in normalise(field_text):
                # A wrong pointer is a clerical slip, not a fact error: when the sentence is in
                # one printed field, code corrects the pointer (logged) instead of a repair.
                found = self._find(doc, sent)
                if found is None:
                    r.ok, r.check = False, "C2"
                    r.reason = f'the sentence is not in the text at "{where}" or anywhere else'
                    r.checks["C2"] = "fail"
                    continue
                r.note = f"pointer corrected from {where}"
                r.where = where = found
            r.label = _label(doc, where)
            if where.split("/")[1] in SKIP_KEYS:
                r.checks["C2"] = "unprinted"
                r.note = "tag on a field that is not printed; not checked"
                continue
            r.checks["C2"] = "pass"
            tagged.add((where, _bare(sent)))
            ok, why, _ = numbers_check(sent, fact)
            r.checks["C3"] = "pass" if ok else "fail"
            if not ok:
                r.ok, r.check, r.reason = False, "C3", why
            to_support.append((i, r, fact))

        # C4 on every sentence of the week, tagged or not.
        for s in all_sentences:
            hits = self.mistakes(s.text)
            if not hits:
                continue
            m = hits[0]
            r = next(
                (x for x in results if x.where == s.where and _bare(x.sentence) == _bare(s.text)),
                None,
            )
            if _DEBUNK.search(s.text):
                if r is not None:
                    r.checks["C4"] = "skip"
                continue
            if r is None:
                r = SentenceResult(s.where, s.label, s.text, None, True, "pass")
                results.append(r)
            r.checks["C4"] = "fail"
            if r.ok:
                r.ok, r.check = False, "C4"
                r.reason = f"matches known mistake {m.id}: {m.wrong} (truth: {m.right})"
                r.quote = " ... ".join(q["text"] for q in m.quotes if q.get("found"))

        # M2 on tagged sentences that passed C1 and C2.
        if to_support:
            sup = self.support([(r.sentence, f) for _, r, f in to_support])
            for _, r, f in to_support:
                got = sup[(_bare(r.sentence), f.id)]
                r.votes["M2"] = got["votes"]
                r.checks["M2"] = "pass" if got["ok"] else "fail"
                if not got["ok"] and r.ok:
                    r.ok, r.check = False, "M2"
                    r.reason = f"the quotes for {f.id} do not support it ({got['decision']})"

        # M1 on untagged sentences.
        untagged = [
            s
            for s in all_sentences
            if (s.where, _bare(s.text)) not in tagged
            and not any(
                w == s.where and (_bare(s.text) in t or t in _bare(s.text)) for w, t in tagged
            )
        ]
        # A question asks; it states nothing. Code skips those before asking a model.
        untagged = [s for s in untagged if not s.text.rstrip(" \"')").endswith("?")]
        cls = self.classify(untagged)
        for s in untagged:
            got = cls[_bare(s.text)]
            if not got["claim"]:
                continue
            r = next(
                (x for x in results if x.where == s.where and _bare(x.sentence) == _bare(s.text)),
                None,
            )
            if r is None:
                r = SentenceResult(s.where, s.label, s.text, None, True, "pass")
                results.append(r)
            r.checks["M1"] = "fail"
            r.votes["M1"] = got["votes"]
            if r.ok:
                r.ok, r.check = False, "M1"
                r.reason = f"states a real-world fact but has no claims entry ({got['decision']})"

        for r in results:
            if not r.ok:
                problems.append(self.feedback(r))
        counts = {
            "sentences": len(all_sentences),
            "claims": len(claims),
            "untagged_checked": len(untagged),
            "failed": sum(1 for r in results if not r.ok),
            **{
                c: sum(1 for r in results if r.check == c)
                for c in ("C1", "C2", "C3", "C4", "M1", "M2")
            },
        }
        return Report(results=results, problems=problems, counts=counts)

    def feedback(self, r: SentenceResult) -> str:
        where = f'{r.label or r.where} ("{r.where}")'
        s = r.sentence.strip()
        if r.check == "C1":
            return f"claims[{r.claim_index}]: {r.reason}. Tag a verified id, or don't state this."
        if r.check == "C2":
            return f'claims[{r.claim_index}]: "{s}" {r.reason}. Copy the sentence exactly as written there.'
        if r.check == "C3":
            return f'{where}: "{s}" {r.reason} (quote: "{r.quote[:200]}"). Use the fact\'s numbers.'
        if r.check == "C4":
            return f'{where}: "{s}" {r.reason}. Source: "{r.quote[:200]}"'
        if r.check == "M2":
            return (
                f'{where}: "{s}" (tagged {r.fact}) is not supported by its source: '
                f'"{r.quote[:200]}". Say only what the quote says.'
            )
        return (
            f'{where}: "{s}" states a real-world fact but has no claims entry. Tag it with the bank '
            "fact it states, rewrite it to say only what a bank fact says, or make it plainly story."
        )


def feedback_text(report: Report) -> str | None:
    if report.ok:
        return None
    shown = report.problems[:MAX_FEEDBACK]
    more = len(report.problems) - len(shown)
    return (
        "fact check failed for "
        + str(len(report.problems))
        + " sentence(s): "
        + " | ".join(shown)
        + (f" | ... and {more} more like these" if more else "")
    )


def retro_check(checker: FactChecker, doc: dict[str, Any]) -> list[SentenceResult]:
    """Check a week with no claims sidecar: M1 finds the claims, a small model matches each to a
    bank fact (or none), then C3, C4 and M2. Returns one result per sentence that was looked at."""
    # Questions state nothing; code leaves them out before any model is asked.
    all_sentences = [s for s in week_sentences(doc) if not s.text.rstrip(" \"')").endswith("?")]
    cls = checker.classify(all_sentences)
    claims = [s for s in all_sentences if cls[_bare(s.text)]["claim"]]
    matched = checker.match(claims)
    out: list[SentenceResult] = []
    to_support: list[tuple[SentenceResult, Fact]] = []
    for s in all_sentences:
        key = _bare(s.text)
        c = cls[key]
        r = SentenceResult(s.where, s.label, s.text, None, True, "pass")
        r.votes["M1"] = c["votes"]
        r.checks["M1"] = "claim" if c["claim"] else "not a claim"
        hits = [] if _DEBUNK.search(s.text) else checker.mistakes(s.text)
        if hits:
            m = hits[0]
            r.ok, r.check = False, "C4"
            r.reason = f"matches known mistake {m.id}: {m.wrong}"
            r.checks["C4"] = "fail"
            r.quote = " ... ".join(q["text"] for q in m.quotes if q.get("found"))
        if c["claim"]:
            picks = matched[key]["facts"]
            r.votes["match"] = matched[key]["votes"]
            if not picks:
                r.checks["match"] = "none"
                if r.ok:
                    r.ok, r.check = False, "unsourced"
                    r.reason = "a real-world claim with no fact in the bank"
            for fid in picks:
                f = checker.bank.fact(fid)
                r.fact = r.fact or fid
                ok, why, _ = numbers_check(s.text, f)
                r.checks[f"C3:{fid}"] = "pass" if ok else "fail"
                to_support.append((r, f))
                if not ok and r.ok:
                    r.ok, r.check, r.reason = False, "C3", why
                    r.quote = fact_quotes(f)
                    r.fact = fid
        if c["claim"] or hits:
            out.append(r)
    sup = checker.support([(r.sentence, f) for r, f in to_support])
    # A sentence matched to two facts passes M2 if either fact's quotes support it.
    by_sentence: dict[int, list[tuple[Fact, dict[str, Any]]]] = {}
    for r, f in to_support:
        by_sentence.setdefault(id(r), []).append((f, sup[(_bare(r.sentence), f.id)]))
    for r in out:
        got = by_sentence.get(id(r))
        if not got:
            continue
        r.votes["M2"] = {f.id: g["votes"] for f, g in got}
        supported = [f for f, g in got if g["ok"]]
        r.checks["M2"] = "pass" if supported else "fail"
        if not supported and r.ok:
            f = got[0][0]
            r.ok, r.check, r.fact = False, "M2", f.id
            r.reason = f"the quotes for {f.id} do not support it"
            r.quote = fact_quotes(f)
        if supported and r.check == "pass":
            r.fact = supported[0].id
            r.quote = fact_quotes(supported[0])
    return out


def iter_failures(results: Iterable[SentenceResult]) -> list[SentenceResult]:
    return [r for r in results if not r.ok]
