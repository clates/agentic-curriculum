"""Isolated term server. Only the clock, scheduler and worker are controlled out of band."""

# ruff: noqa: E402  (set database and mail paths before importing the app)
import json
import re
import os
import sys
import threading
import time
import traceback
from datetime import datetime, date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
run = Path(os.environ["TERM_DIR"])
db = run / "term.db"
if db.exists():
    raise SystemExit("Expected a fresh term directory")
live = os.environ.get("TERM_LIVE") == "1"
os.environ.update(
    CURRICULUM_DB_PATH=str(db),
    AUTH_REQUIRED="1",
    LOOP_JOBS_ENABLED="1",
    MAILER_OUTBOX=str(run / "mail.jsonl"),
    SIGNUP_MODE="invite",
    JOB_ALERTS_ENABLED="",
    PARENT_EMAILS_TO="",
    AUTHORING_RUNS_DIR=str(run / "runs"),
)
if not live:
    os.environ.update(
        OPENROUTER_API_KEY="offline",
        LLM_BASE_URL="http://127.0.0.1:9",
        AUTHOR_AUDIT="off",
        AUTHOR_REVIEW="off",
        AUTHOR_PAGE_CHECK="off",
    )
else:
    if not os.environ.get("LLM_CAP_FAMILY_MONTH_USD"):
        raise SystemExit("Use scripts/run_parent_term.py --live-usd with a limited provider key")
    key = next(
        (
            line.split("=", 1)[1].strip().strip(chr(34)).strip(chr(39))
            for line in Path(os.environ["TERM_KEY_FILE"]).read_text().splitlines()
            if line.startswith("OPENROUTER_API_KEY=")
        ),
        None,
    )
    if not key:
        raise SystemExit("Missing OPENROUTER_API_KEY")
    os.environ["OPENROUTER_API_KEY"] = key
    os.environ["LLM_BASE_URL"] = "https://openrouter.ai/api/v1"

import uvicorn
import main
import agent
import scheduler
import jobs
import worker
import llm
import ingest_standards
from auth import store

ingest_standards.create_database()
ingest_standards.ingest_standards_from_json(ingest_standards.STANDARDS_DIR)
agent.GENERATE_WEEKLY_DIR = run / "legacy"
worker.load_handler_modules("job_handlers_real")
instant = datetime.fromisoformat(os.environ["TERM_START"])


class SchoolTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)


class SchoolDate(date):
    @classmethod
    def today(cls):
        return instant.date()


# Leave auth expiry, network timeouts, worker leases and the cost ledger on real time.
for name in (
    "main",
    "agent",
    "feedback_service",
    "feedback_processor",
    "week_plan",
    "packet_store",
    "review_policy",
    "model_context",
    "candidate_selector",
    "pick_service",
):
    module = sys.modules.get(name)
    if getattr(module, "datetime", None) is datetime:
        module.datetime = SchoolTime
    if getattr(module, "date", None) is date:
        module.date = SchoolDate

if not live:
    from tests.authoring_fixtures import good_plan, good_week
    from tests.llm_fakes import FakeProvider
    import week_plan

    legacy = FakeProvider()
    child = os.environ["TERM_NAME"]
    interests = [t.strip() for t in os.environ["TERM_INTERESTS"].split(",") if t.strip()]

    def reply(self, request):
        prompt = "\n".join(str(m["content"]) for m in request.messages)
        if "SKILLS_JSON:" in prompt:
            from topic_gate import template_options

            recent = json.loads(re.search(r"recent topics: (\[.*\])\.", prompt).group(1))
            topics = template_options(instant.date().isoformat(), child, interests, recent)
            payload = {
                "options": [
                    dict(
                        option_id=k,
                        topic=t.label,
                        title=t.titles[0],
                        hook=t.hook.format(name=child),
                        activities=t.activities.format(name=child),
                    )
                    for k, t in zip("abc", topics, strict=True)
                ]
            }
        elif (
            "weekly lesson plan scaffold" in prompt
            or "Create a lesson plan for the following" in prompt
        ):
            result = legacy.complete(request)
            result.model = "offline"
            result.usage = llm.Usage()
            return result
        else:
            conn = jobs.connect(str(db))
            try:
                plan = week_plan.row_to_plan(
                    conn.execute("SELECT * FROM week_plan WHERE status='authoring'").fetchone()
                )
            finally:
                conn.close()
            idea = plan.outlines.get(plan.picked_option)
            ids = idea.standard_ids
            payload = good_plan() if "WeekPlan" in str(request.response_format) else good_week()
            for i, day in enumerate(payload["days"]):
                day["standards"] = list(ids[i::5]) or [ids[i % len(ids)]]
            if "prep_checks" in payload:
                for i, check in enumerate(payload["prep_checks"]):
                    check["standard_id"] = payload["days"][i // 2]["standards"][0]
        return llm.Completion(
            text=json.dumps(payload),
            model="offline",
            usage=llm.Usage(),
            latency_s=0,
            finish_reason="stop",
            raw={},
        )

    llm.OpenRouterProvider.complete = reply


def snapshot(c):
    def rows(sql):
        return [dict(r) for r in c.execute(sql)]

    return dict(
        live=live,
        date=instant.isoformat(),
        plans=rows(
            "SELECT plan_id,week_start,status,packet_id,needs_attention,picked_option FROM week_plan ORDER BY week_start"
        ),
        feedback=rows(
            "SELECT packet_id,completed_at,quick_rating,quantity_feedback,check_results_json,version FROM packet_feedback ORDER BY completed_at"
        ),
        usage=rows(
            "SELECT task,model,status,count(*) calls,sum(cost_usd) usd,count(cost_usd) priced,sum(prompt_tokens) input,sum(completion_tokens) output FROM llm_usage GROUP BY task,model,status"
        ),
        packets=rows("SELECT packet_id,week_of,status FROM weekly_packets"),
        jobs=rows("SELECT kind,state,count(*) n FROM jobs GROUP BY kind,state"),
        progress=[
            json.loads(r[0]) for r in c.execute("SELECT progress_blob FROM student_profiles")
        ],
    )


def control():
    global instant
    w = worker.Worker(str(db))
    c = w.conn
    (run / "invite").write_text(store.create_invite(c, None)[0])
    cmd = run / "command"
    while True:
        time.sleep(0.05)
        if not cmd.exists():
            continue
        step, when = json.loads(cmd.read_text())
        cmd.unlink()
        try:
            instant = datetime.fromisoformat(when)
            if step.startswith(("friday", "ideas")):
                scheduler.tick(instant, c)
            if step.startswith("check"):
                # FastAPI sends the 204 before the background tasks finish.
                deadline = time.monotonic() + (900 if live else 10)
                while (
                    c.execute(
                        "SELECT status FROM week_plan ORDER BY week_start DESC LIMIT 1"
                    ).fetchone()[0]
                    == "awaiting_feedback"
                ):
                    if time.monotonic() > deadline:
                        raise TimeoutError("Check-in did not enqueue outlines")
                    time.sleep(0.1)
            if not step.startswith("check"):
                while w.run_once():
                    pass
            data = snapshot(c)
        except Exception:
            traceback.print_exc()
            data = {"error": traceback.format_exc()}
        temp = run / "result.tmp"
        temp.write_text(json.dumps(data, indent=2))
        temp.rename(run / f"{step}.json")


threading.Thread(target=control, daemon=True).start()
uvicorn.run(main.app, host="127.0.0.1", port=18751, log_level="warning")
