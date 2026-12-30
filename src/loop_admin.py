"""The loop console's API (``/loop-admin/*``): see where each child's week is, and push it a step.

The weekly loop has six steps, and two actors:

    Feedback (parent) -> Feed forward (system) -> Outlines (system) -> Pick (parent)
        -> Author (system) -> Print (parent)

Every action here goes through the same code the real loop uses (``loop_state.advance``, the pick
service, the job queue), so forcing a step cannot reach a state the loop could not. Nothing here
moves a plan backwards: to start over, reset the child's weeks. The console works whether or not
``LOOP_JOBS_ENABLED`` is set: it queues jobs itself, and the worker runs them either way.

The routes sit behind the global login gate like every other route and need the ``admin``
permission (404 without it, so the console's existence is not revealed). An admin sees every
family: a child's or a job's own family is the one acted on, and each request that shows or changes
another family's data writes one ``audit_log`` row. The demo child is always the admin's own.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import date, timedelta
from functools import lru_cache
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

try:
    from . import jobs, loop_integration, loop_state, pick_service, print_week, week_plan as wp  # type: ignore
    from . import week_review  # type: ignore
    from .candidate_selector import NoCandidates, load_candidate_inputs, select_week_standards  # type: ignore
    from .db_utils import get_db_path  # type: ignore
    from .model_context import build_model_context  # type: ignore
except ImportError:
    import jobs  # type: ignore
    import loop_integration  # type: ignore
    import loop_state  # type: ignore
    import pick_service  # type: ignore
    import print_week  # type: ignore
    import week_plan as wp  # type: ignore
    import week_review  # type: ignore
    from candidate_selector import NoCandidates, load_candidate_inputs, select_week_standards  # type: ignore
    from db_utils import get_db_path  # type: ignore
    from model_context import build_model_context  # type: ignore

from auth.web import current_family, require_permission


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(
    prefix="/loop-admin",
    tags=["loop-admin"],
    dependencies=[Depends(require_permission("admin")), Depends(private_response)],
)
Family = Depends(current_family)

# (key, label, who does it)
STEPS = (
    ("feedback", "Feedback", "parent"),
    ("feed_forward", "Feed forward", "system"),
    ("outlines", "Outlines", "system"),
    ("pick", "Pick", "parent"),
    ("author", "Author", "system"),
    ("print", "Print", "parent"),
)
# The step each plan status is working on. Steps before it are done, steps after it are to do.
_CURRENT = {
    "awaiting_feedback": "feedback",
    "outlining": "outlines",
    "awaiting_pick": "pick",
    "expired": "pick",
    "authoring": "author",
    "ready": "print",
}


class ActionBody(BaseModel):
    option: Literal["a", "b", "c"] | None = None
    week: str | None = None  # Monday, YYYY-MM-DD
    plan_id: str | None = None  # release and dismiss: which held week


class _NoCap:
    """Fresh ideas as often as the operator asks (the parent-facing cap does not apply here)."""

    def max_regenerations(self, family_id: str) -> int:
        return 10_000


def _open() -> sqlite3.Connection:
    return jobs.connect(get_db_path())


def admin_student(student_id: str) -> str:
    """Path dependency for the console only (behind the router's admin check): the child's own
    family id, in any family. 404 exactly as ``owned_student_id`` for a missing one. It opens its
    own connection, like ``owned_student_id``, because the route-inventory test looks for it as a
    dependency."""
    conn = _open()
    try:
        row = conn.execute(
            "SELECT family_id FROM student_profiles WHERE student_id=?", (student_id,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="Student not found")
    return row[0]


Student = Depends(admin_student)


def _audit(
    conn: sqlite3.Connection,
    request: Request,
    family_id: str | None,
    action: str,
    target: str | None,
    detail: dict[str, Any] | None = None,
) -> None:
    """One row for a request that showed or changed another family's data. Ids only."""
    user = getattr(request.state, "user", None)
    conn.execute(
        "INSERT INTO audit_log (family_id, user_id, action, target, detail_json, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (
            family_id,
            getattr(user, "id", None),
            action,
            target,
            json.dumps(detail) if detail is not None else None,
            jobs.iso(jobs.utcnow()),
        ),
    )
    conn.commit()


