"""Measure the fact checks (src/facts) on past sample weeks whose errors people fixed by hand.

    venv/bin/python scripts/fact_retro.py bank --topic "Moon Base" --grade "grade 4" \\
        --standards VA.SCIENCE.4.4.6.c,VA.SCIENCE.4.4.6.d --out RUNS/bank-moon
    venv/bin/python scripts/fact_retro.py retro --case frogs=RUNS/bank-frogs \\
        --case moon=RUNS/bank-moon --out RUNS/retro

``bank`` builds a bank and stores it with its source pages. ``retro`` checks each week as the
model wrote it and as a person corrected it, and reports which logged errors were caught and how
many flags the corrected week still gets (false alarms, or errors the person missed). Each step
writes ``events.jsonl`` (every fetch, verdict and model call, with cost); replies are kept in
``replies/``, so a second run asks only what changed. Spend adds up in
``spend.json`` beside the run folders, and no step starts past ``--cap`` USD. Needs
OPENROUTER_API_KEY and, for ``bank``, CURRICULUM_DB_PATH with the standards.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from facts.bank import build_bank, load_bank, save_bank  # noqa: E402
from facts.checks import FactChecker, Report, week_sentences  # noqa: E402
from facts.events import Caller, EventLog  # noqa: E402
from llm import Completion, LLMClient, Usage, default_client  # noqa: E402

# Past sample weeks, as the model wrote them and as a person corrected them, with the errors
# each EDITS.md logged. ``marks`` are words that find the logged error's sentences.
RETRO_CASES = {
    "frogs": [
        {
            "name": "Frogs, 23 Dec run",
            "unedited": ("dc47145", "frontend/public/sample-week/grade-2-frogs/week.json"),
            "edited": ("d86531c", "frontend/public/sample-week/grade-2-frogs/week.json"),
            "errors": [
                {
                    "id": "gills-air",
                    "label": "gills take in air",
                    "marks": ["took that air in", "popped up for air"],
                },
                {
                    "id": "algae-plants",
                    "label": "tadpoles eat plants (algae)",
                    "marks": ["soft green plants", "soft pond plants", "green pond plants"],
                },
                {
                    "id": "hundreds-eggs",
                    "label": "hundreds of eggs",
                    "marks": ["hundreds and hundreds", "hundreds of"],
                },
                {
                    "id": "last-spring",
                    "label": "a grown frog began last spring",
                    "marks": ["starts last spring"],
                },
            ],
        },
        {
            "name": "Frogs, 22 Dec run",
            "unedited": ("f0213e1", "frontend/public/sample-week/grade-2-frogs/week.json"),
            "edited": ("e8e6fc5", "frontend/public/sample-week/grade-2-frogs/week.json"),
            "errors": [
                {
                    "id": "gills-air",
                    "label": "gills take air out of water",
                    "marks": ["take air out of the water", "never comes up for air"],
                },
                {
                    "id": "algae-plants",
                    "label": "algae are tiny green plants",
                    "marks": ["tiny green plants"],
                },
                {
                    "id": "few-weeks",
                    "label": "eggs hatch in a few weeks",
                    "marks": ["a few weeks pass"],
                },
                {"id": "hundreds-eggs", "label": "hundreds of eggs", "marks": ["hundreds of eggs"]},
            ],
        },
    ],
    "moon": [
        {
            "name": "Moon Base, 23 Dec run",
            "unedited": ("d1d2d42", "frontend/public/sample-week/grade-4-moon-base/week.json"),
            "edited": ("0617dff", "frontend/public/sample-week/grade-4-moon-base/week.json"),
            "errors": [
                {
                    "id": "one-orbit",
                    "label": "29.5 days is one orbit",
                    "marks": ["one full trip takes", "full trip around"],
                },
                {
                    "id": "one-sixth",
                    "label": "the Moon's pull is one sixth of Earth's",
                    "marks": ["one sixth as strong"],
                },
            ],
        }
    ],
}


class Replay:
    """Answers a request seen before from disk, at no cost, so a change to one step of the
    checks pays only for that step."""

    def __init__(self, provider, folder: Path) -> None:
        self.provider, self.folder = provider, folder
        folder.mkdir(parents=True, exist_ok=True)

    def complete(self, request):
        key = hashlib.sha256(json.dumps(asdict(request), sort_keys=True).encode()).hexdigest()
        f = self.folder / f"{key}.json"
        if f.exists():
            old = json.loads(f.read_text())
            return Completion(**old, usage=Usage(cost_usd=0.0), latency_s=0.0)
        res = self.provider.complete(request)
        keep = {k: getattr(res, k) for k in ("text", "model", "finish_reason")}
        f.write_text(json.dumps(keep))
        return res


def _caller(out: Path, cap: float) -> Caller:

    spent = sum(_spend(out).values())
    if spent >= cap:
        sys.exit(f"spend cap reached: ${spent:.4f} of ${cap:.2f}")
    out.mkdir(parents=True, exist_ok=True)
    client = default_client()
    client = LLMClient(Replay(client.provider, out.parent / "replies"))
    return Caller(client, EventLog(out / "events.jsonl"), cap_usd=cap - spent)


def _spend(out: Path) -> dict[str, float]:
    f = out.parent / "spend.json"
    return json.loads(f.read_text()) if f.exists() else {}


def _save_spend(out: Path, caller: Caller) -> None:
    data = _spend(out)
    data[out.name] = round(data.get(out.name, 0.0) + caller.spent_usd, 6)
    (out.parent / "spend.json").write_text(json.dumps(data, indent=1))
    print(f"spend: {caller.spend()['by_step']}; all steps ${sum(data.values()):.4f}")


def _write(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def cmd_bank(a) -> int:
    from authoring.standards import load_standards

    out = Path(a.out)
    os.environ.setdefault("FACT_SOURCE_CACHE", str(out.parent / "source-cache"))
    standards = [s.description for s in load_standards(a.standards.split(","))]
    caller = _caller(out, a.cap)
    try:
        bank, sources = build_bank(caller, a.topic, a.grade, standards)
        save_bank(out, bank, sources)
        print(json.dumps(bank.stats(), indent=1))
    finally:
        _save_spend(out, caller)
    return 0


def score(report: Report, errors: list[dict], doc: dict) -> list[dict]:
    """Each logged error: how many sentences carry it, and how many of those were flagged."""
    rows = []
    for e in errors:
        has = lambda t: any(m.casefold() in t.casefold() for m in e["marks"])  # noqa: B023, E731
        flagged = [r for r in report.failing if has(r.sentence)]
        rows.append(
            {
                "id": e["id"],
                "label": e["label"],
                "sentences": sum(has(s.text) for s in week_sentences(doc)),
                "contradicted": sum(r.result == "contradicted" for r in flagged),
                "unsupported_sent": sum(r.result == "unsupported" for r in flagged),
            }
        )
    return rows


def cmd_retro(a) -> int:
    out = Path(a.out)
    caller = _caller(out, a.cap)
    cases = []
    try:
        for spec in a.case:
            topic, folder = spec.split("=", 1)
            checker = FactChecker(caller, *load_bank(Path(folder)))
            for case in RETRO_CASES[topic]:
                entry = {"name": case["name"], "versions": {}}
                for version in ("unedited", "edited"):
                    rev, path = case[version]
                    show = ["git", "show", f"{rev}:{path}"]
                    doc = json.loads(subprocess.check_output(show, cwd=ROOT))
                    report = checker.check(doc)
                    errors = score(report, case["errors"], doc)
                    entry["versions"][version] = {**report.to_dict(), "errors": errors}
                cases.append(entry)
                _write(out / "results.json", cases)
    finally:
        _save_spend(out, caller)
    for c in cases:
        for version, v in c["versions"].items():
            print(f"{c['name']}, {version}: {v['counts']}")
        for e in c["versions"]["unedited"]["errors"]:
            print(f"   {e}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cap", type=float, default=1.5, help="total spend cap in USD, all steps")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bank")
    b.add_argument("--topic", required=True)
    b.add_argument("--grade", required=True)
    b.add_argument("--standards", required=True, help="comma-separated ids")
    b.add_argument("--out", required=True)
    r = sub.add_parser("retro")
    r.add_argument("--case", action="append", required=True, help="topic=folder of its bank")
    r.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    return {"bank": cmd_bank, "retro": cmd_retro}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
