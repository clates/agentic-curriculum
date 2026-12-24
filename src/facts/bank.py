"""The fact bank: built once per topic from allowlisted sources, then checked by code and models.

1. **Sources.** The author model names Wikipedia articles and specialist pages for the topic
   (only the topic and grade go to it); code fetches only allowlisted hosts and stores each page.
2. **Draft.** One call to the author model drafts facts (statement, numbers, exact quotes with
   their source ids) and common misconceptions (each contradicted by a quote, with a word
   pattern code can match).
3. **Code checks.** A fact is kept only if every quote is a substring of its stored page (after
   normalising whitespace and quote marks), every number in the statement is in a quote, and
   its quotes come from at least two publishers.
4. **Model votes.** Both models of the deciding pair must answer yes to "does this quote support
   this statement?" for every quote. Every model in ``models`` votes, so agreement can be shown.

Rejected facts are kept with their reason. A misconception is kept when its quote is found and
its pattern matches neither its own "right" statement nor any verified fact.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from llm.structured import extract_json

from .events import Caller, EventLog
from .sources import FetchError, Source, fetch_source, publishers
from .text import normalise, overlaps, quantities, quote_in
from .votes import (
    DEFAULT_PAIR,
    SMALL_MODELS,
    SUPPORT_SYSTEM,
    SmallModel,
    ask_all,
    support_item,
    yes,
)

BANK_TASK = "fact_bank"
MAX_SOURCE_CHARS = (
    12_000  # per page shown to the drafting model (quotes are checked on the whole page)
)
# The bank model reasons before it answers. Unbounded, it spent 65k tokens ($0.23) on one draft.
# With effort "low" drafts took 6.5k to 18k tokens, but one Moon draft still ran past 32k, as did
# one with a 6k reasoning budget. So: effort "low", room for 40k, and no retry after a cut-off.
BANK_REASONING = {"effort": "low"}
BANK_MAX_TOKENS = 40_000
MIN_PUBLISHERS = 2


# ── what the model drafts ────────────────────────────────────────────────────────────────────


class SourcePlan(BaseModel):
    wikipedia: list[str] = Field(default_factory=list, max_length=8)
    simple_wikipedia: list[str] = Field(default_factory=list, max_length=4)
    urls: list[str] = Field(default_factory=list, max_length=6)
    keywords: list[str] = Field(default_factory=list, max_length=16)


class DraftQuote(BaseModel):
    source: str
    text: str = Field(min_length=8, max_length=600)


class DraftFact(BaseModel):
    id: str
    statement: str = Field(min_length=5, max_length=300)
    numbers: list[str] = Field(default_factory=list)
    quotes: list[DraftQuote] = Field(min_length=1, max_length=4)


class Pattern(BaseModel):
    all: list[list[str]] = Field(min_length=1, max_length=4)
    none: list[list[str]] = Field(default_factory=list, max_length=4)

    @field_validator("all", "none", mode="before")
    @classmethod
    def _flatten(cls, groups: Any) -> Any:
        """A group written with a nested list (["a", ["b", "c"]]) means the same words."""
        if not isinstance(groups, list):
            return groups

        def flat(g: Any) -> list[str]:
            if isinstance(g, str):
                return [g]
            return [w for x in g for w in flat(x)] if isinstance(g, list) else []

        return [flat(g) for g in groups]


class DraftMisconception(BaseModel):
    id: str
    wrong: str
    right: str
    quotes: list[DraftQuote] = Field(min_length=1, max_length=3)
    pattern: Pattern


class BankDraft(BaseModel):
    facts: list[DraftFact] = Field(min_length=1, max_length=60)
    misconceptions: list[DraftMisconception] = Field(default_factory=list, max_length=20)

    @field_validator("misconceptions", mode="before")
    @classmethod
    def _drop_malformed(cls, items: Any) -> Any:
        """One malformed mistake pattern must not cost the whole draft: it is left out."""
        if not isinstance(items, list):
            return items
        ok = []
        for item in items:
            try:
                ok.append(DraftMisconception.model_validate(item))
            except ValidationError:
                continue
        return ok


# ── the bank ────────────────────────────────────────────────────────────────────────────────


@dataclass
class Fact:
    id: str
    statement: str
    numbers: list[str]
    quotes: list[dict[str, Any]]  # {source, text, found, votes: {model: answer}, supported}
    status: str = "draft"  # "verified" or "rejected"
    reasons: list[str] = field(default_factory=list)
    publishers: list[str] = field(default_factory=list)

    @property
    def verified(self) -> bool:
        return self.status == "verified"


@dataclass
class Misconception:
    id: str
    wrong: str
    right: str
    quotes: list[dict[str, Any]]
    pattern: dict[str, list[list[str]]]
    status: str = "draft"
    reasons: list[str] = field(default_factory=list)


@dataclass
class FactBank:
    topic: str
    grade: str
    subject: str
    built_at: str
    sources: list[dict[str, Any]]  # Source.summary()
    facts: list[Fact]
    misconceptions: list[Misconception]
    pair: list[str]
    models: list[str]

    def fact(self, fact_id: str) -> Fact | None:
        return next((f for f in self.facts if f.id == fact_id), None)

    def verified(self) -> list[Fact]:
        return [f for f in self.facts if f.verified]

    def kept_misconceptions(self) -> list[Misconception]:
        return [m for m in self.misconceptions if m.status == "kept"]

    def source(self, source_id: str) -> dict[str, Any] | None:
        return next((s for s in self.sources if s["id"] == source_id), None)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "FactBank":
        return cls(
            **{
                **d,
                "facts": [Fact(**f) for f in d["facts"]],
                "misconceptions": [Misconception(**m) for m in d["misconceptions"]],
            }
        )

    def prompt_block(self) -> str:
        """What the author sees: verified facts by id, and the mistakes it must not make."""
        lines = [f"- {f.id}: {f.statement}" for f in self.verified()]
        mistakes = [f"- {m.wrong} (truth: {m.right})" for m in self.kept_misconceptions()]
        return (
            "FACT BANK (checked against trusted sources; the only real-world facts you may state):\n"
            + "\n".join(lines)
            + (
                "\n\nKNOWN MISTAKES (children's materials often say these; never say them):\n"
                + "\n".join(mistakes)
                if mistakes
                else ""
            )
        )


# ── matching misconception patterns ─────────────────────────────────────────────────────────


def _term_re(term: str) -> re.Pattern:
    t = normalise(term).strip()
    if t.endswith("*"):
        return re.compile(r"\b" + re.escape(t[:-1]) + r"\w*")
    return re.compile(r"\b" + re.escape(t) + r"(?:s|es)?\b")


def pattern_matches(pattern: dict[str, list[list[str]]], sentence: str) -> bool:
    """Every ``all`` group has a word in the sentence and no ``none`` group does."""
    text = normalise(sentence)

    def hit(group: list[str]) -> bool:
        return any(_term_re(t).search(text) for t in group if t.strip())

    groups = pattern.get("all") or []
    return (
        bool(groups)
        and all(hit(g) for g in groups)
        and not any(hit(g) for g in pattern.get("none") or [])
    )


# ── building ────────────────────────────────────────────────────────────────────────────────


def _structured(caller: Caller, messages, model_cls, *, step: str, repairs: int = 1):
    """One call to the bank model, parsed into ``model_cls``, with ``repairs`` retries."""
    msgs = list(messages)
    msgs.append(
        {
            "role": "user",
            "content": "Respond with a single JSON object matching this JSON Schema:\n"
            + json.dumps(model_cls.model_json_schema()),
        }
    )
    last_error = ""
    for attempt in range(repairs + 1):
        res = caller.complete(
            BANK_TASK,
            msgs,
            step=step,
            response_format={"type": "json_object"},
            max_tokens=BANK_MAX_TOKENS,
            extra_body={"reasoning": BANK_REASONING},
            attempt=attempt,
        )
        if caller.log.path:
            raw = caller.log.path.parent / f"{step}.{attempt}.raw.txt"
            raw.write_text(res.text, encoding="utf-8")
        try:
            return model_cls.model_validate(extract_json(res.text))
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_error = str(exc)[:1500]
            caller.log.emit(
                "parse_failed",
                step=step,
                error=last_error[:500],
                chars=len(res.text),
                head=res.text[:300],
            )
            if res.finish_reason == "length":
                break  # a cut-off answer would only be cut off again
            msgs = msgs + [
                {"role": "assistant", "content": res.text},
                {
                    "role": "user",
                    "content": f"That was rejected: {last_error}\nReply with the corrected JSON only.",
                },
            ]
    raise ValueError(f"{step}: no valid {model_cls.__name__}: {last_error}")


def plan_sources(caller: Caller, topic: str, grade: str, subject: str) -> SourcePlan:
    pubs = "\n".join(
        f"- {p.name}: hosts {', '.join(p.hosts)}. {p.note}" for p in publishers(subject)
    )
    prompt = (
        f"A homeschool week for a {grade} child is about: {topic} ({subject}).\n"
        "Name the pages its facts should come from, using ONLY these publishers:\n"
        f"{pubs}\n\n"
        "Give English Wikipedia article titles (up to 6), Simple English Wikipedia titles (up to "
        "3), and up to 4 full https URLs of pages on the other publishers' hosts that you are "
        "confident exist (species accounts, fact sheets). Prefer pages that cover what a child "
        "this age learns about the topic, including the specific animal, object or process a "
        "week would use, and pages that settle common mistakes about it. Specialist pages are what let a fact be checked against two publishers, so give the full 4: for a living thing, the group's account and accounts of one or two common species a week could feature, with their life history (sizes, numbers, times); for a place or object in space or on Earth, the agency's fact sheets. Also give up to 12 \"keywords\": "
        "single words a passage teaching this topic to this child would use (they pick which "
        "paragraphs of long pages to read)."
    )
    return _structured(
        caller, [{"role": "user", "content": prompt}], SourcePlan, step="bank.sources"
    )


def fetch_sources(plan: SourcePlan, subject: str, log: EventLog) -> list[Source]:
    refs = (
        [{"wikipedia": t, "lang": "en"} for t in plan.wikipedia]
        + [{"wikipedia": t, "lang": "simple"} for t in plan.simple_wikipedia]
        + [{"url": u} for u in plan.urls]
    )
    out: list[Source] = []
    seen: set[str] = set()
    for ref in refs:
        sid = f"s{len(out) + 1}"
        try:
            src = fetch_source(ref, subject, source_id=sid)
        except FetchError as exc:
            log.emit("source_failed", ref=ref, error=str(exc)[:300])
            continue
        if src.url in seen or src.sha256 in seen:
            log.emit("source_duplicate", ref=ref, url=src.url)
            continue
        seen.update({src.url, src.sha256})
        out.append(src)
        log.emit("source_fetched", ref=ref, **src.summary())
    return out


DRAFT_TASK = """Draft the fact bank for a homeschool week for a {grade} child. Topic: {topic} ({subject}).