def _error(text: str | None, is_own: bool) -> str | None:
    """A job's error, cut short. Another family's shows only the exception type: the message can
    quote the child's data or a model's output about them."""
    text = (text or "")[:300]
    if is_own:
        return text or None
    m = re.match(r"[\w.]+(?=:)", text)
    return m.group(0) if m else None


def _refuse(status: int, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"message": message})


def _meta(blob: str | None) -> dict[str, Any]:
    try:
        return json.loads(blob or "{}") or {}
    except ValueError:
        return {}


def _steps(status: str | None) -> list[dict[str, str]]:
    keys = [k for k, _, _ in STEPS]
    here = keys.index(_CURRENT[status]) if status in _CURRENT else (len(keys) if status else -1)
    out = []
    for i, (key, label, actor) in enumerate(STEPS):
        state = "done" if i < here else "current" if i == here else "todo"
        if state == "current" and status == "expired":
            state = "expired"
        out.append({"key": key, "label": label, "actor": actor, "state": state})
    return out


def _action(action_id: str, label: str, enabled: bool, why: str = "") -> dict[str, Any]:
    return {"id": action_id, "label": label, "enabled": enabled, "why_not": "" if enabled else why}


def _actions(
    plan: wp.WeekPlan | None, held: list[wp.WeekPlan] | None = None
) -> list[dict[str, Any]]:
    """``held``: every held week of the child, which ``release`` and ``dismiss`` act on by id."""
    status = plan.status if plan else None
    older = [p for p in held or [] if plan and p.plan_id != plan.plan_id]
    return [
        _action("new_week", "Start a new week", True),
        _action(
            "skip_checkin",
            "Skip check-in",
            status == "awaiting_feedback",
            "Only while the week waits for a check-in.",
        ),
        _action(
            "generate_ideas",
            "Fresh ideas" if status in ("awaiting_pick", "expired") else "Generate ideas",
            status in ("outlining", "awaiting_pick", "expired"),
            "Needs a week that is past the check-in and not yet picked.",
        ),
        _action("pick", "Pick", status == "awaiting_pick", "Only while the ideas are open."),
        _action(
            "author_now",
            "Author now",
            status == "authoring" and not plan.held,
            (
                "The week is written and held: release it instead."
                if plan and plan.held
                else "Only after an idea is picked and before the week is ready."
            ),
        ),
        _action("release", "Release to family", bool(held), "Only a held week can be released."),
        _action("dismiss", "Dismiss", bool(older), "Only a held week with a newer week after it."),
        _action("mark_printed", "Mark printed", status == "ready", "Only once the week is ready."),
        _action("reset_weeks", "Reset this child's weeks", plan is not None, "No weeks yet."),
    ]


ACTIONS = frozenset(a["id"] for a in _actions(None))


def _plan_jobs(
    conn: sqlite3.Connection, family: str, plan_id: str, is_own: bool
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, kind, state, attempts, max_attempts, last_error, run_after FROM jobs "
        "WHERE family_id=? AND (idempotency_key LIKE ? OR idempotency_key LIKE ?) "
        "ORDER BY id DESC LIMIT 6",
        (family, f"outlines:{plan_id}%", f"author:{plan_id}:%"),
    ).fetchall()
    return [{**dict(r), "last_error": _error(r["last_error"], is_own)} for r in rows]


