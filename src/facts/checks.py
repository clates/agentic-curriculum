"""Checks every sentence of a week against the fact bank and its source pages.

Each sentence that says something about the real world ends as one of three results:

* ``contradicted``: it disagrees with a bank fact, a source quote or a known mistake. It must be
  fixed.
* ``unsupported``: the bank does not cover it. ``send`` is true only when it is specific or
  checkable (a number, a named cause, a surprising claim) and the source pages are silent on it
  too; plain common knowledge is recorded and passes.
* ``ok``.

Raising a suspicion is loose; confirming it is strict and needs evidence. That keeps false alarms
down without losing errors:

1. The pair sorts sentences: a claim about the real world, or story, instruction or label. Either
   model saying "claim" is enough.
2. Two models (``HUNTERS``) read every page in order and name what an expert would correct, with
   the Wikipedia article that settles it. A model's own knowledge may raise a suspicion but never
   decides one.
3. The pair judges each claim against the whole bank. Code adds C3, a number that fits none the
   matched fact gives for the same thing, and C4, a known-mistake pattern.
4. A specific claim the bank does not cover is looked up in the stored source pages. For a
   suspicion from step 2, the named article is fetched too if it is not stored yet.
5. Every suspicion goes back with its evidence and its page as one question: is the sentence
   really false? Only a yes from the pair (or the tiebreak model, when they split) makes it
   ``contradicted``.

Answers are cached by sentence and what comes before it, so a repair re-asks only what changed.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Callable

from .bank import Fact, FactBank, Misconception, join_quotes, pattern_matches
from .events import Caller
from .sources import FetchError, Source, fetch_source
from .text import content_stems, normalise, numbers_conflict, sentences, unbacked_number, words
from .votes import (
    CLAIM_SYSTEM,
    CONFIRM_SYSTEM,
    HUNT_SYSTEM,
    HUNT_TASK,
    HUNTERS,
    JUDGE_SYSTEM,
    LOOKUP_SYSTEM,
    PAIR,
    SmallModel,
    ask_all,
    decide,
)

CONTRADICTED, UNSUPPORTED, OK = "contradicted", "unsupported", "ok"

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
    "schema_version",
    "arc",  # the week's summary arc is not printed
    "html_title",
    "grade_band",
    "theme",
}
MIN_WORDS = 4
PASSAGE_CHARS = 450
PASSAGES = 5  # shown per looked-up sentence
EVIDENCE = 5  # passages shown for a suspicion the pair raised from its own knowledge
MAX_FETCHED = 15  # articles read for suspicions, per week


@dataclass
class Sentence:
    where: str  # JSON pointer of the field
    text: str
    label: str  # "Tuesday · Pip Breathes", "guide Tuesday", "prep check"
    before: str = ""  # up to two sentences before it in the same field
    asks: bool = False  # a question: it states nothing, but can still take a mistake for granted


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


def all_text(doc: dict[str, Any]) -> list[tuple[str, str]]:
    """(JSON pointer, text) of every string the week prints, in order."""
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


def text_fields(doc: dict[str, Any]) -> list[tuple[str, str]]:
    return [(p, t) for p, t in all_text(doc) if len(words(t)) >= MIN_WORDS]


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
    """Every sentence the week prints, in order."""
    out = []
    for ptr, text in text_fields(doc):
        label = _label(doc, ptr)
        parts = sentences(text)
        for i, s in enumerate(parts):
            if len(words(s)) >= MIN_WORDS:
                asks = s.rstrip(" \"')").endswith("?")
                out.append(Sentence(ptr, s, label, " ".join(parts[max(0, i - 2) : i]), asks))
    return out


def week_about(doc: dict[str, Any]) -> str:
    """What the week is about and who tells it: "it" on a page is often the narrator."""
    parts = [str(doc.get(k) or "") for k in ("title", "theme", "narrator", "arc")]
    return " | ".join(p for p in parts if p)[:900]


def week_subject(doc: dict[str, Any]) -> str:
    """The week's title and narrator: the few words that say which kind of thing it is about."""
    return f"{doc.get('title') or ''} {doc.get('narrator') or ''}"[:200]


