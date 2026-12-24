"""The fact bank and fact checks as one stage of writing a week (``AUTHOR_FACTS``).

``off`` (the default) does nothing. ``flag`` builds the bank, writes the week from it, checks the
week and records what it found. ``repair`` also sends failing sentences back to the writer, at
most ``ROUNDS`` times, and only once the week has passed the gate and the page check.

Nothing here can lose a week. If the bank cannot be built the week is written without one; a
failure of any kind during the checks or a repair (a provider error, the run's spending cap) ends
the stage and the last good week stands; a repair that breaks the structure and cannot be put right, or leaves more
false sentences than it found, is undone. What still fails at the end is recorded as flags.
"""

from __future__ import annotations

import os
import time
from dataclasses import replace
from typing import Any, Callable

from llm import LLMClient
from llm.ledger import UsageContext
from weekdoc import WeekDoc

from .bank import FactBank, bank_folder, build_bank, load_bank, save_bank
from .checks import CONTRADICTED, UNSUPPORTED, FactChecker, Report
from .events import Caller, EventLog
from .repair import apply_edits, ask_edits, repair_messages
from .sources import Source

MODES = ("off", "flag", "repair")
ROUNDS = 2
BANK_SHARE = 0.4  # of the run's spending cap: what is left must still pay for the week


def facts_mode(value: str | None = None) -> str:
    """``value``, else AUTHOR_FACTS, as one of MODES; anything else is "off"."""
    mode = (value or os.environ.get("AUTHOR_FACTS") or "off").strip().lower()
    return mode if mode in MODES else "off"


def _flag(r: Any) -> dict[str, Any]:
    keys = ("result", "where", "label", "sentence", "reason", "evidence")
    return {k: getattr(r, k) for k in keys}


