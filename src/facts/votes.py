"""Small-model questions, batched, with one short answer per item.

Every call is temperature 0 and answers a small JSON object keyed by item number, such as
``{"1": "yes", "2": "no"}``. Two models from different makers decide every question (``PAIR``);
where they split and the split matters, a third, stronger model (``TIEBREAK``) is asked. None is
from the maker of the models that write the weeks. Mistral Nano and DeepSeek Flash were dropped
after the proof of concept: they changed 11 to 17% of their answers on identical questions.

A batch that cannot be parsed is asked once more; an item still unanswered stays ``None``, which
no check reads as a yes.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from llm.errors import CostCapExceeded, LLMError
from llm.structured import extract_json

from .events import Caller, OutOfCredit, SpendCapReached

VOTE_TASK = "fact_vote"
TIEBREAK_TASK = "fact_tiebreak"
HUNT_TASK = "fact_hunt"


@dataclass(frozen=True)
class SmallModel:
    id: str
    reasoning: dict[str, Any]


GEMMA = SmallModel("google/gemma-4-26b-a4b-it", {"enabled": False})
HAIKU = SmallModel("anthropic/claude-haiku-5.5", {"effort": "low", "exclude": True})
TIEBREAK = SmallModel("anthropic/claude-sonnet-5.6", {"effort": "low", "exclude": True})
PAIR = (GEMMA, HAIKU)
# Who reads the pages for errors, and how many sentences each takes at once. Only their
# suspicions count here, so knowledge matters more than independence: on the past sample weeks
# Haiku and Gemma missed wrong amounts and mixed-up ideas that Sonnet saw.
HUNTERS = ((HAIKU, 30), (TIEBREAK, 130))

SUPPORT_SYSTEM = """You check facts for children's worksheets against quotes from trusted sources. For each numbered item, decide whether the QUOTE shows the STATEMENT to be true.
Answer "no" when:
- an amount, size, time or count in the statement does not fit the quote's numbers;
- the statement names a different thing than the quote (another animal, substance or body part), or a broader group than the quote is about;
- the statement makes a claim the quote neither makes nor plainly implies.
Simpler words, a paraphrase, or plain background everyone knows are fine. Otherwise answer "yes".

Examples from other topics:
- STATEMENT: Spiders are insects. QUOTE: "Spiders are arachnids, not insects." -> no
- STATEMENT: A hummingbird lays dozens of eggs. QUOTE: "The female usually lays two eggs." -> no
- STATEMENT: Octopuses have eight arms they use to catch food. QUOTE: "Octopuses have eight arms, which grasp prey." -> yes
- STATEMENT: A cheetah can run about 60 miles an hour. QUOTE: "Cheetahs reach 100 to 120 km/h (62 to 75 mph)." -> yes