def _skill_info(conn: sqlite3.Connection, ids) -> dict[str, dict[str, str]]:
    """Standard id -> {subject, description}, for showing which skills an idea or a week carries."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    try:
        rows = conn.execute(
            f"SELECT standard_id, subject, description FROM standards WHERE standard_id IN ({marks})",  # noqa: S608
            ids,
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    return {r[0]: {"subject": r[1] or "", "description": r[2] or ""} for r in rows}


def _idea(o, info: dict[str, dict[str, str]]) -> dict[str, Any]:
    return {
        "option_id": o.option_id,
        "title": o.title,
        "hook": o.hook,
        "topic": o.topic,
        "activities": getattr(o, "activities", None),
        "effort": getattr(o, "effort", None),
        "skill_names": list(getattr(o, "skills", None) or []),
        "skills": [
            {
                "id": s,
                "subject": info.get(s, {}).get("subject", ""),
                "description": info.get(s, {}).get("description", ""),
            }
            for s in o.standard_ids
        ],
    }


def _plan_view(
    conn: sqlite3.Connection, family: str, plan: wp.WeekPlan, is_own: bool
) -> dict[str, Any]:
    options = plan.outlines.options if plan.outlines else []
    info = _skill_info(conn, [s for o in options for s in o.standard_ids])
    return {
        "plan_id": plan.plan_id,
        "week_start": plan.week_start,
        "status": plan.status,
        "picked_option": plan.picked_option,
        "packet_id": plan.packet_id,
        "needs_attention": plan.needs_attention,
        "held": plan.held,
        "facts_unchecked": _facts_unchecked(plan.written_packet_id),
        "pick_deadline": plan.pick_deadline,
        "outlines": [_idea(o, info) for o in options],
        "jobs": _plan_jobs(conn, family, plan.plan_id, is_own),
    }


def _picked_idea(plan: wp.WeekPlan):
    """The outline the plan picked, or None (no pick yet, or it is not among the outlines)."""
    if not (plan.outlines and plan.picked_option):
        return None
    try:
        return plan.outlines.get(plan.picked_option)
    except KeyError:
        return None


def _grade(conn: sqlite3.Connection, family: str, student_id: str) -> int | None:
    """The grade the engine and the author use (from the profile, the last week, or the birthday)."""
    row = conn.execute(
        "SELECT metadata_blob, plan_rules_blob FROM student_profiles WHERE family_id=? AND student_id=?",
        (family, student_id),
    ).fetchone()
    if row is None:
        return None
    try:
        return build_model_context(
            row[0],
            row[1],
            fallback_grade=pick_service._latest_packet_grade(conn, family, student_id),
        ).grade
    except Exception:  # an incomplete profile: show no grade rather than fail the page
        return None


def _weeks(
    conn: sqlite3.Connection, family: str, student_id: str, limit: int = 6
) -> list[dict[str, Any]]:
    """The child's recent weeks and every held one, newest first, so an earlier week can still be
    reviewed."""
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM week_plan WHERE family_id=? AND student_id=? ORDER BY week_start DESC LIMIT ?",
        (family, student_id, limit),
    ).fetchall()
    plans = [wp.row_to_plan(r) for r in rows]
    shown = {p.plan_id for p in plans}
    plans += [
        p for p in wp.held_plans_for_student(conn, family, student_id) if p.plan_id not in shown
    ]
    out = []
    for p in plans:
        picked = _picked_idea(p)
        out.append(
            {
                "plan_id": p.plan_id,
                "week_start": p.week_start,
                "status": p.status,
                "picked_title": picked.title if picked else None,
                "packet_id": p.written_packet_id,
                "held": p.held,
                "facts_unchecked": _facts_unchecked(p.written_packet_id),
            }
        )
    return out


def _held_weeks(held: list[wp.WeekPlan], latest: wp.WeekPlan | None) -> list[dict[str, Any]]:
    return [
        {
            "plan_id": p.plan_id,
            "week_start": p.week_start,
            "can_dismiss": latest is not None and p.plan_id != latest.plan_id,
        }
        for p in held
    ]


def _child(
    conn: sqlite3.Connection, family: str, student_id: str, metadata_blob: str | None, is_own: bool
) -> dict[str, Any]:
    meta = _meta(metadata_blob)
    plan = wp.latest_plan_for_student(conn, family, student_id)
    held = wp.held_plans_for_student(conn, family, student_id)
    return {
        "student_id": student_id,
        "name": (meta.get("name") or student_id).split()[0],
        "grade": _grade(conn, family, student_id),
        "demo": student_id == loop_integration.demo_student_id(family),
        "plan": _plan_view(conn, family, plan, is_own) if plan else None,
        "weeks": _weeks(conn, family, student_id),
        "steps": _steps(plan.status if plan else None),
        "held_weeks": _held_weeks(held, plan),
        "actions": _actions(plan, held),
    }


def _child_row(
    conn: sqlite3.Connection, family: str, student_id: str, is_own: bool
) -> dict[str, Any]:
    row = conn.execute(
        "SELECT metadata_blob FROM student_profiles WHERE family_id=? AND student_id=?",
        (family, student_id),
    ).fetchone()
    if row is None:
        raise _refuse(404, "No such child.")
    return _child(conn, family, student_id, row[0], is_own)


def _queue(conn: sqlite3.Connection, admin_family: str) -> dict[str, Any]:
    """The whole queue (every family's jobs)."""
    st = jobs.status(conn)
    waited = None
    if st["oldest_ready_run_after"]:
        waited = round(
            (jobs.utcnow() - jobs.parse_iso(st["oldest_ready_run_after"])).total_seconds()
        )
    return {
        "counts": st["counts"],
        "ready_now": st["ready_now"],
        "running": st["running"],
        "oldest_ready_wait_s": waited,
        # work is waiting, nothing is running and it has waited a while: the worker may be down
        "worker_may_be_down": bool(st["ready_now"] and not st["running"] and (waited or 0) > 90),
        "dead": [
            {**d, "last_error": _error(d["last_error"], d["family_id"] == admin_family)}
            for d in st["dead"]
        ],
    }


@router.get("/users")
def user_directory(request: Request, _family: str = Family):
    """All login accounts, including disabled accounts and families with no children."""
    conn = _open()
    try:
        users = {}
        for uid, username, disabled, fid, name, sid, blob in conn.execute(
            "SELECT u.id, u.username, u.disabled, f.family_id, f.name, s.student_id, s.metadata_blob "
            "FROM app_user u JOIN family f ON u.family_id=f.family_id "
            "LEFT JOIN student_profiles s ON s.family_id=f.family_id "
            "ORDER BY lower(u.username), s.student_id"
        ):
            user = users.setdefault(
                uid,
                {
                    "username": username,
                    "disabled": bool(disabled),
                    "family_id": fid,
                    "family": name,
                    "students": [],
                },
            )
            if sid is not None:
                user["students"].append({"id": sid, "name": _meta(blob).get("name") or sid})
        _audit(conn, request, None, "console.users", None, {"users": len(users)})
        return list(users.values())
    finally:
        conn.close()


@router.get("/students/{student_id}/history")
def student_history(
    student_id: str, request: Request, family: str = Student, admin_family: str = Family
):
    """Keep unfinished plans and saved packets without a plan visible too."""
    conn = _open()
    try:
        _look(conn, request, admin_family, family, "console.history", student_id)
        packets = {
            row["packet_id"]: dict(row)
            for row in conn.execute(
                "SELECT p.packet_id, p.week_of, p.subject, p.grade_level, p.status AS packet_status, "
                "d.packet_id IS NOT NULL AS structured, f.completed_at "
                "FROM weekly_packets p LEFT JOIN week_documents d USING (family_id, packet_id) "
                "LEFT JOIN packet_feedback f USING (family_id, student_id, packet_id) "
                "WHERE p.family_id=? AND p.student_id=? ORDER BY p.updated_at DESC",
                (family, student_id),
            )
        }
        weeks = []
        for row in conn.execute(
            "SELECT * FROM week_plan WHERE family_id=? AND student_id=?", (family, student_id)
        ):
            plan = wp.row_to_plan(row)
            packet = packets.pop(plan.written_packet_id, None)
            idea = _picked_idea(plan)
            weeks.append(
                {
                    "week_of": plan.week_start,
                    "plan_id": plan.plan_id,
                    "status": plan.status,
                    "needs_attention": plan.needs_attention,
                    "title": idea.title if idea else None,
                    "missing": bool(plan.written_packet_id and not packet),
                    **(packet or {}),
                }
            )
        weeks.extend(packets.values())
        return sorted(weeks, key=lambda week: week["week_of"] or "", reverse=True)
    finally:
        conn.close()


@router.get("/students/{student_id}/weekly-packets/{packet_id}/feedback")
def parent_feedback(
    student_id: str,
    packet_id: str,
    request: Request,
    family: str = Student,
    admin_family: str = Family,
):
    import packet_store
    from prep_check_cards import check_cards

    conn = _open()
    try:
        _look(conn, request, admin_family, family, "console.feedback", packet_id)
        if not conn.execute(
            "SELECT 1 FROM weekly_packets WHERE family_id=? AND student_id=? AND packet_id=?",
            (family, student_id, packet_id),
        ).fetchone():
            raise _refuse(404, "No such packet.")
        feedback = packet_store.get_packet_feedback(student_id, packet_id, family_id=family)
        if feedback and feedback["check_results"]:
            feedback["checks"] = check_cards(
                student_id, packet_id, _child_name(conn, family, student_id), family
            )
        return feedback
    finally:
        conn.close()


@router.get("/overview")
def overview(request: Request, admin_family: str = Family):
    """Every family with children, by name, the admin's own first (and shown even when empty)."""
    conn = _open()
    try:
        rows = conn.execute(
            "SELECT f.family_id, f.name, s.student_id, s.metadata_blob FROM family f "
            "LEFT JOIN student_profiles s ON s.family_id = f.family_id "
            "WHERE f.family_id = ? OR s.student_id IS NOT NULL "
            "ORDER BY f.family_id != ?, f.name, f.family_id, s.student_id",
            (admin_family, admin_family),
        ).fetchall()
        families: dict[str, dict[str, Any]] = {}
        for fid, name, sid, blob in rows:
            is_own = fid == admin_family
            group = families.setdefault(
                fid, {"family_id": fid, "name": name or fid, "own": is_own, "children": []}
            )
            if sid is not None:
                group["children"].append(_child(conn, fid, sid, blob, is_own))
        others = len(families) - (admin_family in families)
        if others and not _overview_audited_lately(conn, request):
            _audit(conn, request, None, "console.overview", None, {"families": others})
        return {
            "loop_switch": loop_integration.enabled(),
            "families": list(families.values()),
            "queue": _queue(conn, admin_family),
        }
    finally:
        conn.close()


OVERVIEW_AUDIT_EVERY_S = 600  # the console polls the overview every few seconds


def _overview_audited_lately(conn: sqlite3.Connection, request: Request) -> bool:
    """True when this admin's last ``console.overview`` row is under ten minutes old."""
    user = getattr(getattr(request.state, "user", None), "id", None)
    row = conn.execute(
        "SELECT MAX(created_at) FROM audit_log WHERE action='console.overview' AND user_id IS ?",
        (user,),
    ).fetchone()
    return bool(
        row[0] and (jobs.utcnow() - jobs.parse_iso(row[0])).total_seconds() < OVERVIEW_AUDIT_EVERY_S
    )


def _look(
    conn: sqlite3.Connection,
    request: Request,
    admin_family: str,
    theirs: str,
    action: str,
    target: str,
) -> None:
    """Audit a console request about another family's child or job (none for the admin's own).

    Called before the request's own 404 and 409 checks on purpose: a refusal still tells the admin
    something about that family (a 409 names the week's status), so a refused look is logged too."""
    if theirs != admin_family:
        _audit(conn, request, theirs, action, target)


@router.get("/students/{student_id}/feed-forward")
def feed_forward(
    student_id: str,
    request: Request,
    week: str | None = None,
    family: str = Student,
    admin_family: str = Family,
):
    """What the engine would pick for this child's next week, from mastery alone. No model call."""
    conn = _open()
    try:
        _look(conn, request, admin_family, family, "console.view", student_id)
        try:
            student = pick_service.get_student(conn, family, student_id)
        except pick_service.PickError as exc:
            raise _refuse(exc.status, exc.message) from exc
        latest = wp.latest_plan_for_student(conn, family, student_id)
        week_start = week or (latest.week_start if latest else _next_monday(None))
        context = build_model_context(
            student.metadata_blob,
            student.plan_rules_blob,
            fallback_grade=pick_service._latest_packet_grade(conn, family, student_id),
        )
        progress = _meta(student.progress_blob)
        known = {
            "mastered": len(progress.get("mastered_standards") or []),
            "developing": len(progress.get("developing_standards") or []),
            "rated": len(progress.get("standard_metadata") or {}),
        }
        standards, prereqs = load_candidate_inputs(get_db_path(), context.grade)
        try:
            chosen = select_week_standards(
                progress=student.progress_blob,
                standards=standards,
                prereqs=prereqs,
                grade=context.grade,
                seed=f"{student_id}:{week_start}",  # the same seed the outline step uses
            )
        except NoCandidates:
            return {"week_start": week_start, "grade": context.grade, "known": known, "skills": []}
        return {
            "week_start": week_start,
            "grade": context.grade,
            "known": known,
            "skills": [
                {
                    "standard_id": c.standard_id,
                    "subject": c.subject,
                    "grade": c.grade,
                    "description": c.description,
                    "reason": c.reason,
                }
                for c in chosen.items
            ],
        }
    finally:
        conn.close()


def _run_path(packet_id: str) -> str:
    try:
        from authoring.pipeline import runs_dir  # type: ignore
    except ImportError:  # pragma: no cover - package-relative import in some contexts
        from .authoring.pipeline import runs_dir  # type: ignore
    name = os.path.basename(packet_id)  # never a path from the request
    return os.path.join(runs_dir(), f"{name}.json")


def _run_record(packet_id: str) -> dict[str, Any] | None:
    """The authoring run record saved next to the week (cost, model, rewrites), if there is one."""
    return _read_run(_run_path(packet_id))


def _read_run(path: str) -> dict[str, Any] | None:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _child_name(conn: sqlite3.Connection, family: str, student_id: str) -> str:
    row = conn.execute(
        "SELECT metadata_blob FROM student_profiles WHERE family_id=? AND student_id=?",
        (family, student_id),
    ).fetchone()
    return (_meta(row[0] if row else None).get("name") or "the child").split()[0]


def _with_name(run: dict[str, Any] | None, name: str) -> dict[str, Any] | None:
    """The record with its warnings readable: it holds a placeholder where the name was."""
    if run:
        run["warnings"] = [
            str(w).replace("{{student_name}}", name) for w in run.get("warnings") or []
        ]
    return run


def _facts_unchecked(packet_id: str | None) -> bool:
    """Whether a written week went out without its fact audit (it failed, or was turned off).
    False for a week with no record, or one from before the audit existed."""
    try:
        path = _run_path(packet_id or "")
        return _audit_missed(path, os.stat(path).st_mtime_ns)
    except OSError:
        return False


@lru_cache(maxsize=512)  # the console asks for every child every few seconds
def _audit_missed(path: str, _changed: int) -> bool:
    return ((_read_run(path) or {}).get("audit") or {}).get("status") in ("not_audited", "off")


@router.get("/students/{student_id}/weeks/{plan_id}/review")
def review(
    student_id: str,
    plan_id: str,
    request: Request,
    family: str = Student,
    admin_family: str = Family,
):
    """Is this week well formed and well curated? Facts and flags from the saved week, no model call."""
    conn = _open()
    try:
        _look(conn, request, admin_family, family, "console.view", student_id)
        try:
            plan = wp.get_plan(conn, family, plan_id)
        except wp.PlanNotFound as exc:
            raise _refuse(404, "No such week.") from exc
        if plan.student_id != student_id:
            raise _refuse(404, "No such week.")
        packet_id = plan.written_packet_id
        if not packet_id:
            raise _refuse(409, "This week has not been written yet.")
        import week_store  # at call time: it snapshots the database path when imported

        week = week_store.get_week(student_id, packet_id, family_id=family)
        if week is None:
            raise _refuse(404, "The written week could not be found.")
        idea = _picked_idea(plan)
        planned = list(idea.standard_ids) if idea else []
        ids = planned + [s for d in week.days for s in d.standards]
        result = week_review.review_week(
            week,
            grade=_grade(conn, family, student_id) or 0,
            skills=_skill_info(conn, ids),
            planned=planned,
            run=_with_name(_run_record(packet_id), _child_name(conn, family, student_id)),
        ).to_dict()
        base = f"/api/loop-admin/students/{student_id}/weekly-packets/{packet_id}/print?doc="
        result.update(
            plan_id=plan.plan_id,
            week_start=plan.week_start,
            status=plan.status,
            packet_id=packet_id,
            documents=[
                {"doc": d, "label": label, "url": base + d}
                for d, label in (
                    ("packet", "Student packet"),
                    ("guide", "Teacher guide"),
                    ("prep", "Prep sheet"),
                )
            ],
        )
        return result
    finally:
        conn.close()


def _next_monday(latest_week: str | None) -> str:
    today = date.today()
    nxt = today + timedelta(days=7 - today.weekday())
    if latest_week and date.fromisoformat(latest_week) >= nxt:
        nxt = date.fromisoformat(latest_week) + timedelta(days=7)
    return nxt.isoformat()


def _ensure_job_runs(conn: sqlite3.Connection, job: jobs.Job) -> None:
    """A job that gave up is put back in the queue; one already waiting or running is left alone."""
    if job.state == "dead":
        jobs.retry_dead(conn, job.id)


def _require(plan: wp.WeekPlan | None, *statuses: str) -> wp.WeekPlan:
    if plan is None:
        raise _refuse(409, "This child has no week yet. Start a new week first.")
    if plan.status not in statuses:
        raise _refuse(409, f"Not possible while the week is “{plan.status}”.")
    return plan


@router.post("/students/{student_id}/actions/{action}")
def act(
    student_id: str,
    action: str,
    request: Request,
    body: ActionBody | None = None,
    family: str = Student,
    admin_family: str = Family,
):
    body = body or ActionBody()
    if action not in ACTIONS:  # before the audit row, so only a known name is ever recorded
        raise _refuse(404, "Unknown action.")
    conn = _open()
    try:
        _look(conn, request, admin_family, family, f"console.{action}", student_id)
        plan = wp.latest_plan_for_student(conn, family, student_id)
        try:
            _run(conn, family, student_id, plan, action, body)
        except pick_service.PickError as exc:
            raise _refuse(exc.status, exc.message) from exc
        except loop_state.IllegalTransition as exc:
            raise _refuse(409, str(exc)) from exc
        except print_week.PlanNotReady as exc:
            raise _refuse(409, f"Not possible while the week is “{exc.status}”.") from exc
        return {"child": _child_row(conn, family, student_id, family == admin_family)}
    finally:
        conn.close()


def _run(
    conn, family: str, student_id: str, plan: wp.WeekPlan | None, action: str, body: ActionBody
) -> None:
    if action == "new_week":
        week = body.week or _next_monday(plan.week_start if plan else None)
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", week) or date.fromisoformat(week).weekday() != 0:
            raise _refuse(422, "A week starts on a Monday (YYYY-MM-DD).")
        exists = conn.execute(
            "SELECT 1 FROM week_plan WHERE family_id=? AND student_id=? AND week_start=?",
            (family, student_id, week),
        ).fetchone()
        if exists:
            raise _refuse(409, f"There is already a week starting {week}.")
        wp.create_plan(conn, family, student_id, week)
    elif action == "skip_checkin":
        plan = _require(plan, "awaiting_feedback")
        res = loop_state.advance(
            conn,
            family,
            plan.plan_id,
            loop_state.Event("feedback_submitted", key=f"console:{plan.plan_id}"),
        )
        loop_integration.enqueue_outline(conn, family, res.plan.plan_id)
    elif action == "generate_ideas":
        plan = _require(plan, "outlining", "awaiting_pick", "expired")
        if plan.status == "outlining":  # the job exists or is missing: make sure it is queued
            _ensure_job_runs(conn, loop_integration.enqueue_outline(conn, family, plan.plan_id))
        else:  # fresh ideas now, in this request (a model call, so it can take a while)
            from llm import LLMError

            try:
                pick_service.regenerate(conn, family, student_id, plan.plan_id, limits=_NoCap())
            except LLMError as exc:
                raise _refuse(502, "The model could not write ideas just now. Try again.") from exc
    elif action == "pick":
        plan = _require(plan, "awaiting_pick")
        if body.option is None:
            raise _refuse(422, "Say which idea: a, b or c.")
        pick_service.pick(conn, family, student_id, body.option, plan.plan_id)
        loop_integration.enqueue_author(conn, family, plan.plan_id, body.option)
    elif action == "author_now":
        plan = _require(plan, "authoring")
        if plan.held:
            raise _refuse(409, "This week is written and held. Release it instead.")
        _ensure_job_runs(
            conn, loop_integration.enqueue_author(conn, family, plan.plan_id, plan.picked_option)
        )
    elif action in ("release", "dismiss"):
        held = _held(conn, family, student_id, body.plan_id)
        if action == "release":
            _release(conn, family, held)
        elif plan is None or plan.plan_id == held.plan_id:
            raise _refuse(409, "This is the child's newest week. Release it, or reset the weeks.")
        else:
            _dismiss(conn, family, held)
    elif action == "mark_printed":
        plan = _require(plan, "ready")
        print_week.mark_printed(conn, family, student_id, plan.plan_id)
    elif action == "reset_weeks":
        _reset(conn, family, student_id)
    else:
        raise _refuse(404, "Unknown action.")


def _held(
    conn: sqlite3.Connection, family: str, student_id: str, plan_id: str | None
) -> wp.WeekPlan:
    """The held week the request names. It must be named: the newest week can change between the
    page being drawn and the click."""
    if not plan_id:
        raise _refuse(422, "Say which week.")
    held = wp.held_plans_for_student(conn, family, student_id)
    plan = next((p for p in held if p.plan_id == plan_id), None)
    if plan is None:
        raise _refuse(409, "That week is not held.")
    return plan


def _dismiss(conn: sqlite3.Connection, family: str, plan: wp.WeekPlan) -> None:
    """Give up on a held week a newer one has replaced. The family never sees it."""
    for event in ("held_dismissed", "clear_attention"):
        loop_state.advance(conn, family, plan.plan_id, loop_state.Event(event))


def _release(conn: sqlite3.Connection, family: str, plan: wp.WeekPlan) -> None:
    """Hand a held week to the family as it is: the admin has read it. The plan moves first and
    the packet with it, so of a release and a dismiss at once only one takes effect."""
    packet_id = wp.packet_id_for(plan.plan_id)

    def give_packet(c: sqlite3.Connection) -> None:
        c.execute(
            "UPDATE weekly_packets SET status='ready' "
            "WHERE family_id=? AND student_id=? AND packet_id=?",
            (family, plan.student_id, packet_id),
        )

    done = loop_state.Event(
        "authoring_done", key=f"authored:{plan.plan_id}", payload={"packet_id": packet_id}
    )
    loop_state.advance(conn, family, plan.plan_id, done, also=give_packet)
    loop_state.advance(conn, family, plan.plan_id, loop_state.Event("clear_attention"))


def _reset(conn: sqlite3.Connection, family: str, student_id: str) -> None:
    """Throw away this child's weeks and the jobs for them (loop events go with each plan). The
    child, their progress and any saved packets stay. For testing."""
    plan_ids = [
        r[0]
        for r in conn.execute(
            "SELECT plan_id FROM week_plan WHERE family_id=? AND student_id=?", (family, student_id)
        )
    ]
    for pid in plan_ids:
        conn.execute(
            "DELETE FROM jobs WHERE family_id=? AND (idempotency_key LIKE ? OR idempotency_key LIKE ?)",
            (family, f"outlines:{pid}%", f"author:{pid}:%"),
        )
    conn.execute("DELETE FROM week_plan WHERE family_id=? AND student_id=?", (family, student_id))
    conn.commit()


@router.post("/seed-demo")
def seed_demo(family: str = Family):
    conn = _open()
    try:
        sid = loop_integration.seed_demo(conn, family)  # always in the admin's own family
        return {"child": _child_row(conn, family, sid, True)}
    finally:
        conn.close()


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: int, request: Request, admin_family: str = Family):
    conn = _open()
    try:
        job = jobs.get_job(conn, job_id)
        if job is None:
            raise _refuse(404, "No such job.")
        _look(conn, request, admin_family, job.family_id, "console.retry", f"job:{job_id}")
        if not jobs.retry_dead(conn, job_id):
            raise _refuse(409, "Only a job that gave up can be retried.")
        return {"queue": _queue(conn, admin_family)}
    finally:
        conn.close()
