"""Build the fact-bank proof of concept's one-file visualisation from its run folders.

    venv/bin/python scripts/fact_poc.py viz --runs RUNS --out VIZ/index.html

Reads ``bank-*/``, ``week-*/`` and ``retro/`` under RUNS (events.jsonl, results.json, bank.json)
and writes one self-contained HTML file: no external scripts, fonts or network. The run data is
embedded as JSON. Three views: the bank being built (a replay of its event log), the week's
generation, and a provenance map with the retro-check results and model agreement.
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path
from typing import Any

LABELS = {
    "mistralai/mistral-5-nano": "Mistral 5 Nano",
    "google/gemma-4-26b-a4b-it": "Gemma 4 26B",
    "z-ai/glm-5.3-flash": "GLM 5.3 Flash",
    "deepseek/deepseek-v4.1-flash-1214": "DeepSeek v4.1 Flash",
    "anthropic/claude-haiku-5.5": "Claude Haiku 5.5",
    "z-ai/glm-5.3": "GLM 5.3",
}
SMALL = [
    "mistralai/mistral-5-nano",
    "google/gemma-4-26b-a4b-it",
    "z-ai/glm-5.3-flash",
    "deepseek/deepseek-v4.1-flash-1214",
]


def _events(folder: Path) -> list[dict[str, Any]]:
    path = folder / "events.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _positive(question: str, answer: Any) -> Any:
    if answer is None:
        return None
    a = str(answer).lower()
    if question == "support":
        return a.startswith("yes")
    if question == "claim":
        return a.startswith("fact")
    return a  # match: the fact id


def agreement(items: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """Pairwise agreement and per-model rates, per question (support, claim, match)."""
    out: dict[str, Any] = {}
    for question in sorted({q for q, _ in items}):
        rows = [v for q, v in items if q == question]
        per_model = {}
        for m in SMALL:
            vals = [_positive(question, r.get(m)) for r in rows if m in r]
            answered = [v for v in vals if v is not None]
            per_model[m] = {
                "asked": len(vals),
                "answered": len(answered),
                "positive": (
                    sum(1 for v in answered if v is True)
                    if question != "match"
                    else sum(1 for v in answered if v != "none")
                ),
            }
        pairs = {}
        for a, b in itertools.combinations(SMALL, 2):
            both = [
                (_positive(question, r.get(a)), _positive(question, r.get(b)))
                for r in rows
                if r.get(a) is not None and r.get(b) is not None
            ]
            agree = sum(1 for x, y in both if x == y)
            pairs[f"{a}|{b}"] = {"n": len(both), "agree": agree}
        out[question] = {"items": len(rows), "models": per_model, "pairs": pairs}
    return out


def _vote_items(banks, week_results, retro) -> list[tuple[str, dict[str, Any]]]:
    items: list[tuple[str, dict[str, Any]]] = []
    for b in banks:
        for e in b["events"]:
            if e["type"] == "fact_votes":
                items.append(("support", e["votes"]))
    caches = []
    if week_results:
        caches.append(week_results.get("caches") or {})
    if retro:
        caches.extend((retro.get("caches") or {}).values())
    for c in caches:
        for v in (c.get("claim") or {}).values():
            items.append(("claim", v["votes"]))
        for v in (c.get("support") or {}).values():
            items.append(("support", v["votes"]))
        for v in (c.get("match") or {}).values():
            items.append(("match", v["votes"]))
    return items


def _decisions(week_results, retro) -> dict[str, int]:
    """How the deciding pair decided: agreed, or split and escalated."""
    out = {"agree_yes": 0, "agree_no": 0, "escalated": 0}
    caches = []
    if week_results:
        caches.append(week_results.get("caches") or {})
    if retro:
        caches.extend((retro.get("caches") or {}).values())
    for c in caches:
        for key in ("claim", "support"):
            for v in (c.get(key) or {}).values():
                d = v.get("decision")
                if d in out:
                    out[d] += 1
    return out


def collect(runs: Path) -> dict[str, Any]:
    banks = []
    for folder in sorted(runs.glob("bank-*")):
        bank = _json(folder / "bank.json")
        if not bank or "attempt" in folder.name:
            continue
        events = [
            e for e in _events(folder) if e["type"] != "llm_call" or e.get("step") != "bank.votes"
        ]
        vote_calls = [
            e for e in _events(folder) if e["type"] == "llm_call" and e.get("step") == "bank.votes"
        ]
        for s in bank["sources"]:
            s.pop("text", None)
        banks.append(
            {
                "name": folder.name,
                "topic": bank["topic"],
                "grade": bank["grade"],
                "bank": bank,
                "events": events,
                "vote_calls": len(vote_calls),
                "vote_cost": round(sum(e.get("cost_usd") or 0 for e in vote_calls), 6),
                "results": _json(folder / "results.json"),
            }
        )
    week = None
    week_results = None
    for folder in sorted(runs.glob("week-*")):
        if "attempt" in folder.name:
            continue
        week_results = _json(folder / "results.json")
        if not week_results:
            continue
        events = [
            e
            for e in _events(folder)
            if not (e["type"] == "llm_call" and e.get("step") == "week.fact_check")
        ]
        check_calls = [
            e
            for e in _events(folder)
            if e["type"] == "llm_call" and e.get("step") == "week.fact_check"
        ]
        week = {
            "name": folder.name,
            "status": week_results.get("status"),
            "events": events,
            "check_calls": len(check_calls),
            "check_cost": round(sum(e.get("cost_usd") or 0 for e in check_calls), 6),
            "attempts": week_results.get("attempts"),
            "fact_reports": week_results.get("fact_reports"),
            "last_report": week_results.get("last_report"),
            "run": week_results.get("run"),
            "spend": week_results.get("spend"),
            "plan_facts": (_json(folder / "plan.json") or {}).get("facts", []),
            "bank": week_results.get("bank_name", "bank-frogs"),
        }
    retro = _json(runs / "retro" / "results.json")
    data = {
        "banks": banks,
        "week": week,
        "retro": {k: v for k, v in (retro or {}).items() if k != "caches"} if retro else None,
        "agreement": agreement(_vote_items(banks, week_results, retro)),
        "decisions": _decisions(week_results, retro),
        "spend": _json(runs / "spend.json"),
        "labels": LABELS,
        "small": SMALL,
    }
    return data


def build(runs: Path, out: Path) -> int:
    data = collect(runs)
    payload = json.dumps(data, ensure_ascii=False, default=str).replace("</", "<\\/")
    html = TEMPLATE.replace("__DATA__", payload)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"wrote {out} ({len(html) // 1024} KB)")
    return 0


TEMPLATE = (Path(__file__).with_name("fact_poc_viz.html")).read_text(encoding="utf-8")