class FactStage:
    def __init__(
        self,
        mode: str,
        *,
        client: LLMClient,
        usage: UsageContext,
        limit_usd: float,
        log: EventLog | None = None,
    ) -> None:
        self.mode, self.client, self.usage = mode, client, usage
        self.log = log or EventLog(None)
        self.caller = Caller(client, self.log, cap_usd=limit_usd * BANK_SHARE, usage=usage)
        self.bank: FactBank | None = None
        self.sources: list[Source] = []
        self.checker: FactChecker | None = None
        self.best: WeekDoc | None = None  # the last week that passed every structural check
        self.report: Report | None = None  # its fact check
        self.record: dict[str, Any] = {
            "mode": mode,
            "status": "",
            "bank": None,
            "checks": [],  # the counts of each check of the week, first to last
            "repairs": [],  # one entry per round: edits before and after, and what came of it
            "flags": [],  # what still fails, contradicted first
            "wall_s": {},
        }

    # ── before the plan ──

    def build(self, topic: str, grade: str, standards: list[str]) -> str:
        """Build the bank; returns what to add to the writer's brief ("" without a bank)."""
        t0 = time.monotonic()
        kept = bank_folder(topic, grade, standards)
        reused = False
        try:
            if kept is not None and (kept / "bank.json").exists():
                self.bank, self.sources = load_bank(kept)
                reused = True
            else:
                self.bank, self.sources = build_bank(self.caller, topic, grade, standards)
                if kept is not None:
                    save_bank(kept, self.bank, self.sources)
        except Exception as exc:  # recorded: whatever went wrong, the week can still be written
            self.record["status"] = f"no bank: {type(exc).__name__}: {str(exc)[:300]}"
            return ""
        finally:
            self.record["wall_s"]["bank"] = round(time.monotonic() - t0, 1)
        self.caller.cap_usd = float("inf")  # from here the run's own cap is the limit
        self.record["bank"] = {"built_at": self.bank.built_at, "reused": reused}
        self.record["bank"].update(self.bank.stats())
        self.checker = FactChecker(self.caller, self.bank, self.sources)
        return self.bank.prompt_block()

    # ── after the week passes the gate and the page check ──

    def run(
        self,
        week: WeekDoc,
        find_problems: Callable[[WeekDoc], list],
        repair_structure: Callable[[WeekDoc], WeekDoc | None],
    ) -> WeekDoc:
        """Check the week and, in ``repair`` mode, fix it. ``repair_structure`` puts right a day
        an edit broke, or returns None when it cannot."""
        if self.checker is None:
            return week
        t0 = time.monotonic()
        self.best, self.report = week, None
        try:
            self.report = self._check(week)
            for n in range(ROUNDS if self.mode == "repair" else 0):
                if not self.report.failing or not self._round(
                    n + 1, find_problems, repair_structure
                ):
                    break
            self.record["status"] = "ran"
        except Exception as exc:  # recorded: a good week is never lost to its fact check
            self.record["status"] = f"stopped: {type(exc).__name__}: {str(exc)[:300]}"
        if self.report is not None:
            left = sorted(self.report.failing, key=lambda r: r.result != CONTRADICTED)
            self.record["flags"] = [_flag(r) for r in left]
        self.record["articles"] = sorted(t for t, src in self.checker.fetched.items() if src)
        self.record["wall_s"]["checks_and_repairs"] = round(time.monotonic() - t0, 1)
        return self.best

    def _check(self, week: WeekDoc) -> Report:
        report = self.checker.check(week.model_dump(mode="json"))
        self.record["checks"].append(report.counts)
        return report

    def _round(self, n: int, find_problems, repair_structure) -> bool:
        """One round of repair on the best week so far; whether another round could help."""
        report = self.report
        entry: dict[str, Any] = {"round": n, "sent": [_flag(r) for r in report.failing]}
        self.record["repairs"].append(entry)
        entry["outcome"] = "stopped before it finished"
        edits, why = ask_edits(
            self.client,
            replace(self.usage, rung="facts:repair"),
            repair_messages(self.best.model_dump(mode="json"), report.failing, self.bank),
        )
        fixed, applied = apply_edits(self.best, edits)
        entry["edits"], entry["refused"] = applied.done, applied.refused
        if not applied.done:
            entry["outcome"] = f"no usable edit: {why or 'none changed the week'}"
            return bool(why)
        if find_problems(fixed):
            entry["structure"] = "an edit broke the structure"
            mended = repair_structure(fixed)
            if mended is None:
                entry["outcome"] = "undone: the structure could not be put right"
                return False
            fixed = mended
        after = self._check(fixed)
        if after.counts[CONTRADICTED] > report.counts[CONTRADICTED]:
            entry["outcome"] = "undone: it left more false sentences than it found"
            return False
        self.best, self.report = fixed, after
        entry["outcome"] = "kept"
        return True

    # ── for the run record ──

    def warnings(self) -> list[str]:
        say = {CONTRADICTED: "contradicted by a source", UNSUPPORTED: "no source found"}
        return [
            f"facts: {f['label']}: \"{f['sentence']}\" ({say[f['result']]}: {f['reason']})"
            for f in self.record["flags"]
        ]

    def finish(self, calls: list[dict]) -> dict[str, Any]:
        """The record with the cost split, from the run budget's calls. A call's rung says what it
        was for; a day repair made after the checks began was mending a fact edit."""
        cost = {"bank": 0.0, "checks": 0.0, "repairs": 0.0}
        checking = False
        for c in calls:
            rung = c["rung"]
            checking = checking or rung == "facts:checks"
            if rung.startswith("facts:bank"):
                part = "bank"
            elif rung == "facts:checks":
                part = "checks"
            elif rung == "facts:repair" or (checking and rung.startswith("repair-day")):
                part = "repairs"
            else:
                continue
            cost[part] += c["cost_usd"] or 0.0
        self.record["cost_usd"] = {k: round(v, 6) for k, v in cost.items()}
        return self.record
