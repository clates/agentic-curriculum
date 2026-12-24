"""The fact bank: built for a week's topic and standards from allowlisted sources, then checked.

1. **Sources.** The bank model (Sol) names Wikipedia articles and other publishers' pages for the
   topic and its standards; only the topic, grade and standards go to it. Code fetches only
   allowlisted hosts, and pages that did not load are replaced once.
2. **Draft.** One call drafts facts (statement, exact quotes with their source ids), the ordinary
   supporting ones included, and common misconceptions (each contradicted by a quote, with a word
   pattern code can match).
3. **Code checks.** Every quote must be in its stored page (after normalising whitespace and quote
   marks) and every number in the statement must be in a quote.
4. **Publishers.** A measured or large number, or a surprising claim, needs quotes from two
   publishers. A plain, uncontroversial fact needs one. The rule used is recorded on the fact.
5. **Votes.** The deciding pair must agree the quotes support the statement (tiebreak on a split).

Rejected facts are kept with their reason. A misconception is kept when its quote is found and
its pattern matches neither its own "right" statement nor any verified fact.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from llm.structured import extract_json

from .events import Caller, EventLog
from .sources import PUBLISHERS, FetchError, Source, fetch_source
from .text import normalise, overlaps, quantities, quote_in, telling
from .votes import PLAIN_SYSTEM, SUPPORT_SYSTEM, decide, support_item, yes

BANK_TASK = "fact_bank"
MAX_SOURCE_CHARS = 10_000  # of one page shown to the drafting model
MAX_DRAFT_CHARS = 170_000  # of all pages together (quotes are checked on the whole pages)
# Unbounded reasoning ran to 65k tokens on one proof-of-concept draft (GLM).
BANK_REASONING = {"effort": "low"}
BANK_MAX_TOKENS = 30_000
FACTS_MIN, FACTS_MAX = 45, 65

RULE_TWO = "two publishers"
RULE_ONE = "one publisher (plain fact)"


# ── what the model drafts ────────────────────────────────────────────────────────────────────


class SourcePlan(BaseModel):
    wikipedia: list[str] = Field(default_factory=list)
    simple_wikipedia: list[str] = Field(default_factory=list)
    urls: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)


class DraftQuote(BaseModel):
    source: str
    text: str = Field(min_length=8, max_length=600)


class DraftFact(BaseModel):
    id: str
    statement: str = Field(min_length=5, max_length=400)
    quotes: list[DraftQuote] = Field(min_length=1, max_length=5)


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
    facts: list[DraftFact] = Field(min_length=1, max_length=100)
    misconceptions: list[DraftMisconception] = Field(default_factory=list, max_length=30)

    @field_validator("facts", "misconceptions", mode="before")
    @classmethod
    def _drop_malformed(cls, items: Any, info: Any) -> Any:
        """One malformed entry must not cost the whole draft: it is left out."""
        if not isinstance(items, list):
            return items
        kind = DraftFact if info.field_name == "facts" else DraftMisconception
        ok = []
        for item in items:
            try:
                ok.append(kind.model_validate(item))
            except ValidationError:
                continue
        return ok


# ── the bank ────────────────────────────────────────────────────────────────────────────────


@dataclass
class Fact:
    id: str
    statement: str
    quotes: list[dict[str, Any]]  # {source, text, found, publisher}
    status: str = "draft"  # "verified" or "rejected"
    reasons: list[str] = field(default_factory=list)
    publishers: list[str] = field(default_factory=list)
    rule: str = ""  # RULE_TWO or RULE_ONE: how many publishers it needed
    votes: dict[str, Any] = field(default_factory=dict)  # {question: {model: answer}}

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
    built_at: str
    sources: list[dict[str, Any]]  # Source.summary()
    facts: list[Fact]
    misconceptions: list[Misconception]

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

    def stats(self) -> dict[str, Any]:
        """What the run record keeps about the bank."""
        ok = self.verified()
        reasons: dict[str, int] = {}
        for f in self.facts:
            for r in f.reasons:
                key = r.split(":")[0]
                reasons[key] = reasons.get(key, 0) + 1
        return {
            "sources": len(self.sources),
            "publishers": sorted({s["publisher"] for s in self.sources}),
            "drafted": len(self.facts),
            "verified": len(ok),
            "by_rule": {r: sum(f.rule == r for f in ok) for r in (RULE_TWO, RULE_ONE)},
            "rejected_reasons": reasons,
            "misconceptions": len(self.kept_misconceptions()),
        }

    def prompt_block(self) -> str:
        """What the plan and the week are written from: verified facts and mistakes to avoid."""
        lines = "\n".join(f"- {f.statement}" for f in self.verified())
        mistakes = "\n".join(f"- {m.wrong} (truth: {m.right})" for m in self.kept_misconceptions())
        out = f"{BANK_RULES}\n\nFACT BANK (each checked against trusted sources):\n{lines}"
        if mistakes:
            out += (
                "\n\nKNOWN MISTAKES (children's materials often say these; never say or imply "
                f"them):\n{mistakes}"
            )
        return out


BANK_RULES = """REAL-WORLD FACTS. Everything the week tells the child or the parent about the real world will be checked against the FACT BANK below.
- Build the week's teaching on facts from the bank. Any number, size, date, time, named cause or surprising claim about the real world must come from it, with its meaning, its names for things and its amounts kept. Don't swap in a vaguer, bigger or smaller amount or a broader or different name.
- Feature animals, places and objects the bank has facts about. A fact about one species or place is not a fact about another.
- Ordinary everyday knowledge, story events, instructions, questions and made-up math setups are fine without the bank."""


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


def _brief(topic: str, grade: str, standards: list[str]) -> str:
    lines = "".join(f"\n- {s}" for s in standards)
    return f"Topic: {topic}. Child: {grade}." + (f"\nStandards it teaches:{lines}" if lines else "")


def plan_sources(caller: Caller, topic: str, grade: str, standards: list[str]) -> SourcePlan:
    pubs = "\n".join(f"- {p.name}: hosts {', '.join(p.hosts)}. {p.note}" for p in PUBLISHERS)
    prompt = (
        "Choose the pages a fact checker needs for one homeschool week (five days of readings, "
        f"activities and a parent's guide).\n{_brief(topic, grade, standards)}\n\n"
        f"Use ONLY these publishers:\n{pubs}\n\n"
        "First think what such a week would actually say: the core ideas of the science or social "
        "studies standards, the particular animals, objects, places or processes it would feature, "
        "the ordinary background it would mention in passing, and what children's materials get "
        "wrong about it. Then choose pages that cover all of that. Skip pages about math or "
        "English skills themselves.\nReply with:\n"
        '- "wikipedia": 8 to 10 English Wikipedia article titles, the narrow ones a mistake would '
        "be settled by as well as the broad ones;\n"
        '- "simple_wikipedia": 3 to 5 Simple English Wikipedia titles;\n'
        '- "urls": 10 to 14 full https URLs on the OTHER publishers\' hosts that you are '
        "confident exist, from at least 4 publishers where they fit the topic: a number is only "
        "accepted when two publishers give it, so choose pages that repeat the same core facts;\n"
        '- "keywords": 15 to 25 single words a passage worth reading on those pages would contain.'
    )
    return _structured(
        caller, [{"role": "user", "content": prompt}], SourcePlan, step="bank.sources"
    )


def replace_dead_urls(
    caller: Caller, topic: str, grade: str, standards: list[str], dead: list[str], got: list[str]
) -> list[str]:
    pubs = "\n".join(f"- {p.name}: {', '.join(p.hosts)}. {p.note}" for p in PUBLISHERS)
    prompt = (
        f"Pages for checking the facts of a homeschool week.\n{_brief(topic, grade, standards)}\n\n"
        f"These URLs did not load: {', '.join(dead)}\nThese did: {', '.join(got)}\n\n"
        f'Reply with "urls": up to {len(dead)} different https URLs you are confident exist, on '
        f"these publishers' hosts only (not Wikipedia):\n{pubs}"
    )
    plan = _structured(
        caller, [{"role": "user", "content": prompt}], SourcePlan, step="bank.sources", repairs=0
    )
    return plan.urls[: len(dead)]


def fetch_sources(refs: list[dict[str, str]], log: EventLog, have: list[Source]) -> list[str]:
    """Fetch ``refs`` side by side and add the new pages to ``have``; returns the URLs that did
    not load."""

    def get(ref: dict[str, str]) -> Source | str:
        try:
            return fetch_source(ref, source_id="")
        except (FetchError, ValueError) as exc:  # ValueError: a malformed URL or reply
            return str(exc)[:300]

    dead = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for ref, got in zip(refs, pool.map(get, refs), strict=True):
            if isinstance(got, str):
                log.emit("source_failed", ref=ref, error=got)
                if ref.get("url"):
                    dead.append(ref["url"])
                continue
            if any(got.url == s.url or got.sha256 == s.sha256 for s in have):
                continue
            got.id = f"s{len(have) + 1}"
            have.append(got)
            log.emit("source_fetched", ref=ref, **got.summary())
    return dead


def gather_sources(
    caller: Caller, topic: str, grade: str, standards: list[str]
) -> tuple[list[Source], list[str]]:
    """The pages the bank model chose, and the keywords for reading them."""
    plan = plan_sources(caller, topic, grade, standards)
    caller.log.emit("source_plan", **plan.model_dump())
    refs = [{"wikipedia": t, "lang": "en"} for t in plan.wikipedia[:10]]
    refs += [{"wikipedia": t, "lang": "simple"} for t in plan.simple_wikipedia[:5]]
    refs += [{"url": u} for u in plan.urls[:14]]
    sources: list[Source] = []
    dead = fetch_sources(refs, caller.log, sources)
    if dead:
        try:
            more = replace_dead_urls(
                caller, topic, grade, standards, dead, [s.url for s in sources]
            )
            fetch_sources([{"url": u} for u in more if u not in dead], caller.log, sources)
        except ValueError:
            pass  # logged as parse_failed; the pages that did load are enough to go on
    return sources, plan.keywords


DRAFT_TASK = """Draft the fact bank a homeschool week will be written from and checked against.
{brief}