Reply with JSON only, one key per item, like {"1":"yes","2":"no"}."""

PLAIN_SYSTEM = """For each numbered statement, answer one word:
- "plain": an ordinary, uncontroversial fact a general encyclopedia or a school science book states without argument (a frog has four legs; the Sun is a star; a budget lists what you expect to spend);
- "surprising": a record, a superlative, a disputed or recent finding, a surprising cause, or anything a careful editor would want a second source for.
Reply with JSON only, one key per statement, like {"1":"plain","2":"surprising"}."""

CLAIM_SYSTEM = """You sort the sentences of a children's homeschool week. For each numbered sentence answer one word:
- "fact": it tells the reader something about the real world that they could learn as true: how real animals, plants, bodies, places, the sky, money, laws or things work, what they are, real sizes, times and numbers. A story character saying it about themself still counts when it teaches how the real thing works ("I breathe through the blowhole on my head" from a whale is fact, and so is "I was twelve feet long the day I was born").
- "story": only events, feelings or speech of the story's characters, with nothing a reader learns about the real world ("Pip hopped onto a lily pad and smiled").
- "instruction": tells the child or parent what to do.
- "other": a label, a list of words, arithmetic or a math problem's made-up setup, a title.
"(after: ...)" shows what comes just before the sentence; judge only the sentence.
Reply with JSON only, one key per sentence, like {"1":"fact","2":"story"}."""

JUDGE_SYSTEM = """You check the sentences of a children's homeschool week against a FACT BANK: facts from trusted sources with their quotes, and KNOWN MISTAKES that children's materials often make. "(after: ...)" shows what comes just before a sentence; use it to know what the sentence is about, and judge only the sentence. A story character speaking about themself speaks for the real thing, so THE WEEK says which kind of animal, place or thing an amount or a time must fit.
For each numbered sentence answer ONE of:
- "contradicted <id>: <why, under 15 words>": it says something that cannot be true if fact <id> or its quotes are true, or it makes known mistake <id>. The disagreement must be about the same thing: a different species, object or measure is not a contradiction, and a simpler, vaguer or less complete wording is not one either. A wrong name for a thing (calling a spider an insect) or an amount that does not fit is one.
- "supported <id>": fact <id> or its quotes say it or plainly imply it, with the same names, amounts and substances. Being about the same subject is not support.
- "common": the bank does not cover it, and it is ordinary knowledge any adult would accept, a definition of an everyday word, a true remark about something you can see, or a story detail.
- "specific": the bank does not cover it, and it is a checkable claim someone could get wrong: a number, size, date or time, a named cause or mechanism, a law, or a surprising claim.
Reply with JSON only, one key per sentence, like {"1":"supported f03","2":"common","3":"contradicted f07: says dozens, the source says two"}."""

HUNT_SYSTEM = """You are a subject expert reading a children's homeschool week for errors before it is printed. You see the week's topic, facts from trusted sources, known mistakes, and then numbered sentences in the order they are printed. Read each one closely and literally, the way a child will learn it, and compare every word that carries a fact: the amount, the time, the size, the substance, the name or group of a thing, the cause, what a number measures. A sentence that is nearly right is the kind to look for: a related but wrong word, an amount or a time that does not fit the kind of animal or thing the week is about, two similar ideas mixed up, "all" or "never" where that is not so, a story detail that could not happen to the real thing. A story character speaking about themself speaks for the real thing.
Leave out sentences that are correct, that only simplify, or that are plainly made up (names, talking animals, math setups). Do not flag style or wording.
Reply with JSON only: one key per sentence you would correct, whose value is what is really true in one short sentence, then " || ", then the title of the Wikipedia article that settles it. Example: {"4":"Spiders are arachnids, not insects || Spider","9":"A hummingbird lays two eggs, not dozens || Hummingbird"}. Reply {} when nothing is wrong."""

LOOKUP_SYSTEM = """Each numbered item is a SENTENCE from a children's homeschool week and PASSAGES from trusted sources that may be about the same thing. "(after: ...)" shows what comes just before the sentence, and THE WEEK says who tells the story and so which kind of animal, place or thing an amount or a time must fit. Answer one of:
- "supported": a passage about that same kind says it or plainly implies it (simpler words and rounding are fine);
- "contradicted <passage letter>: <why, under 15 words>": it cannot be true if that passage is true, about the same thing;
- "silent": the passages do not settle it.
Reply with JSON only, one key per item, like {"1":"supported","2":"silent","3":"contradicted b: the passage says two, not dozens"}."""

CONFIRM_SYSTEM = """Sentences in a children's homeschool week have been flagged as false. Many flags are wrong. For each numbered item you see the sentence marked >>> <<< on its page, the FLAG, and EVIDENCE from trusted sources. Decide what a careful teacher of the subject who has read the evidence would say. Only the evidence counts, not the flag.
Answer "false: <why, under 15 words>" when the evidence shows that what the sentence tells the child about the real world is wrong: an amount, time or size that does not fit the same thing; the wrong cause; the wrong substance; the wrong name or group for a thing, even a closely related one; or two different things mixed up.
Answer "fine" when:
- the evidence does not settle it;
- the sentence is vaguer, simpler or less complete than the evidence but not wrong;
- it is true of the usual case and the evidence only shows that some other kinds differ (unless the sentence says all, every, only or never);
- it is about a different thing than the evidence, or about a story character's own day, a made-up math problem, a model or a craft;
- it names a mistake in order to correct it.

