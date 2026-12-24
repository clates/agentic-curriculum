"""CLI: author a week for a student, save it, print a summary.

    cd src && ../venv/bin/python -m authoring --student-json child.json \\
        --topic "Weather and seasons" --standards VA.SCIENCE.2.2.6.a,VA.SCIENCE.2.2.6.b \\
        [--model z-ai/glm-5.3] [--pipeline week|days] [--out-dir DIR] [--no-save]

``--out-dir`` gets week.json, plan.json and run.json; with ``AUTHOR_FACTS`` on, also bank.json
and week-before-facts.json, the week as it stood before the fact checks changed it.
    cd src && ../venv/bin/python -m authoring --find-standards --grade 2 --subject Science

``child.json`` holds the allowlisted fields only: first_name, grade, reading_level, interests,
parent_notes. Needs OPENROUTER_API_KEY (never printed).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .context import ModelStudentContext, Tenant
from .pipeline import author_week
from .standards import search_standards


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m authoring",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--student-json")
    ap.add_argument("--topic")
    ap.add_argument("--standards", help="comma-separated standard ids from the standards DB")
    ap.add_argument(
        "--model",
        help="override the author model (also LLM_MODEL_AUTHOR); the plan step keeps its own "
        "model (LLM_MODEL_PLAN)",
    )
    ap.add_argument(
        "--pipeline", choices=("week", "days"), help="week or days (also AUTHOR_PIPELINE)"
    )
    ap.add_argument("--family-id", default="fam_local")
    ap.add_argument("--student-id", default="stu_author_cli")
    ap.add_argument("--week-of")
    ap.add_argument("--max-cost", type=float, help="per-run cost cap in USD")
    ap.add_argument("--max-repairs", type=int, default=4)
    ap.add_argument("--out-dir", help="also write week.json and run.json here")
    ap.add_argument("--no-save", action="store_true", help="do not write to the week store")
    ap.add_argument("--find-standards", action="store_true")
    ap.add_argument("--grade", type=int)
    ap.add_argument("--subject")
    ap.add_argument("--keyword")
    a = ap.parse_args(argv)

    if a.find_standards:
        if a.grade is None:
            ap.error("--find-standards needs --grade")
        for s in search_standards(grade=a.grade, subject=a.subject, keyword=a.keyword):
            print(f"{s.standard_id}\t{s.subject}\t{s.description[:110]}")
        return 0
    if not (a.student_json and a.topic and a.standards):
        ap.error("--student-json, --topic and --standards are required")
    if a.model:
        os.environ["LLM_MODEL_AUTHOR"] = a.model
    student = ModelStudentContext.from_profile(json.loads(Path(a.student_json).read_text()))
    result = author_week(
        Tenant(a.family_id),
        student,
        a.topic,
        [s.strip() for s in a.standards.split(",")],
        student_id=None if a.no_save else a.student_id,
        week_of=a.week_of,
        max_repairs=a.max_repairs,
        max_cost_usd=a.max_cost,
        pipeline=a.pipeline,
    )
    r = result.run
    print(f"status:        {result.status}")
    print(f"model:         {r.model}   prompts: {r.prompt_version} ({r.prompt_hash})")
    print(f"pipeline:      {r.pipeline}   plan model: {r.plan_model}")
    if r.fallback:
        print(f"fell back:     {r.fallback}")
    for s in r.steps:
        print(
            f"  step {s.name:<5} ok={s.ok} calls={s.calls} repairs={s.repairs} "
            f"tokens={s.prompt_tokens}/{s.completion_tokens} cost=${s.cost_usd:.4f} wall={s.wall_s}s"
        )
        for call in s.attempts:
            print(
                f"    {call['scope']:<13} tokens={call['prompt_tokens']}/"
                f"{call['completion_tokens']} cached={call.get('cached_tokens', 0)} "
                f"cost=${call['cost_usd'] or 0:.4f} wall={call['wall_s']}s"
            )
    if r.facts.get("bank"):
        f = r.facts
        print(
            f"facts:         {f['mode']}, {f['status']}; {f['bank']['verified']} facts in the bank"
        )
        for counts in f["checks"]:
            print(f"    check: {counts}")
        for fix in f["repairs"]:
            print(f"    repair {fix['round']}: {len(fix['sent'])} sent, {fix['outcome']}")
        print(f"    cost: {f['cost_usd']}")
    print(f"total:         repairs={r.repairs} cost=${r.cost_usd:.4f} wall={r.wall_s}s")
    if result.week:
        w = result.week
        kinds = sorted({ws.kind for d in w.days for ws in d.worksheets})
        print(
            f"week:          {w.title!r}, {sum(len(d.worksheets) for d in w.days)} worksheets, "
            f"{len(kinds)} kinds, {len(w.prep_checks)} prep checks"
        )
        if r.uncovered_standards:
            print(f"uncovered standards: {', '.join(r.uncovered_standards)}")
        for warning in r.warnings:
            print(f"warning:       {warning}")
    if result.packet_id:
        print(
            f"saved packet:  {result.packet_id} (family {a.family_id}, student {a.student_id}, "
            f"saved={result.saved})"
        )
    for e in result.errors:
        print(f"error: {e[:400]}", file=sys.stderr)
    if a.out_dir:
        out = Path(a.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "run.json").write_text(json.dumps(r.to_dict(), indent=1, ensure_ascii=False))
        if result.week:
            (out / "week.json").write_text(result.week.model_dump_json(indent=1))
        if result.plan:
            (out / "plan.json").write_text(result.plan.model_dump_json(indent=1))
        if result.week_before_facts:
            (out / "week-before-facts.json").write_text(
                result.week_before_facts.model_dump_json(indent=1)
            )
        if result.bank:
            (out / "bank.json").write_text(
                json.dumps(result.bank.to_dict(), indent=1, ensure_ascii=False)
            )
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
