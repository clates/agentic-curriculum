"""Run a browser term against an isolated local build. No live calls by default."""

import argparse
import json
import math
import os
import sqlite3
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def report(folder, weeks, live, passed):
    """Separate costs of full weeks from an interrupted week's partial charges."""
    with sqlite3.connect(f"file:{folder}/term.db?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        rows = [
            dict(row)
            for row in conn.execute(
                "SELECT task,model,status,count(*) calls,sum(cost_usd) usd,count(cost_usd) priced,"
                "sum(prompt_tokens) input,sum(completion_tokens) output FROM llm_usage GROUP BY task,model,status"
            )
        ]
        packets = conn.execute("SELECT count(*) FROM weekly_packets").fetchone()[0]
    cycles = []
    previous = 0
    previous_calls = 0
    for i in range(1, weeks + 1):
        path = folder / f"check{i}.json"
        if not path.exists():
            break
        state = json.loads(path.read_text())
        if "error" in state or len(state["feedback"]) != i:
            break
        plan = state["plans"][i - 1]
        fb = state["feedback"][-1]
        if fb["packet_id"] != plan["packet_id"] or plan["status"] != "printed":
            break
        usage = state["usage"]
        calls = sum(r["calls"] for r in usage)
        complete = all(r["priced"] == r["calls"] and r["status"] == "ok" for r in usage)
        total = sum(r["usd"] or 0 for r in usage)
        progress = state["progress"][0]
        cycles.append(
            dict(
                week=plan["week_start"],
                choice=plan["picked_option"],
                feedback=fb["quick_rating"] or "by check",
                workload=fb["quantity_feedback"],
                mastered=len(progress.get("mastered_standards", [])),
                developing=len(progress.get("developing_standards", [])),
                calls=calls - previous_calls,
                usd=(
                    round(total - previous, 8)
                    if live and complete and calls > previous_calls
                    else None
                ),
            )
        )
        previous = total
        previous_calls = calls
    groups = {}
    for name, legacy in (("weekly_loop", False), ("legacy_trio", True)):
        matching = [r for r in rows if (r["task"] in ("lesson", "scaffold")) == legacy]
        priced = all(r["priced"] == r["calls"] for r in matching)
        groups[name] = {
            "calls": sum(r["calls"] for r in matching),
            "usd": sum(r["usd"] for r in matching) if live and priced and matching else None,
        }
    result = dict(
        mode="live" if live else "offline",
        passed=passed,
        requested=weeks,
        completed=len(cycles),
        saved_packets=packets,
        generation=groups,
        usage=rows,
        weeks=cycles,
        reported_usd=(
            sum(r["usd"] or 0 for r in rows) if live and any(r["priced"] for r in rows) else None
        ),
    )
    if cycles and all(c["usd"] is not None for c in cycles):
        mean = previous / len(cycles)
        result["projection_usd"] = {
            f"{students}_students_{duration}_weeks": round(mean * duration * students, 6)
            for students in (1, 30)
            for duration in (1, 13)
        }
    (folder / "report.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("weeks", "usage")}, indent=2))
    print(folder / "report.json")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weeks", type=int, default=13)
    parser.add_argument("--name", default="Maya", help="Synthetic first name")
    parser.add_argument("--math", type=int, choices=range(9), default=2)
    parser.add_argument("--reading", type=int, choices=range(9), default=2)
    parser.add_argument(
        "--interests", default="animals, space, cooking", help="Comma-separated synthetic interests"
    )
    parser.add_argument(
        "--start", type=date.fromisoformat, default=date(2026, 9, 28), help="First Monday"
    )
    parser.add_argument(
        "--reuse-build", action="store_true", help="Use an existing .next-e2e-auth build"
    )
    parser.add_argument(
        "--live-usd",
        type=float,
        help="Enable paid calls. Soft threshold checked before calls. Use a provider key limit for a hard ceiling.",
    )
    parser.add_argument(
        "--key-file",
        type=Path,
        default=ROOT / ".env",
        help="Read OPENROUTER_API_KEY from this dotenv file only in live mode",
    )
    args = parser.parse_args()
    if (
        args.weeks < 1
        or args.start.weekday() != 0
        or args.start + timedelta(weeks=args.weeks, days=-3) > date.today()
    ):
        parser.error("Choose at least one week beginning on a Monday and ending by today")
    live = args.live_usd is not None
    if live and (
        not math.isfinite(args.live_usd) or args.live_usd <= 0 or not args.key_file.is_file()
    ):
        parser.error("Live mode needs a positive threshold and an existing key file")
    dest = ROOT / "artifacts" / "terms"
    dest.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=dest, prefix="live-" if live else "offline-"))
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            ("TERM_", "OPENAI_", "OPENROUTER_", "LLM_", "SMTP_", "AUTH_", "AUTHOR_", "E2E_")
        )
    }
    env.update(
        TERM_DIR=str(folder),
        TERM_NAME=args.name,
        TERM_MATH=str(args.math),
        TERM_READING=str(args.reading),
        TERM_INTERESTS=args.interests,
        TERM_LIVE="1" if live else "0",
        TERM_WEEKS=str(args.weeks),
        TERM_START=f"{args.start}T16:00:00+00:00",
        TERM_KEY_FILE=str(args.key_file.resolve()),
        NEXT_TSCONFIG="tsconfig.e2e-auth.json",
        NEXT_DIST_DIR=".next-e2e-auth",
    )
    if live:
        env["LLM_CAP_FAMILY_MONTH_USD"] = str(args.live_usd)
    if not args.reuse_build:
        (FRONTEND / env["NEXT_TSCONFIG"]).write_text('{"extends":"./tsconfig.json"}\n')
        subprocess.run(["node_modules/.bin/next", "build"], env=env, cwd=FRONTEND, check=True)
    result = subprocess.run(
        ["node_modules/.bin/playwright", "test", "-c", "term/playwright.config.ts"],
        env=env,
        cwd=FRONTEND,
    )
    if (folder / "term.db").exists():
        report(folder, args.weeks, live, result.returncode == 0)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