def _page(ptr: str) -> str:
    m = re.match(r"/days/\d+/worksheets/\d+|/teacher_guide/days/\d+|/[^/]+", ptr)
    return m.group(0) if m else ptr


def page_context(doc: dict[str, Any], s: Sentence, before: int = 700, after: int = 300) -> str:
    """The sentence marked >>> <<< in the text of its page."""
    page = _page(s.where)
    fields = [(p, t) for p, t in all_text(doc) if _page(p) == page]
    at = next((i for i, (p, _) in enumerate(fields) if p == s.where), None)
    if at is None or s.text not in fields[at][1]:
        return f">>>{s.text}<<<"
    head, tail = fields[at][1].split(s.text, 1)
    lead = "\n".join([t for _, t in fields[:at]] + [head])[-before:]
    rest = "\n".join([tail] + [t for _, t in fields[at + 1 :]])[:after]
    return f"{lead}>>>{s.text}<<<{rest}"


def bare(s: str) -> str:
    return normalise(s).strip(" .!?\"'")


def _key(s: Sentence) -> tuple[str, str]:
    return bare(s.text), bare(s.before)


def _item(s: Sentence) -> str:
    return f"{s.text} (after: {s.before})" if s.before else s.text


# ── looking a claim up in the source pages ──────────────────────────────────────────────────


class Passages:
    """The source pages cut into short passages, ranked by the rare words they share with a
    sentence."""

    def __init__(self, sources: list[Source]) -> None:
        self.items: list[tuple[str, str]] = []  # (page title, text)
        self.stems: list[frozenset[str]] = []
        self.idf: dict[str, float] = {}
        self.add(sources)

    def add(self, sources: list[Source]) -> None:
        for s in sources:
            for para in s.text.split("\n"):
                chunk = ""
                for sent in sentences(para):
                    if chunk and len(chunk) + len(sent) > PASSAGE_CHARS:
                        self.items.append((s.title, chunk))
                        chunk = ""
                    chunk = f"{chunk} {sent}".strip()
                if len(chunk) > 30:
                    self.items.append((s.title, chunk[: 2 * PASSAGE_CHARS]))
        self.stems += [content_stems(t) for _, t in self.items[len(self.stems) :]]
        seen = Counter(w for st in self.stems for w in st)
        self.idf = {w: math.log(1 + len(self.items) / n) for w, n in seen.items()}

    def find(self, text: str, near: str = "", n: int = PASSAGES) -> list[tuple[str, str]]:
        """The ``n`` best passages for ``text``; ``near`` (what comes before it, so what "it"
        is) counts less."""
        want = content_stems(text)
        also = content_stems(near) - want
        scored = []
        for i, st in enumerate(self.stems):
            hit = sum(self.idf[w] for w in want & st)
            if hit:
                hit += 0.4 * sum(self.idf[w] for w in also & st)
                scored.append((-hit / (1 + len(st) / 40), i))
        return [self.items[i] for _, i in sorted(scored)[:n]]


# ── results ─────────────────────────────────────────────────────────────────────────────────


@dataclass
class SentenceResult:
    where: str
    label: str
    sentence: str
    result: str = OK  # contradicted, unsupported or ok
    send: bool = False  # goes to the writer for repair
    reason: str = ""
    evidence: str = ""  # the fact, mistake or passage it was weighed against, with its quotes
    fact: str | None = None  # the bank fact it is about, when there is one
    raised_by: list[str] = field(default_factory=list)  # who suspected it: a model, C3 or C4
    votes: dict[str, Any] = field(default_factory=dict)


@dataclass
class Report:
    results: list[SentenceResult]  # one per real-world claim
    counts: dict[str, int]

    @property
    def failing(self) -> list[SentenceResult]:
        return [r for r in self.results if r.send]

    def of(self, result: str) -> list[SentenceResult]:
        return [r for r in self.results if r.result == result]

    def to_dict(self) -> dict[str, Any]:
        return {"counts": self.counts, "results": [asdict(r) for r in self.results]}


def _tail(answer: str) -> str:
    return answer.split(":", 1)[1].strip() if ":" in answer else ""


