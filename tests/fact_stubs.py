"""Stub models for the fact bank and checks: each question answered by a rule."""

from __future__ import annotations

import json
import re

from facts import votes
from facts.events import Caller, EventLog
from facts.sources import Source
from llm import Completion, CompletionRequest, LLMClient, Usage

SYSTEMS = {
    votes.SUPPORT_SYSTEM: "support",
    votes.PLAIN_SYSTEM: "plain",
    votes.CLAIM_SYSTEM: "claim",
    votes.JUDGE_SYSTEM: "judge",
    votes.HUNT_SYSTEM: "hunt",
    votes.LOOKUP_SYSTEM: "lookup",
    votes.CONFIRM_SYSTEM: "confirm",
}


class FactModels:
    """``rules`` maps a question to its answer: a string, or a function of the item (and the
    model). None leaves the item out of the reply. ``bank`` is the bank model's replies in order;
    ``raw`` answers every request itself; anything else goes to ``other`` (a provider)."""

    SUPPORT = votes.SUPPORT_SYSTEM

    def __init__(self, *, bank=(), raw=None, fail=None, other=None, **rules):
        defaults = {"support": "yes", "plain": "plain", "claim": "story", "judge": "common"}
        self.rules = {**defaults, "hunt": None, "lookup": "silent", "confirm": "fine", **rules}
        self.bank, self.raw, self.fail, self.other = list(bank), raw, fail, other
        self.requests: list[CompletionRequest] = []

    def asked(self, question: str) -> list[CompletionRequest]:
        return [r for r in self.requests if SYSTEMS.get(r.messages[0]["content"]) == question]

    def _answer(self, question: str, item: str, model: str) -> str | None:
        rule = self.rules[question]
        if not callable(rule):
            return rule
        return rule(item, model) if rule.__code__.co_argcount == 2 else rule(item)

    def complete(self, request: CompletionRequest) -> Completion:
        self.requests.append(request)
        if self.fail:
            raise self.fail
        question = SYSTEMS.get(request.messages[0]["content"])
        if self.raw:
            text = self.raw(request)
        elif question:
            body = request.messages[-1]["content"].split("ITEMS:\n")[-1]
            parts = re.split(r"(?m)^(\d+)\. ", body)
            items = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}
            out = {n: self._answer(question, item, request.model) for n, item in items.items()}
            text = json.dumps({n: a for n, a in out.items() if a is not None})
        elif request.extra_body.get("reasoning") and self.bank:
            text = json.dumps(self.bank.pop(0))
        else:
            return self.other.complete(request)
        usage = Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15, cost_usd=0.0001)
        return Completion(text, request.model, usage, 0.0, "stop")


def caller_for(provider, cap: float = 1.0) -> Caller:
    client = LLMClient(provider, env={}, sleep=lambda _s: None)
    return Caller(client, EventLog(None), cap_usd=cap)


def src(id_: str, publisher: str, text: str, url: str | None = None) -> Source:
    url = url or f"https://x/{id_}"
    return Source(id_, publisher, publisher, "host", f"T{id_}", url, None, "now", url, text)
