"""Small-model questions with one-word answers, batched: support, claim, match.

Every call is temperature 0 and answers a tiny JSON object keyed by item number, e.g.
``{"1": "yes", "2": "no"}``. The reasoning setting is per model, measured on 23 December 2026:
Mistral 5 Nano and GLM 5.3 Flash refuse to turn reasoning off (HTTP 400), so they get the
lowest effort; Gemma answers well with it off; DeepSeek v4.1 Flash with it off answers "yes" to
everything, so it gets low effort. A batch that cannot be parsed leaves its items unanswered
(``None``), which the checks treat as "no answer", never as "yes".
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from llm.errors import LLMError
from llm.structured import extract_json

from .events import Caller, OutOfCredit, SpendCapReached

VOTE_TASK = "fact_vote"
ESCALATE_TASK = "fact_escalate"


@dataclass(frozen=True)
class SmallModel:
    id: str
    label: str
    family: str
    reasoning: dict[str, Any]


SMALL_MODELS: dict[str, SmallModel] = {
    m.id: m
    for m in (
        SmallModel(
            "mistralai/mistral-5-nano",
            "Mistral 5 Nano",
            "mistral",
            {"effort": "minimal", "exclude": True},
        ),
        SmallModel("google/gemma-4-26b-a4b-it", "Gemma 4 26B", "google", {"enabled": False}),
        SmallModel(
            "z-ai/glm-5.3-flash", "GLM 5.3 Flash", "glm", {"effort": "low", "exclude": True}
        ),
        SmallModel(
            "deepseek/deepseek-v4.1-flash-1214",
            "DeepSeek v4.1 Flash",
            "deepseek",
            {"effort": "low", "exclude": True},
        ),
    )
}
ESCALATION_MODEL = SmallModel(
    "anthropic/claude-haiku-5.5",
    "Claude Haiku 5.5",
    "anthropic",
    {"effort": "low", "exclude": True},
)
# The pair whose votes decide. Both are from families other than the author's (GLM).
DEFAULT_PAIR = ("google/gemma-4-26b-a4b-it", "mistralai/mistral-5-nano")

SUPPORT_SYSTEM = """You are a strict fact checker for children's worksheets. For each numbered item, decide whether the QUOTE, taken as the whole truth, fully supports the STATEMENT as a child would read it.
Answer "no" when:
- the statement calls something by a different name than the quote does, even a related one (a broader or narrower group, a different substance, a different body part);
- an amount, size, time or count in the statement does not fit the quote's numbers, including vague words such as "several", "many" or "dozens";
- the statement makes a claim the quote does not make. Plain background (that a mother bird lays the eggs) and harmless describing words that change no fact (a "long" tail, a "tiny" egg, a "green" pond) are fine; a different name for a thing is not.
Otherwise answer "yes".

Examples from other topics:
- STATEMENT: Spiders are insects. QUOTE: "Spiders are arachnids, not insects." -> no
- STATEMENT: A whale breathes water through its blowhole. QUOTE: "Whales breathe air through blowholes on top of their heads." -> no
- STATEMENT: A hummingbird lays dozens of eggs. QUOTE: "The female usually lays two eggs." -> no
- STATEMENT: An octopus has eight arms. QUOTE: "Octopuses have eight arms." -> yes
- STATEMENT: A cheetah can run about 60 miles an hour. QUOTE: "Cheetahs reach 100 to 120 km/h (62 to 75 mph)." -> yes