@dataclass
class _Row:
    """One sentence on its way through the steps."""

    s: Sentence
    r: SentenceResult
    evidence: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)  # what is said to be wrong
    titles: list[str] = field(default_factory=list)  # articles named to settle it
    loose_number: bool = False  # it gives an amount that no fact it matches gives


class FactChecker:
    def __init__(
        self,
        caller: Caller,
        bank: FactBank,
        sources: list[Source] | None = None,
        *,
        step: str = "checks",
        fetch: Callable[[str], Source | None] | None = None,
    ) -> None:
        self.caller, self.bank, self.step = caller, bank, step
        self.sources = list(sources or [])
        self.passages = Passages(self.sources)
        self.fetch = fetch or fetch_article
        self.fetched: dict[str, Source | None] = {}  # articles read for a suspicion, by title
        self._claims: dict[tuple[str, str], bool] = {}
        self._hunted: dict[tuple[str, str], list[tuple[str, str, str]]] = {}
        self._judged: dict[tuple[str, str], SentenceResult] = {}

    # ── evidence ──

    def _fact_evidence(self, f: Fact) -> str:
        return f'{f.statement} "{join_quotes(f.quotes)}"'

    def _mistake_evidence(self, m: Misconception) -> str:
        return f'{m.right} "{join_quotes(m.quotes)}"'

    def _header(self, quotes: bool = True) -> str:
        shown = self._fact_evidence if quotes else (lambda f: f.statement)
        facts = "\n".join(f"{f.id}: {shown(f)}" for f in self.bank.verified())
        wrong = "\n".join(
            f'{m.id}: MISTAKE "{m.wrong}" TRUTH: {m.right}' for m in self.bank.kept_misconceptions()
        )
        return f"FACT BANK:\n{facts}\n\nKNOWN MISTAKES:\n{wrong}"

    # ── the steps ──

    def _ask_pair(self, system: str, items: list[str], question: str, **kw: Any) -> list[dict]:
        got = ask_all(self.caller, PAIR, system, items, step=self.step, question=question, **kw)
        return [{m.id: got[m.id][i] for m in PAIR} for i in range(len(items))]

    def _sort(self, found: list[Sentence]) -> None:
        """Step 1: which sentences are claims. An unanswered one counts as a claim."""
        todo = {_key(s): s for s in found if not s.asks and _key(s) not in self._claims}
        items = [f"[{s.label}] {_item(s)}" for s in todo.values()]
        votes = self._ask_pair(CLAIM_SYSTEM, items, "claim", batch=25)
        for k, v in zip(todo, votes, strict=True):
            self._claims[k] = any(a is None or a.startswith("fact") for a in v.values())

    def _hunt(self, found: list[Sentence], about: str) -> None:
        """Step 2: every sentence in print order, so each is read in its page."""
        todo = [s for s in found if _key(s) not in self._hunted]
        header = f"THE WEEK: {about}\n\n{self._header(quotes=False)}"
        items = [f"[{s.label}] {s.text}" for s in todo]
        for s in todo:
            self._hunted.setdefault(_key(s), [])

        def read(hunter: tuple[SmallModel, int]) -> list[str | None]:
            model, batch = hunter
            return ask_all(
                self.caller,
                (model,),
                HUNT_SYSTEM,
                items,
                step=self.step,
                question="hunt",
                batch=batch,
                header=header,
                sparse=True,
                task=HUNT_TASK,
            )[model.id]

        with ThreadPoolExecutor(max_workers=len(HUNTERS)) as pool:
            for (model, _), answers in zip(HUNTERS, pool.map(read, HUNTERS), strict=True):
                for s, a in zip(todo, answers, strict=True):
                    truth, _, title = (a or "").partition("||")
                    if truth.strip():
                        self._hunted[_key(s)].append((model.id, truth.strip(), title.strip()))

    def _judge(self, rows: list[_Row], about: str) -> None:
        """Step 3: each claim against the bank."""
        header = f"THE WEEK: {about}\n\n{self._header()}"
        verdicts = self._ask_pair(
            JUDGE_SYSTEM, [_item(x.s) for x in rows], "judge", batch=20, header=header
        )
        mistakes = {m.id: m for m in self.bank.kept_misconceptions()}
        for x, v in zip(rows, verdicts, strict=True):
            x.r.votes["judge"] = v
            cited: list[str] = []
            for who, a in v.items():
                a = a or ""
                named = re.findall(r"\b[fm]\d+\b", a.split(":", 1)[0])
                facts = [f for f in map(self.bank.fact, named) if f is not None and f.verified]
                cited += [f.statement for f in facts]
                for f in facts:
                    x.r.fact = x.r.fact or f.id
                    clash = numbers_conflict(x.s.text, f.statement)
                    if clash and "C3" not in x.r.raised_by:
                        self._raise(x, "C3", clash, self._fact_evidence(f))
                if a.startswith("contradicted"):
                    ev = [self._fact_evidence(f) for f in facts]
                    ev += [self._mistake_evidence(mistakes[i]) for i in named if i in mistakes]
                    if ev:
                        self._raise(x, who, _tail(a), *ev)
            # A fact about the subject does not back an amount it never gives: look that up.
            x.loose_number = unbacked_number(x.s.text, cited)
            if x.loose_number or not any((a or "").startswith("supported") for a in v.values()):
                x.r.result = UNSUPPORTED

    @staticmethod
    def _raise(x: _Row, who: str, why: str, *evidence: str) -> None:
        if who not in x.r.raised_by:
            x.r.raised_by.append(who)
        if why:
            x.flags.append(why)
        x.evidence.extend(evidence)

    def _read_articles(self, rows: list[_Row]) -> None:
        """Fetch the articles named for suspicions, once each, and add them to the passages."""
        have = {normalise(s.title) for s in self.sources} | set(self.fetched)
        named = Counter(normalise(t) for x in rows for t in x.titles if t)
        want = [t for t, _ in named.most_common() if t not in have]
        want = want[: max(0, MAX_FETCHED - len(self.fetched))]
        if not want:
            return
        with ThreadPoolExecutor(max_workers=8) as pool:
            for title, src in zip(want, pool.map(self.fetch, want), strict=True):
                self.fetched[title] = src
                self.caller.log.emit("article", title=title, ok=src is not None)
                if src is not None and all(src.url != s.url for s in self.sources):
                    self.sources.append(src)
                    self.passages.add([src])

    def _look_up(self, rows: list[_Row], about: str, subject: str) -> None:
        """Step 4: a claim the bank does not cover, against the pages themselves."""
        asked = []
        for x in rows:
            found = self.passages.find(x.s.text, f"{x.s.before} {subject}")
            if found:
                asked.append((x, found))
            else:
                x.r.send, x.r.reason = self._specific(x.r), "no source covers it"
        items = [
            f"SENTENCE: {_item(x.s)}\n   PASSAGES:\n"
            + "\n".join(f"   {chr(97 + k)}) {t}" for k, (_, t) in enumerate(found))
            for x, found in asked
        ]
        votes = self._ask_pair(LOOKUP_SYSTEM, items, "lookup", batch=6, header=f"THE WEEK: {about}")
        for (x, found), v in zip(asked, votes, strict=True):
            x.r.votes["lookup"] = v
            answers = [a or "" for a in v.values()]
            for who, a in v.items():
                hit = re.match(r"contradicted\W+(?:passage\W+)?([a-z])\b", a or "")
                k = ord(hit.group(1)) - 97 if hit else -1
                if 0 <= k < len(found):
                    self._raise(x, who, _tail(a), f'{found[k][0]}: "{found[k][1]}"')
            backed = sum(a.startswith("supported") for a in answers)
            if backed == len(answers):
                x.r.result, x.r.evidence = OK, "source pages"
            elif backed:
                x.r.reason = "not in the bank; one of two models found it in the sources"
            else:
                x.r.send, x.r.reason = self._specific(x.r), "no source covers it"

    @staticmethod
    def _specific(r: SentenceResult) -> bool:
        """Both models called it a checkable claim (or a wrong one), not common knowledge."""
        return all(not (a or "").startswith("common") for a in r.votes["judge"].values())

    def _confirm(self, rows: list[_Row], doc: dict[str, Any], about: str) -> None:
        """Step 5: is each suspected sentence really false, read on its page?"""
        suspects = [x for x in rows if x.evidence]
        items = []
        for x in suspects:
            x.r.evidence = " | ".join(dict.fromkeys(x.evidence))
            flags = "; ".join(dict.fromkeys(x.flags))
            items.append(
                f"PAGE ({x.s.label}): {page_context(doc, x.s)}\n   FLAG: {flags}\n"
                f"   EVIDENCE: {x.r.evidence}"
            )
        decided = decide(
            self.caller,
            CONFIRM_SYSTEM,
            items,
            lambda a: a.startswith("false"),
            step=self.step,
            question="confirm",
            batch=5,
            header=f"THE WEEK: {about}",
        )
        for x, (false, votes) in zip(suspects, decided, strict=True):
            x.r.votes["confirm"] = votes
            if false:
                x.r.result, x.r.send = CONTRADICTED, True
                why = [_tail(a) for a in votes.values() if a and a.startswith("false")]
                x.r.reason = next((w for w in why if w), "; ".join(x.flags))
            else:  # looked at with evidence and judged fair: nothing left to repair
                x.r.send, x.r.reason = False, "suspected, then judged fair"

    def check(self, doc: dict[str, Any]) -> Report:
        """Every sentence of a week (a WeekDoc as JSON)."""
        found = week_sentences(doc)
        about, subject = week_about(doc), week_subject(doc)
        with ThreadPoolExecutor(max_workers=2) as pool:  # steps 1 and 2 do not need each other
            for step in [pool.submit(self._sort, found), pool.submit(self._hunt, found, about)]:
                step.result()
        rows: dict[tuple[str, str], _Row] = {}
        for s in found:
            k = _key(s)
            if k in rows or k in self._judged or not (self._claims.get(k) or self._hunted[k]):
                continue
            x = rows[k] = _Row(s, SentenceResult(s.where, s.label, s.text))
            for who, truth, title in self._hunted[k]:
                self._raise(x, who, truth)
                x.titles.append(title)
            for m in self.bank.kept_misconceptions():
                if pattern_matches(m.pattern, s.text):
                    self._raise(x, "C4", f"known mistake: {m.wrong}", self._mistake_evidence(m))
        claims = [x for x in rows.values() if self._claims.get(_key(x.s))]
        self._judge(claims, about)
        unsure = [x for x in claims if x.r.result == UNSUPPORTED]
        self._look_up(
            [x for x in unsure if x.loose_number or not self._all_common(x)], about, subject
        )
        hunted = [x for x in rows.values() if x.titles]
        self._read_articles(hunted)
        for x in hunted:
            query = " ".join([x.s.text, *x.flags, *x.titles])
            x.evidence += [f'{t}: "{p}"' for t, p in self.passages.find(query, subject, EVIDENCE)]
        self._confirm(list(rows.values()), doc, about)
        self._judged.update({k: x.r for k, x in rows.items()})

        results = []
        for s in found:
            r = self._judged.get(_key(s))
            if r is not None:
                results.append(replace(r, where=s.where, label=s.label, sentence=s.text))
        counts = {
            "sentences": len(found),
            "claims": sum(bool(self._claims.get(_key(s))) for s in found),
            "suspected": sum(bool(r.raised_by) for r in results),
            **{k: sum(r.result == k for r in results) for k in (CONTRADICTED, UNSUPPORTED, OK)},
            "unsupported_sent": sum(r.send and r.result == UNSUPPORTED for r in results),
        }
        self.caller.log.emit("check_done", **counts)
        return Report(results, counts)

    @staticmethod
    def _all_common(x: _Row) -> bool:
        return all((a or "").startswith("common") for a in x.r.votes["judge"].values())


def fetch_article(title: str) -> Source | None:
    try:
        src = fetch_source({"wikipedia": title, "lang": "en"}, source_id=f"w:{title}")
    except (FetchError, ValueError):
        return None
    return None if "may refer to" in src.text[:300] else src  # a disambiguation page
