"""Proof of concept: a sourced fact bank, and fact checks on a week (src/facts).

    venv/bin/python scripts/fact_poc.py bank --topic "Frogs: from egg to tadpole to frog" \\
        --grade "grade 2" --out RUNS/bank-frogs
    venv/bin/python scripts/fact_poc.py week --bank RUNS/bank-frogs/bank.json --out RUNS/week-frogs
    venv/bin/python scripts/fact_poc.py retro --case frogs=RUNS/bank-frogs/bank.json \\
        --case moon=RUNS/bank-moon/bank.json --out RUNS/retro
    venv/bin/python scripts/fact_poc.py viz --runs RUNS --out VIZ/index.html

Every step writes ``events.jsonl`` (one timestamped event per fetch, draft, check and model call,
with model, tokens and cost) and ``results.json`` in its run folder. Spend is added to
``RUNS/spend.json``, and a step refuses to start once the total reaches ``--cap`` (USD). Needs
OPENROUTER_API_KEY for every step but ``viz`` (never printed). The week uses a made-up child.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from facts.bank import FactBank, build_bank, check_and_vote, draft_from_bank  # noqa: E402
from facts.sources import Source  # noqa: E402
from facts.checks import FactChecker, retro_check, week_sentences  # noqa: E402
from facts.events import Caller, EventLog, OutOfCredit, SpendCapReached  # noqa: E402
from facts.hook import WeekFactHook  # noqa: E402
from facts.votes import DEFAULT_PAIR, ESCALATION_MODEL, SMALL_MODELS  # noqa: E402

# The made-up child and inputs of the grade 2 Frogs sample (frontend/public/sample-week/).
FROGS_CHILD = {
    "first_name": "Theo",
    "grade": 2,
    "reading_level": "grade 2",
    "interests": ["frogs", "ponds", "catching bugs", "drawing"],
    "parent_notes": "Reads short chapter books on his own. Likes hands-on things more than long writing.",
}
FROGS_TOPIC = "Frogs: from egg to tadpole to frog"
FROGS_STANDARDS = [
    "VA.SCIENCE.2.2.4.a",
    "VA.MATH.2.2.8",
    "VA.ENGLISH.2.2.ri.1.a",
    "VA.ENGLISH.2.2.w.1.a",
]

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
            "unedited": ("f117fa0", "frontend/public/sample-week/grade-2-frogs/week.json"),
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


def _load_key() -> None:
    if not os.environ.get("OPENROUTER_API_KEY"):
        sys.exit("OPENROUTER_API_KEY is not set")


def _spend_file(out: Path) -> Path:
    return out.parent / "spend.json"


def _caller(out: Path, cap: float) -> Caller:
    from llm import default_client

    spent = 0.0
    sf = _spend_file(out)
    if sf.exists():
        spent = json.loads(sf.read_text()).get("total_usd", 0.0)
    if spent >= cap:
        sys.exit(f"spend cap reached: ${spent:.4f} of ${cap:.2f}")
    out.mkdir(parents=True, exist_ok=True)
    log = EventLog(out / "events.jsonl")
    return Caller(default_client(), log, cap_usd=cap, spent_usd=spent)


def _save_spend(out: Path, caller: Caller, step: str, start: float) -> None:
    sf = _spend_file(out)
    data = json.loads(sf.read_text()) if sf.exists() else {"total_usd": 0.0, "steps": {}}
    data["steps"][step] = round(data["steps"].get(step, 0.0) + caller.spent_usd - start, 6)
    data["total_usd"] = round(caller.spent_usd, 6)
    sf.write_text(json.dumps(data, indent=1))
    print(f"spend: this step ${caller.spent_usd - start:.4f}, total ${caller.spent_usd:.4f}")


def _write(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")


def cmd_bank(a) -> int:
    _load_key()
    out = Path(a.out)
    caller = _caller(out, a.cap)
    start = caller.spent_usd
    os.environ.setdefault("FACT_SOURCE_CACHE", str(out.parent / "source-cache"))
    status = "ok"
    try:
        bank, sources = build_bank(caller, a.topic, a.grade, a.subject)
    except OutOfCredit as exc:
        status, bank, sources = f"needs key reload: {exc}", None, []
    except SpendCapReached as exc:
        status, bank, sources = f"spend cap: {exc}", None, []
    except ValueError as exc:  # the draft never parsed (logged as parse_failed)
        status, bank, sources = f"failed: {exc}", None, []
    _save_spend(out, caller, f"bank:{a.topic}", start)
    if bank is None:
        _write(out / "results.json", {"status": status, "spend": caller.spend()})
        print(status)
        return 2
    (out / "sources").mkdir(exist_ok=True)
    for s in sources:
        (out / "sources" / f"{s.id}.txt").write_text(s.text, encoding="utf-8")
    _write(out / "bank.json", bank.to_dict())
    rejected: dict[str, int] = {}
    for f in bank.facts:
        for r in f.reasons:
            key = r.split(":")[0]
            rejected[key] = rejected.get(key, 0) + 1
    results = {
        "status": status,
        "topic": a.topic,
        "sources": len(bank.sources),
        "publishers": sorted({s["publisher"] for s in bank.sources}),
        "drafted": len(bank.facts),
        "verified": len(bank.verified()),
        "rejected": len(bank.facts) - len(bank.verified()),
        "rejected_reasons": rejected,
        "misconceptions": {
            "drafted": len(bank.misconceptions),
            "kept": len(bank.kept_misconceptions()),
        },
        "spend": caller.spend(),
    }
    _write(out / "results.json", results)
    print(json.dumps(results, indent=1))
    return 0


def cmd_recheck(a) -> int:
    """Run a bank's code checks and votes again on its stored draft and pages (no draft call).
    The new event log keeps the original events up to the draft, then the new checks."""
    _load_key()
    out = Path(a.out)
    old = json.loads((out / "bank.json").read_text())
    bank = FactBank.from_dict(old)
    events = [json.loads(x) for x in (out / "events.jsonl").read_text().splitlines() if x]
    keep = []
    for e in events:
        if e["type"] == "fact_drafted":
            break
        keep.append(e)
    (out / "events.first-checks.jsonl").write_text((out / "events.jsonl").read_text())
    (out / "events.jsonl").write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in keep)
    )
    caller = _caller(out, a.cap)
    start = caller.spent_usd
    caller.log.emit("recheck", reason=a.reason)
    sources = [
        Source(**{**s, "text": (out / "sources" / f"{s['id']}.txt").read_text(encoding="utf-8")})
        for s in ({k: v for k, v in s.items() if k != "chars"} for s in bank.sources)
    ]
    facts, miscs = check_and_vote(caller, draft_from_bank(bank), sources, log=caller.log)
    bank.facts, bank.misconceptions = facts, miscs
    caller.log.emit(
        "bank_done",
        topic=bank.topic,
        sources=len(sources),
        drafted=len(facts),
        verified=len(bank.verified()),
        rejected=len(facts) - len(bank.verified()),
        misconceptions_kept=len(bank.kept_misconceptions()),
        misconceptions_rejected=len(miscs) - len(bank.kept_misconceptions()),
    )
    _write(out / "bank.json", bank.to_dict())
    results = json.loads((out / "results.json").read_text())
    results.update(
        verified=len(bank.verified()),
        rejected=len(facts) - len(bank.verified()),
        rechecked=a.reason,
        recheck_spend=caller.spend(),
    )
    _write(out / "results.json", results)
    _save_spend(out, caller, f"recheck:{bank.topic}", start)
    print(f"{bank.topic}: {len(bank.verified())} of {len(facts)} verified")
    return 0


def cmd_week(a) -> int:
    _load_key()
    out = Path(a.out)
    caller = _caller(out, a.cap)
    start = caller.spent_usd
    bank = FactBank.from_dict(json.loads(Path(a.bank).read_text()))
    db = out / "throwaway.db"
    os.environ["CURRICULUM_DB_PATH"] = str(db)
    os.environ["AUTHORING_RUNS_DIR"] = str(out / "authoring_runs")
    if not db.exists():
        subprocess.run(
            [sys.executable, str(ROOT / "src" / "ingest_standards.py")], check=True, env=os.environ
        )

    from authoring.context import Tenant
    from authoring.pipeline import author_week
    from weekdoc.render import render_packet, render_teacher_guide

    checker = FactChecker(
        caller, bank, pair=tuple(a.pair.split(",")), models=_models(a), step="week.fact_check"
    )
    hook = WeekFactHook(checker)
    caller.log.emit("week_start", topic=a.topic, standards=a.standards.split(","), bank=bank.topic)
    status = "?"
    result = None
    try:
        result = author_week(
            Tenant("fam_poc"),
            FROGS_CHILD,
            a.topic,
            a.standards.split(","),
            client=caller.client,
            max_repairs=a.max_repairs,
            max_cost_usd=a.max_cost,
            save=False,
            persist_run=True,
            review="off",
            fact_hook=hook,
        )
        status = result.status
        if any("HTTP 402" in e for e in result.errors):
            status = "needs key reload: " + result.errors[0][:200]
    except OutOfCredit as exc:
        status = f"needs key reload: {exc}"
    except SpendCapReached as exc:
        status = f"spend cap: {exc}"
    if result is not None:
        for step in result.run.steps:
            caller.record_external(
                "week.author:" + step.name,
                ",".join(step.models),
                step.cost_usd,
                calls=step.calls,
                repairs=step.repairs,
                prompt_tokens=step.prompt_tokens,
                completion_tokens=step.completion_tokens,
                errors=[e[:1500] for e in step.errors],
                wall_s=step.wall_s,
                ok=step.ok,
            )
        _write(out / "run.json", result.run.to_dict())
        if result.week is not None:
            (out / "week.json").write_text(result.week.model_dump_json(indent=1))
            (out / "pages.html").write_text(render_packet(result.week, FROGS_CHILD["first_name"]))
            (out / "guide.html").write_text(
                render_teacher_guide(result.week, FROGS_CHILD["first_name"])
            )
        if result.plan is not None:
            _write(out / "plan.json", result.plan.model_dump(mode="json"))
        if result.week is None and hook.last_doc is not None:
            # The week failed: keep the last draft the fact check saw, and print it, for review.
            from weekdoc import WeekDoc

            last = WeekDoc.model_validate(hook.last_doc)
            (out / "last-draft.json").write_text(last.model_dump_json(indent=1))
            (out / "last-draft-pages.html").write_text(
                render_packet(last, FROGS_CHILD["first_name"])
            )
    caller.log.emit("week_done", status=status)
    _save_spend(out, caller, "week", start)
    last = hook.reports[-1].to_dict() if hook.reports else None
    results = {
        "status": status,
        "saved": False,
        "fact_reports": [r.counts for r in hook.reports],
        "last_report": last,
        "attempts": hook.attempts,
        "run": result.run.to_dict() if result else None,
        "spend": caller.spend(),
        "caches": _caches(checker),
    }
    _write(out / "results.json", results)
    print(f"status: {status}; fact-check attempts: {[r.counts for r in hook.reports]}")
    return 0 if status == "success" else 1


def _models(a) -> list:
    ids = [m for m in (a.models or "").split(",") if m] or list(SMALL_MODELS)
    return [SMALL_MODELS[m] for m in ids]


def _caches(checker: FactChecker) -> dict:
    return {
        "claim": checker._claim_cache,
        "support": {f"{k[1]}|{k[0]}": v for k, v in checker._support_cache.items()},
        "match": checker._match_cache,
    }


def _git_json(rev: str, path: str) -> dict:
    return json.loads(subprocess.check_output(["git", "show", f"{rev}:{path}"], cwd=ROOT))


def _score(results, errors, sentences) -> list[dict]:
    rows = []
    for e in errors:
        marks = [m.casefold() for m in e["marks"]]
        hits = [s for s in sentences if any(m in s.text.casefold() for m in marks)]
        flagged = [
            r for r in results if not r.ok and any(m in r.sentence.casefold() for m in marks)
        ]
        checks = sorted({r.check for r in flagged})
        rows.append(
            {
                "id": e["id"],
                "label": e["label"],
                "occurrences": len(hits),
                "flagged": len(flagged),
                "caught": bool(flagged),
                "by": checks,
                "examples": [
                    {
                        "sentence": r.sentence,
                        "where": r.label,
                        "check": r.check,
                        "reason": r.reason,
                        "fact": r.fact,
                    }
                    for r in flagged[:4]
                ],
                "missed": [s.text for s in hits if not any(s.text == r.sentence for r in flagged)][
                    :4
                ],
            }
        )
    return rows


def cmd_retro(a) -> int:
    _load_key()
    out = Path(a.out)
    caller = _caller(out, a.cap)
    start = caller.spent_usd
    report = {"cases": [], "pair": a.pair.split(",")}
    status = "ok"
    caches = {}
    try:
        for spec in a.case:
            topic, bank_path = spec.split("=", 1)
            bank = FactBank.from_dict(json.loads(Path(bank_path).read_text()))
            checker = FactChecker(
                caller,
                bank,
                pair=tuple(a.pair.split(",")),
                models=_models(a),
                step=f"retro.{topic}",
            )
            for case in RETRO_CASES[topic]:
                entry = {"name": case["name"], "topic": topic, "versions": {}}
                for version in ("unedited", "edited"):
                    rev, path = case[version]
                    doc = _git_json(rev, path)
                    doc.pop("claims", None)
                    caller.log.emit("retro_start", case=case["name"], version=version, rev=rev)
                    results = retro_check(checker, doc)
                    sentences = week_sentences(doc)
                    for r in results:
                        caller.log.emit(
                            "retro_sentence",
                            case=case["name"],
                            version=version,
                            where=r.where,
                            label=r.label,
                            sentence=r.sentence,
                            fact=r.fact,
                            ok=r.ok,
                            check=r.check,
                            reason=r.reason,
                            checks=r.checks,
                        )
                    entry["versions"][version] = {
                        "rev": rev,
                        "sentences": len(sentences),
                        "claims": sum(1 for r in results if r.checks.get("M1") == "claim"),
                        "flags": [
                            {
                                "sentence": r.sentence,
                                "where": r.label,
                                "pointer": r.where,
                                "check": r.check,
                                "reason": r.reason,
                                "fact": r.fact,
                                "quote": r.quote[:400],
                                "votes": r.votes,
                            }
                            for r in results
                            if not r.ok
                        ],
                        "passed": [
                            {"sentence": r.sentence, "where": r.label, "fact": r.fact}
                            for r in results
                            if r.ok and r.fact
                        ],
                        "errors": _score(results, case["errors"], sentences),
                    }
                    caller.log.emit("retro_done", case=case["name"], version=version)
                    caches[topic] = _caches(checker)
                    # written after every version, so a stopped run keeps what it has
                    partial = {**report, "cases": report["cases"] + [entry], "caches": caches}
                    _write(out / "results.json", {**partial, "status": "partial"})
                report["cases"].append(entry)
    except OutOfCredit as exc:
        status = f"needs key reload: {exc}"
    except SpendCapReached as exc:
        status = f"spend cap: {exc}"
    report["status"] = status
    report["spend"] = caller.spend()
    report["caches"] = caches
    _save_spend(out, caller, "retro", start)
    _write(out / "results.json", report)
    for c in report["cases"]:
        print(c["name"])
        for e in c["versions"].get("unedited", {}).get("errors", []):
            print(
                f"  {e['id']:<14} caught={e['caught']} by={e['by']} ({e['flagged']}/{e['occurrences']})"
            )
        ed = c["versions"].get("edited")
        if ed:
            print(f"  edited version: {len(ed['flags'])} flag(s)")
    return 0 if status == "ok" else 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cap", type=float, default=2.5, help="hard total spend cap in USD")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bank")
    b.add_argument("--topic", required=True)
    b.add_argument("--grade", required=True)
    b.add_argument("--subject", default="science")
    b.add_argument("--out", required=True)
    rc = sub.add_parser("recheck")
    rc.add_argument("--out", required=True)
    rc.add_argument("--reason", default="")
    w = sub.add_parser("week")
    w.add_argument("--bank", required=True)
    w.add_argument("--out", required=True)
    w.add_argument("--topic", default=FROGS_TOPIC)
    w.add_argument("--standards", default=",".join(FROGS_STANDARDS))
    w.add_argument("--max-repairs", type=int, default=4)
    w.add_argument("--max-cost", type=float, default=1.2)
    w.add_argument("--pair", default=",".join(DEFAULT_PAIR))
    w.add_argument("--models", default="", help="voting models (default: all four)")
    r = sub.add_parser("retro")
    r.add_argument("--case", action="append", required=True, help="topic=path/to/bank.json")
    r.add_argument("--out", required=True)
    r.add_argument("--pair", default=",".join(DEFAULT_PAIR))
    r.add_argument("--models", default="", help="voting models (default: all four)")
    v = sub.add_parser("viz")
    v.add_argument("--runs", required=True)
    v.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "viz":
        from fact_poc_viz import build

        return build(Path(a.runs), Path(a.out))
    return {"bank": cmd_bank, "recheck": cmd_recheck, "week": cmd_week, "retro": cmd_retro}[a.cmd](
        a
    )


__all__ = ["SMALL_MODELS", "ESCALATION_MODEL"]

if __name__ == "__main__":
    raise SystemExit(main())
