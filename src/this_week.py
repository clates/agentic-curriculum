"""Read model for the parent's 'This week' home (M10.4): one card per child, one next action.

The next action is driven by the loop state on week_plan (see loop_state.py):
check_in, writing (we are working on it), pick, print, done. Raw status names never leave this
module's output as copy; the UI maps ``next_action`` to plain words.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import date, timedelta

try:  # Prefer package-relative import when available
    from . import week_plan as wp  # type: ignore
except ImportError:  # Fallback for direct script execution
    sys.path.insert(0, os.path.dirname(__file__))
    import week_plan as wp  # type: ignore

NEXT_ACTION = {
    "awaiting_feedback": "check_in",
    "outlining": "writing",
    "awaiting_pick": "pick",
    "expired": "pick",
    "authoring": "writing",
    "ready": "print",
    "printed": "done",
}


def upcoming_week_start(today: date) -> str:
    """Monday of the school week a brand-new plan is for (this week through Friday, else next)."""
    monday = today - timedelta(days=today.weekday())
    if today.weekday() >= 5:
        monday += timedelta(days=7)
    return monday.isoformat()


def first_name_of(metadata_blob: str | None) -> str:
    try:
        name = (json.loads(metadata_blob or "{}").get("name") or "").strip()
    except (ValueError, AttributeError):
        name = ""
    return name.split(" ")[0] if name else "Your child"


def _feedback_packet_id(
    conn: sqlite3.Connection, family_id: str, student_id: str, today: date
) -> str | None:
    """The most recent finished week for this child: what the Friday check-in is about.

    Once the child has a check-in, a newer week only counts when the family has used it: it has
    its own check-in; or it is a loop week that is printed or whose week has begun; or, for a week
    on no week plan (the plans a check-in writes in the background, which are the family's weeks
    when the loop is off), it was written before this Monday. So the plans a check-in writes
    never take the place of the week the parent just checked in on, but they become next
    Friday's check-in week once a new week starts.
    """
    monday = today - timedelta(days=today.weekday())
    row = conn.execute(
        "SELECT p.packet_id FROM weekly_packets p "
        "WHERE p.family_id=? AND p.student_id=? AND p.status='ready' AND ("
        "  NOT EXISTS (SELECT 1 FROM packet_feedback f "
        "    WHERE f.family_id=p.family_id AND f.student_id=p.student_id)"
        "  OR EXISTS (SELECT 1 FROM packet_feedback f "
        "    WHERE f.family_id=p.family_id AND f.packet_id=p.packet_id)"
        "  OR EXISTS (SELECT 1 FROM week_plan w "
        "    WHERE w.family_id=p.family_id AND w.packet_id=p.packet_id "
        "    AND (w.status='printed' OR w.week_start<=?))"
        "  OR (NOT EXISTS (SELECT 1 FROM week_plan w "
        "      WHERE w.family_id=p.family_id AND w.packet_id=p.packet_id)"
        "    AND substr(p.created_at, 1, 10) < ?)"
        ") ORDER BY p.week_of DESC, p.created_at DESC LIMIT 1",
        (family_id, student_id, today.isoformat(), monday.isoformat()),
    ).fetchone()
    return row[0] if row else None


def this_week_cards(conn: sqlite3.Connection, family_id: str, today: date) -> dict:
    """One card per child. A child with no plan yet gets one created (idempotent)."""
    conn.row_factory = sqlite3.Row
    kids = conn.execute(
        "SELECT student_id, metadata_blob FROM student_profiles WHERE family_id=? "
        "ORDER BY student_id",
        (family_id,),
    ).fetchall()
    cards = []
    for kid in kids:
        plan = wp.latest_plan_for_student(conn, family_id, kid["student_id"])
        if plan is None:
            plan = wp.create_plan(conn, family_id, kid["student_id"], upcoming_week_start(today))
        cards.append(
            {
                "student_id": kid["student_id"],
                "first_name": first_name_of(kid["metadata_blob"]),
                "plan_id": plan.plan_id,
                "week_start": plan.week_start,
                "next_action": NEXT_ACTION[plan.status],
                "options_expired": plan.status == "expired",
                "needs_attention": plan.needs_attention,
                "pick_deadline": plan.pick_deadline,
                "print_deadline": plan.print_deadline,
                "packet_id": plan.packet_id,
                "feedback_packet_id": _feedback_packet_id(
                    conn, family_id, kid["student_id"], today
                ),
            }
        )
    return {"children": cards}
