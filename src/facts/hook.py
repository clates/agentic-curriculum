"""Wires the fact bank and checks into ``authoring.author_week`` (its ``fact_hook`` argument).

The hook adds the bank and the claim rules to the author's prompt, checks the plan's fact ids,
and runs the fact checks on every week the completeness gate accepts. A failing check returns
exact feedback (sentence, fact id, quote) that goes back to the author through the pipeline's
existing repair loop and limits. Every attempt is logged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .checks import FactChecker, Report, feedback_text

CLAIM_RULES = """FACT RULES (this week is checked sentence by sentence against the FACT BANK before it is saved; a week that fails is not saved):
1. In the plan, put in "facts" the ids of the bank facts the week will teach (8 to 20 of them).
2. Every sentence anywhere in the week (readings, other pages, answers, prep checks, the teacher guide) that tells the child or the parent something true about the real world must state ONE bank fact. Simpler words are fine; keep its meaning, its names for things and its numbers. Don't swap in a vaguer, bigger or smaller amount, or a broader or different name for a thing.
3. State no real-world fact that is not in the bank. Story events, feelings, instructions and questions are fine.
4. List each such sentence in the WeekDoc's top-level "claims": [{"where": JSON pointer to the text field, e.g. "/days/1/worksheets/0/data/passage", "/days/1/worksheets/0/answers/2/answer", "/teacher_guide/days/1/blocks/3/paragraphs/0", "/prep_checks/4/pass_criteria"; "sentence": the sentence copied exactly from that field; "fact": "f03"}]. One entry per sentence, including a fact repeated on another page."""


@dataclass
class WeekFactHook:
    checker: FactChecker
    reports: list[Report] = field(default_factory=list)
    attempts: list[dict[str, Any]] = field(default_factory=list)
    last_doc: dict[str, Any] | None = None  # the last week it checked, kept even if it failed

    @property
    def log(self):
        return self.checker.caller.log

    def prompt_block(self) -> str:
        return self.checker.bank.prompt_block() + "\n\n" + CLAIM_RULES

    def check_plan(self, plan: Any) -> str | None:
        ids = list(getattr(plan, "facts", []) or [])
        bad = [
            i for i in ids if not (self.checker.bank.fact(i) and self.checker.bank.fact(i).verified)
        ]
        problem = None
        if not ids:
            problem = 'plan lists no "facts": give the ids of the bank facts the week will teach'
        elif bad:
            problem = f"plan facts not in the FACT BANK: {', '.join(bad)}"
        self.log.emit("plan_check", ok=problem is None, facts=ids, detail=problem or "")
        return problem

    def observe(self, step: str, ok: bool, detail: str = "", **fields: Any) -> None:
        self.attempts.append({"step": step, "ok": ok, "detail": detail[:2000]})
        self.log.emit(
            "week_" + step, ok=ok, detail=detail[:2000], attempt=len(self.reports), **fields
        )

    def check_week(self, week: Any) -> str | None:
        doc = week.model_dump(mode="json") if hasattr(week, "model_dump") else dict(week)
        self.last_doc = doc
        report = self.checker.check_week(doc)
        self.reports.append(report)
        for r in report.results:
            self.log.emit(
                "sentence_check",
                attempt=len(self.reports),
                where=r.where,
                label=r.label,
                sentence=r.sentence,
                fact=r.fact,
                ok=r.ok,
                check=r.check,
                reason=r.reason,
                checks=r.checks,
                votes=r.votes,
                note=r.note,
            )
        self.observe(
            "fact_check",
            report.ok,
            feedback_text(report) or "",
            counts=report.counts,
        )
        return feedback_text(report)