The SOURCES below are the only evidence. Draft {n_min} to {n_max} facts a K-8 week on this topic might use: the core ideas a {grade} child learns, and the specific numbers, sizes, times, stages, foods, body parts, how they work, and places a week's readings would mention. Favour the specific facts a week's readings need (how long, how many, how big, what it eats, how it breathes) over trivia.
Each fact:
- "id": "f01", "f02", ...
- "statement": one short sentence a parent could read to the child, saying only what the quotes say.
- "numbers": every number or amount in the statement, as written in it ("3 to 6 days", "thousands"); [] if none.
- "quotes": 1 to 3 quotes copied CHARACTER FOR CHARACTER from the sources (one sentence or clause each, under 300 characters), each with its source id ("s3"). Code checks that each quote is in its page and that every number in the statement is in a quote.
- A fact must have quotes from at least TWO different publishers (all Wikipedia pages, English and Simple, are ONE publisher). A fact only one publisher states is rejected: draft only facts you can quote from two publishers, and quote both.

Then draft 5 to 10 "misconceptions": mistakes children's books and worksheets often make about this topic. Each:
- "id": "m01", ...; "wrong": the mistaken sentence; "right": the truth;
- "quotes": 1 or 2 exact quotes from the sources that contradict the mistake;
- "pattern": words that together mark the mistake in a sentence: "all" is a list of word groups that must ALL appear in one sentence (any word of a group counts; end a word with * to match its endings), "none" lists groups whose words mean the sentence is right after all. Example for "bats are blind": {{"all": [["bat", "bats"], ["blind"]], "none": [["not blind", "can see"]]}}. Keep patterns tight so a correct sentence does not match.