The SOURCES below are the only evidence. Write {n_min} to {n_max} facts covering what a week on this topic and these standards would actually say:
- the core ideas the standards name, each step or part of them, and the correct names for things;
- ordinary supporting facts the readings, activities and answers will mention in passing, however obvious (body parts and how many, what a thing is made of, where it lives, what it eats, what it looks like, what it does, how it differs from the things children confuse it with);
- the specific numbers, sizes, times and dates a week would use, for the particular animals, places or objects it would feature.
No trivia. Each fact:
- "id": "f01", "f02", ...
- "statement": one short sentence saying only what the quotes say, about the thing the quotes are about.
- "quotes": 1 to 3 quotes copied CHARACTER FOR CHARACTER from the sources (the shortest clause that proves it, under 250 characters, never joined with "..."), each {{"source": "s3", "text": "..."}}. Code checks that each quote is in its page and that every number in the statement is in a quote.
- A statement with a measured or large number, or a surprising one, needs quotes from TWO different publishers that both give it (all Wikipedia pages are one publisher). Look for the second one; if there is none, leave the number out of the statement. A plain, uncontroversial fact needs one quote.

Then write 10 to 15 "misconceptions": what children's books, worksheets and story characters most often get wrong about exactly this topic, above all mix-ups of two related things, wrong names or groups for things, wrong causes, and wrong amounts or times. Each:
- "id": "m01", ...; "wrong": the mistaken sentence; "right": the truth;
- "quotes": 1 or 2 exact quotes from the sources that show the mistake is wrong;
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
    standards: list[str],
    keywords: list[str],
) -> BankDraft:
    keys = topic_keywords(topic, keywords)
    budget = min(MAX_SOURCE_CHARS, MAX_DRAFT_CHARS // max(1, len(sources)))
    blocks = [
        f"=== [{s.id}] {s.publisher_name}: {s.title} ===\n{excerpt(s.text, keys, budget)}"
        for s in sources
    ]
    prompt = DRAFT_TASK.format(
        brief=_brief(topic, grade, standards),
        n_min=FACTS_MIN,
        n_max=FACTS_MAX,
        sources="\n\n".join(blocks),
    )
    return _structured(caller, [{"role": "user", "content": prompt}], BankDraft, step="bank.draft")


def join_quotes(quotes: list[dict[str, Any]]) -> str:
    return " ... ".join(q["text"].strip() for q in quotes if q.get("found", True))


def _missing_number(statement: str, quotes: list[str]) -> str | None:
    """The first quantity in the statement that fits none in the quotes (same unit), or None."""
    have = [q for t in quotes for q in quantities(t)]
    for q in quantities(statement):
        if not any(overlaps(q, h) for h in have):
            return q.text
    return None


def needs_two(statement: str) -> bool:
    """A measured amount, a share, a vague amount or a large count ("four legs" is plain)."""
    return any(telling(q) or q.vague for q in quantities(statement))


def _backed(fact: Fact) -> bool:
    """For a number: two publishers whose own quotes each give every number of the statement."""
    by_pub: dict[str, list[str]] = {}
    for q in fact.quotes:
        if q["found"]:
            by_pub.setdefault(q["publisher"], []).append(q["text"])
    return sum(_missing_number(fact.statement, texts) is None for texts in by_pub.values()) >= 2


def check_and_vote(
    caller: Caller, draft: BankDraft, sources: list[Source]
) -> tuple[list[Fact], list[Misconception]]:
    log = caller.log
    by_id = {s.id: s for s in sources}

    def found(quotes: list[DraftQuote]) -> list[dict[str, Any]]:
        out = []
        for q in quotes:
            src = by_id.get(q.source)
            ok = bool(src and quote_in(q.text, src.text))
            pub = src.publisher if src else None
            out.append({"source": q.source, "text": q.text, "found": ok, "publisher": pub})
        return out

    facts: list[Fact] = []
    for d in draft.facts:
        f = Fact(id=d.id, statement=d.statement, quotes=found(d.quotes))
        good = [q for q in f.quotes if q["found"]]
        f.publishers = sorted({q["publisher"] for q in good})
        if not good:
            f.reasons.append("no quote is in its source page")
        elif miss := _missing_number(f.statement, [q["text"] for q in good]):
            f.reasons.append(f"number not in any quote: {miss}")
        facts.append(f)

    # The pair reads a fact's found quotes together: one quote is often half of a fact.
    voted = [f for f in facts if not f.reasons]
    items = [support_item(f.statement, join_quotes(f.quotes)) for f in voted]
    for f, (ok, votes) in zip(
        voted,
        decide(caller, SUPPORT_SYSTEM, items, yes, step="bank.votes", question="support"),
        strict=True,
    ):
        f.votes["support"] = votes
        if not ok:
            f.reasons.append("the pair did not agree that the quotes support it")

    # Which rule applies: code settles numbers; the pair says what is plain.
    single = [f for f in voted if not f.reasons and not needs_two(f.statement)]
    single = [f for f in single if len(f.publishers) < 2]
    plain: set[str] = set()
    for f, (ok, votes) in zip(
        single,
        decide(
            caller,
            PLAIN_SYSTEM,
            [f.statement for f in single],
            lambda a: a.startswith("plain"),
            step="bank.votes",
            question="plain",
            batch=20,
        ),
        strict=True,
    ):
        f.votes["plain"] = votes
        if ok:
            plain.add(f.id)
    for f in facts:
        f.rule = RULE_ONE if f.id in plain else RULE_TWO
        if not f.reasons and f.rule == RULE_TWO:
            if len(f.publishers) < 2:
                f.reasons.append("one publisher only, and it needs two")
            elif needs_two(f.statement) and not _backed(f):
                f.reasons.append("one publisher only gives its number, and it needs two")
        f.status = "rejected" if f.reasons else "verified"
        log.emit("fact_" + f.status, **asdict(f))

    verified_text = [f.statement for f in facts if f.verified] + [
        q["text"] for f in facts if f.verified for q in f.quotes if q["found"]
    ]
    miscs: list[Misconception] = []
    for d in draft.misconceptions:
        m = Misconception(
            id=d.id,
            wrong=d.wrong,
            right=d.right,
            quotes=found(d.quotes),
            pattern=d.pattern.model_dump(),
        )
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


def build_bank(
    caller: Caller, topic: str, grade: str, standards: list[str]
) -> tuple[FactBank, list[Source]]:
    """The checked bank and the whole pages it came from. Raises ValueError when no page loads or
    no draft parses, and whatever the caller raises."""
    log = caller.log
    sources, keywords = gather_sources(caller, topic, grade, standards)
    if not sources:
        raise ValueError("no source could be fetched")
    draft = draft_bank(caller, sources, topic, grade, standards, keywords)
    facts, miscs = check_and_vote(caller, draft, sources)
    bank = FactBank(
        topic=topic,
        grade=grade,
        built_at=datetime.now(UTC).isoformat(timespec="seconds"),
        sources=[s.summary() for s in sources],
        facts=facts,
        misconceptions=miscs,
    )
    log.emit("bank_done", topic=topic, **bank.stats())
    return bank, sources


# ── keeping a bank ──────────────────────────────────────────────────────────────────────────


def bank_folder(topic: str, grade: str, standards: list[str]) -> Path | None:
    """Where ``FACT_BANK_DIR`` keeps the bank for this topic, grade and standards (None when it
    is not set). The same request then reuses its bank, which costs more than any other fact step.
    A bank holds no child's data."""
    root = os.environ.get("FACT_BANK_DIR")
    if not root:
        return None
    key = json.dumps([normalise(topic), normalise(grade), sorted(standards)])
    return Path(root) / hashlib.sha256(key.encode()).hexdigest()[:16]


def save_bank(folder: Path, bank: FactBank, sources: list[Source]) -> None:
    (folder / "sources").mkdir(parents=True, exist_ok=True)
    for s in sources:
        (folder / "sources" / f"{s.id}.txt").write_text(s.text, encoding="utf-8")
    text = json.dumps(bank.to_dict(), indent=1, ensure_ascii=False)
    (folder / "bank.json").write_text(text, encoding="utf-8")


def load_bank(folder: Path) -> tuple[FactBank, list[Source]]:
    bank = FactBank.from_dict(json.loads((folder / "bank.json").read_text(encoding="utf-8")))
    sources = []
    for s in bank.sources:
        fields = {k: v for k, v in s.items() if k != "chars"}
        text = (folder / "sources" / f"{s['id']}.txt").read_text(encoding="utf-8")
        sources.append(Source(**fields, text=text))
    return bank, sources