Reply with JSON only, one key per item, like {"1":"yes","2":"no"}."""

CLAIM_SYSTEM = """You sort the sentences of a children's homeschool week. For each numbered sentence answer one word:
- "fact": it tells the reader something about the real world that they could learn as true: how real animals, plants, bodies, places, the sky or things work, what they are, real sizes, times and numbers. A story character saying it about themself still counts when it teaches how the real thing works ("My gills let me breathe under water" is fact).
- "story": only events, feelings or speech of the story's characters, with nothing a reader learns about the real world ("Pip hopped onto a lily pad and smiled").
- "instruction": tells the child or parent what to do.
- "question": asks something.
- "other": a label, a list of words, a math problem's setup, a title.
Sentences are grouped by the page they come from, so earlier sentences give context.
Reply with JSON only, one key per sentence, like {"1":"fact","2":"story"}."""

MATCH_SYSTEM = """You link sentences from a children's worksheet to a list of checked facts. For each numbered sentence, answer the id of the ONE fact it states or depends on (the fact a fact checker would compare it with), or "none" when no fact in the list is about what the sentence says. Pick the fact about the same thing even when the sentence gets it wrong.
Reply with JSON only, one key per sentence, like {"1":"f03","2":"none"}."""


def _parse(text: str, n: int) -> dict[int, str | None]:
    out: dict[int, str | None] = {i: None for i in range(1, n + 1)}
    try:
        data = extract_json(text)
    except (json.JSONDecodeError, ValueError):
        # Some models answer "1. yes" lines instead of JSON: read those.
        data = dict(re.findall(r"(?m)^\s*(\d+)[.):]\s*\"?([A-Za-z0-9_-]+)", text or ""))
        if not data:
            return out
    if isinstance(data, list):
        data = {str(i + 1): v for i, v in enumerate(data)}
    if not isinstance(data, dict):
        return out
    for k, v in data.items():
        m = re.match(r"\s*(\d+)", str(k))
        if m and 1 <= int(m.group(1)) <= n and isinstance(v, str):
            out[int(m.group(1))] = v.strip().strip(".").lower()
    return out


def ask_batch(
    caller: Caller,
    model: SmallModel,
    system: str,
    items: list[str],
    *,
    step: str,
    question: str,
    header: str = "",
    max_tokens: int = 8000,
    task: str = VOTE_TASK,
) -> dict[int, str | None]:
    """One call: numbered ``items`` in, {item number: answer} out (None when unanswered)."""
    body = (header + "\n\n" if header else "") + "\n".join(
        f"{i}. {item}" for i, item in enumerate(items, 1)
    )
    try:
        res = caller.complete(
            task,
            [{"role": "system", "content": system}, {"role": "user", "content": body}],
            step=step,
            model=model.id,
            temperature=0.0,
            max_tokens=max_tokens,
            extra_body={"reasoning": model.reasoning},
            question=question,
            items=len(items),
        )
    except (OutOfCredit, SpendCapReached):
        raise
    except LLMError:
        return {i: None for i in range(1, len(items) + 1)}
    answers = _parse(res.text, len(items))
    missing = sum(1 for v in answers.values() if v is None)
    if missing == len(items) and res.finish_reason == "length" and len(items) > 1:
        # It reasoned past its token limit (DeepSeek does on long batches): ask in halves.
        caller.log.emit(
            "batch_split", step=step, model=model.id, question=question, items=len(items)
        )
        half = len(items) // 2
        kw = dict(step=step, question=question, header=header, max_tokens=max_tokens, task=task)
        first = ask_batch(caller, model, system, items[:half], **kw)
        second = ask_batch(caller, model, system, items[half:], **kw)
        return {**first, **{k + half: v for k, v in second.items()}}
    if missing:
        caller.log.emit(
            "parse_gap",
            step=step,
            model=model.id,
            question=question,
            missing=missing,
            raw=res.text[:300],
        )
    return answers


def ask_all(
    caller: Caller,
    models: list[SmallModel],
    system: str,
    items: list[str],
    *,
    step: str,
    question: str,
    batch: int = 12,
    header: str = "",
    workers: int = 8,
    task: str = VOTE_TASK,
) -> dict[str, list[str | None]]:
    """Every model answers every item (batched, in parallel). {model id: [answer per item]}."""
    chunks = [(s, items[s : s + batch]) for s in range(0, len(items), batch)]
    jobs = [(m, s, chunk) for m in models for s, chunk in chunks]
    out: dict[str, list[str | None]] = {m.id: [None] * len(items) for m in models}

    def run(job):
        m, start, chunk = job
        ans = ask_batch(
            caller, m, system, chunk, step=step, question=question, header=header, task=task
        )
        return m.id, start, [ans[i + 1] for i in range(len(chunk))]

    if not jobs:
        return out
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for mid, start, answers in pool.map(run, jobs):
            out[mid][start : start + len(answers)] = answers
    return out


def support_item(statement: str, quote: str) -> str:
    return f'STATEMENT: {statement}\n   QUOTE: "{quote}"'


def yes(answer: str | None) -> bool:
    return (answer or "").startswith("yes")


def pair_decision(answers: list[str | None], positive=yes) -> str:
    """'agree_yes', 'agree_no' or 'split' for the deciding pair's two answers."""
    a, b = (positive(x) for x in answers)
    if a and b:
        return "agree_yes"
    if not a and not b:
        return "agree_no"
    return "split"