SOURCES:
{sources}"""


def excerpt(text: str, keywords: list[str], budget: int = MAX_SOURCE_CHARS) -> str:
    """The page's lead and its paragraphs that mention the topic most, in page order."""
    if len(text) <= budget:
        return text
    paras = [p for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    keys = [re.compile(r"\b" + re.escape(k), re.I) for k in keywords]
    # A keyword the page uses everywhere ("frog" on the Frog page) says little: weight each by
    # how rare it is on this page.
    totals = [max(1, len(k.findall(text))) for k in keys]

    def score(p: str) -> float:
        return sum(len(k.findall(p)) / t for k, t in zip(keys, totals, strict=True)) / (
            1 + len(p) / 600
        )

    scored = sorted(range(len(paras)), key=lambda i: (-score(paras[i]), i))
    keep, used = set(), 0
    for i, p in enumerate(paras):  # the lead: up to a quarter of the budget
        if used >= budget // 4:
            break
        keep.add(i)
        used += len(p)
    for i in scored:
        if used >= budget:
            break
        if i not in keep and len(paras[i]) > 60:
            keep.add(i)
            used += len(paras[i])
    return "\n".join(
        paras[i] if i - 1 in keep or i == 0 else "[...]\n" + paras[i] for i in sorted(keep)
    )


def topic_keywords(topic: str, extra: list[str] | None = None) -> list[str]:
    words_ = {w.lower().rstrip("s") for w in re.findall(r"[A-Za-z]{3,}", topic)}
    words_ |= {w.lower().strip() for w in extra or [] if len(w.strip()) >= 3}
    return sorted(words_ - {"the", "and", "for", "from", "with", "into", "about", "their", "what"})


def draft_bank(
    caller: Caller,
    sources: list[Source],
    topic: str,
    grade: str,
    subject: str,
    keywords: list[str] | None = None,
) -> BankDraft:
    blocks = []
    keys = topic_keywords(topic, keywords)
    for s in sources:
        blocks.append(
            f"=== [{s.id}] {s.publisher_name}: {s.title} ({s.url}) ===\n{excerpt(s.text, keys)}"
        )
    prompt = DRAFT_TASK.format(
        grade=grade, topic=topic, subject=subject, n_min=20, n_max=32, sources="\n\n".join(blocks)
    )
    return _structured(caller, [{"role": "user", "content": prompt}], BankDraft, step="bank.draft")


def join_quotes(quotes: list[dict[str, Any]]) -> str:
    return " ... ".join(q["text"].strip() for q in quotes if q.get("found", True))


def _numbers_ok(statement: str, numbers: list[str], quote_texts: list[str]) -> tuple[bool, str]:
    """Every quantity in the statement fits one in a quote (same unit), and every entry of the
    drafted ``numbers`` list is in a quote: its digits as written, or as a quantity."""
    have = [q for t in quote_texts for q in quantities(t)]
    joined = normalise(" ".join(quote_texts)).replace(",", "")
    wanted = quantities(statement)
    for q in wanted:
        if not any(overlaps(q, h) for h in have):
            return False, f"'{q.text}' is not in any quote"
    for n in numbers:
        digits = re.findall(r"\d[\d,]*(?:\.\d+)?", n)
        if digits and all(d.replace(",", "") in joined for d in digits):
            continue
        if not digits and all(any(overlaps(q, h) for h in have) for q in quantities(n)):
            continue
        return False, f"'{n}' is not in any quote"
    count = len(wanted) + len(numbers)
    return True, f"{count} number(s) found in the quotes" if count else "no numbers"


def check_and_vote(
    caller: Caller,
    draft: BankDraft,
    sources: list[Source],
    *,
    pair: tuple[str, str] = DEFAULT_PAIR,
    models: list[SmallModel] | None = None,
    log: EventLog,
) -> tuple[list[Fact], list[Misconception]]:
    by_id = {s.id: s for s in sources}
    models = models or list(SMALL_MODELS.values())
    facts: list[Fact] = []
    for d in draft.facts:
        f = Fact(
            id=d.id,
            statement=d.statement,
            numbers=list(d.numbers),
            quotes=[{"source": q.source, "text": q.text} for q in d.quotes],
        )
        log.emit(
            "fact_drafted", fact=f.id, statement=f.statement, numbers=f.numbers, quotes=f.quotes
        )
        for q in f.quotes:
            src = by_id.get(q["source"])
            q["found"] = bool(src and quote_in(q["text"], src.text))
            q["publisher"] = src.publisher if src else None
            log.emit(
                "fact_check",
                fact=f.id,
                check="quote_found",
                ok=q["found"],
                source=q["source"],
                detail=("found in " + q["source"]) if q["found"] else "not in its page",
            )
        if not all(q["found"] for q in f.quotes):
            f.reasons.append("a quote is not in its source page")
        ok, detail = _numbers_ok(
            f.statement, f.numbers, [q["text"] for q in f.quotes if q["found"]]
        )
        log.emit("fact_check", fact=f.id, check="numbers", ok=ok, detail=detail)
        if not ok:
            f.reasons.append(f"numbers: {detail}")
        f.publishers = sorted({q["publisher"] for q in f.quotes if q["found"] and q["publisher"]})
        ok = len(f.publishers) >= MIN_PUBLISHERS
        log.emit(
            "fact_check",
            fact=f.id,
            check="publishers",
            ok=ok,
            detail=f"{len(f.publishers)} publisher(s): {', '.join(f.publishers) or 'none'}",
        )
        if not ok:
            f.reasons.append(f"quotes from {len(f.publishers)} publisher(s), need {MIN_PUBLISHERS}")
        facts.append(f)

    # Model votes on each fact's found quotes, read together (all models; the pair decides).
    # A quote is often one half of a fact ("tailless amphibian" + "cold blooded"), so asking
    # about each quote alone rejected nearly every fact on the first run.
    voted = [f for f in facts if any(q["found"] for q in f.quotes)]
    answers = ask_all(
        caller,
        models,
        SUPPORT_SYSTEM,
        [support_item(f.statement, join_quotes(f.quotes)) for f in voted],
        step="bank.votes",
        question="support",
    )
    for i, f in enumerate(voted):
        votes = {m.id: answers[m.id][i] for m in models}
        ok = all(yes(votes.get(p)) for p in pair)
        for q in f.quotes:
            if q["found"]:
                q["votes"], q["supported"] = votes, ok
        log.emit("fact_votes", fact=f.id, votes=votes, pair=list(pair), ok=ok)
        if not ok:
            f.reasons.append("the deciding pair did not both say the quotes support it")
        f.status = "rejected" if f.reasons else "verified"
        log.emit(
            "fact_" + f.status,
            fact=f.id,
            statement=f.statement,
            reasons=f.reasons,
            publishers=f.publishers,
        )

    verified_text = [f.statement for f in facts if f.verified] + [
        q["text"] for f in facts if f.verified for q in f.quotes
    ]
    miscs: list[Misconception] = []
    for d in draft.misconceptions:
        m = Misconception(
            id=d.id,
            wrong=d.wrong,
            right=d.right,
            quotes=[{"source": q.source, "text": q.text} for q in d.quotes],
            pattern=d.pattern.model_dump(),
        )
        for q in m.quotes:
            src = by_id.get(q["source"])
            q["found"] = bool(src and quote_in(q["text"], src.text))
        if not any(q["found"] for q in m.quotes):
            m.reasons.append("no contradicting quote found in its page")
        if not pattern_matches(m.pattern, m.wrong):
            m.reasons.append("pattern does not match its own wrong sentence")
        hits = [t for t in [m.right, *verified_text] if pattern_matches(m.pattern, t)]
        if hits:
            m.reasons.append(f"pattern also matches a true sentence: {hits[0][:120]!r}")
        m.status = "rejected" if m.reasons else "kept"
        log.emit(
            "misconception_" + m.status,
            misconception=m.id,
            wrong=m.wrong,
            right=m.right,
            pattern=m.pattern,
            reasons=m.reasons,
        )
        miscs.append(m)
    return facts, miscs


def draft_from_bank(bank: FactBank) -> BankDraft:
    """The draft a bank was built from (to run its checks again without a new draft call)."""
    return BankDraft(
        facts=[
            DraftFact(
                id=f.id,
                statement=f.statement,
                numbers=f.numbers,
                quotes=[DraftQuote(source=q["source"], text=q["text"]) for q in f.quotes],
            )
            for f in bank.facts
        ],
        misconceptions=[
            DraftMisconception(
                id=m.id,
                wrong=m.wrong,
                right=m.right,
                quotes=[DraftQuote(source=q["source"], text=q["text"]) for q in m.quotes],
                pattern=Pattern(**m.pattern),
            )
            for m in bank.misconceptions
        ],
    )


def build_bank(
    caller: Caller,
    topic: str,
    grade: str,
    subject: str = "science",
    *,
    pair: tuple[str, str] = DEFAULT_PAIR,
    models: list[SmallModel] | None = None,
    sources: list[Source] | None = None,
    plan: SourcePlan | None = None,
) -> tuple[FactBank, list[Source]]:
    log = caller.log
    log.emit("bank_start", topic=topic, grade=grade, subject=subject)
    keywords: list[str] = []
    if sources is None:
        plan = plan or plan_sources(caller, topic, grade, subject)
        log.emit("source_plan", **plan.model_dump())
        keywords = plan.keywords
        sources = fetch_sources(plan, subject, log)
    if not sources:
        raise ValueError("no source could be fetched")
    draft = draft_bank(caller, sources, topic, grade, subject, keywords)
    log.emit("draft_input", keywords=topic_keywords(topic, keywords))
    log.emit("draft", facts=len(draft.facts), misconceptions=len(draft.misconceptions))
    facts, miscs = check_and_vote(caller, draft, sources, pair=pair, models=models, log=log)
    bank = FactBank(
        topic=topic,
        grade=grade,
        subject=subject,
        built_at=datetime.now(UTC).isoformat(timespec="seconds"),
        sources=[s.summary() for s in sources],
        facts=facts,
        misconceptions=miscs,
        pair=list(pair),
        models=[m.id for m in (models or SMALL_MODELS.values())],
    )
    log.emit(
        "bank_done",
        topic=topic,
        sources=len(sources),
        drafted=len(facts),
        verified=len(bank.verified()),
        rejected=len(facts) - len(bank.verified()),
        misconceptions_kept=len(bank.kept_misconceptions()),
        misconceptions_rejected=len(miscs) - len(bank.kept_misconceptions()),
    )
    return bank, sources