Examples from other topics:
- >>>Spiders are insects with eight legs.<<< EVIDENCE: "Spiders are arachnids, not insects." -> false: spiders are arachnids, not insects
- >>>The hummingbird laid dozens of eggs.<<< EVIDENCE: "The female lays two eggs." -> false: a hummingbird lays two eggs
- >>>Birds build nests for their eggs.<<< EVIDENCE: "Some birds, such as cuckoos, lay in other birds' nests." -> fine
- >>>The heart pushes blood around.<<< EVIDENCE: "The heart's four chambers pump blood through two circuits." -> fine
Reply with JSON only, one key per item, like {"1":"fine","2":"false: the source says two"}."""


def _parse(text: str, n: int) -> dict[int, str | None]:
    out: dict[int, str | None] = {i: None for i in range(1, n + 1)}
    try:
        data = extract_json(text)
    except (json.JSONDecodeError, ValueError):
        # Some models answer "1. yes" lines, or break one string: read what can be read.
        data = dict(re.findall(r"\"?(\d+)\"?\s*[.):]\s*\"?([A-Za-z][^\"\n]*)", text or ""))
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
    max_tokens: int | None = None,
    task: str = VOTE_TASK,
    tries: int = 2,
    sparse: bool = False,
) -> dict[int, str | None]:
    """One call: numbered ``items`` in, {item number: answer} out. Items left unanswered are
    asked once more on their own; None is left where that fails too. ``sparse``: the reply lists
    only some items, so an absent one is an answer ("")."""
    body = (header + "\n\nITEMS:\n" if header else "") + "\n".join(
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
        answers = _parse(res.text, len(items))
        if sparse and (any(answers.values()) or re.search(r"\{\s*\}", res.text or "")):
            answers = {i: v or "" for i, v in answers.items()}
    except (OutOfCredit, SpendCapReached, CostCapExceeded):
        raise
    except LLMError:
        answers = {i: None for i in range(1, len(items) + 1)}
    missing = [i for i, v in answers.items() if v is None]
    if missing:
        caller.log.emit(
            "parse_gap", step=step, model=model.id, question=question, missing=len(missing)
        )
        if tries > 1:
            again = ask_batch(
                caller,
                model,
                system,
                [items[i - 1] for i in missing],
                step=step,
                question=question,
                header=header,
                max_tokens=max_tokens,
                task=task,
                tries=tries - 1,
                sparse=sparse,
            )
            for n, i in enumerate(missing, 1):
                answers[i] = again[n]
    return answers


def ask_all(
    caller: Caller,
    models: tuple[SmallModel, ...],
    system: str,
    items: list[str],
    *,
    step: str,
    question: str,
    batch: int = 12,
    header: str = "",
    workers: int = 10,
    task: str = VOTE_TASK,
    sparse: bool = False,
) -> dict[str, list[str | None]]:
    """Every model answers every item (batched, in parallel). {model id: [answer per item]}."""
    out: dict[str, list[str | None]] = {m.id: [None] * len(items) for m in models}
    jobs = [(m, s, items[s : s + batch]) for m in models for s in range(0, len(items), batch)]
    if not jobs:
        return out

    def run(job):
        m, start, chunk = job
        ans = ask_batch(
            caller,
            m,
            system,
            chunk,
            step=step,
            question=question,
            header=header,
            task=task,
            sparse=sparse,
        )
        return m.id, start, [ans[i + 1] for i in range(len(chunk))]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for mid, start, answers in pool.map(run, jobs):
            out[mid][start : start + len(answers)] = answers
    return out


def decide(
    caller: Caller,
    system: str,
    items: list[str],
    positive,
    *,
    step: str,
    question: str,
    batch: int = 12,
    header: str = "",
) -> list[tuple[bool, dict[str, str | None]]]:
    """A yes/no question the pair decides, with the tiebreak model asked where it splits:
    (decision, {model: answer}) per item."""
    answers = ask_all(
        caller, PAIR, system, items, step=step, question=question, batch=batch, header=header
    )
    votes = [{m.id: answers[m.id][i] for m in PAIR} for i in range(len(items))]
    said = [[positive(v or "") for v in vote.values()] for vote in votes]
    split = [i for i, s in enumerate(said) if len(set(s)) > 1]
    if split:
        extra = ask_all(
            caller,
            (TIEBREAK,),
            system,
            [items[i] for i in split],
            step=step,
            question=question + ".tiebreak",
            batch=batch,
            header=header,
            task=TIEBREAK_TASK,
        )[TIEBREAK.id]
        for i, a in zip(split, extra, strict=True):
            votes[i][TIEBREAK.id] = a
            said[i] = [positive(a or "")]
    return [(all(s), v) for s, v in zip(said, votes, strict=True)]


def support_item(statement: str, quote: str) -> str:
    return f'STATEMENT: {statement}\n   QUOTE: "{quote}"'


def yes(answer: str | None) -> bool:
    return (answer or "").startswith("yes")
