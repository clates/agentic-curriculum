"""The weekly emails to a parent: check in, pick a theme, last call, and "ready to print".

The scheduler queues each one as a ``send_notice`` job; ``job_handlers_real`` calls ``send`` here.
What an email says is worked out when it is sent, not when it was queued: a parent who has already
checked in or picked gets nothing, and children who became ready meanwhile are included. A failed
send raises, so the job is retried. A worker that dies between sending and recording it sends the
email twice; that is preferred to losing it.

Only addresses in ``PARENT_EMAILS_TO`` (comma-separated, off when unset) are ever mailed, and only
when one is the confirmed email of an account in that family. Bodies hold the children's first
names, so they are never logged, and subjects hold no name.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from datetime import date, datetime, timedelta

try:
    from . import jobs, mailer, scheduler  # type: ignore
    from .this_week import feedback_packet_id  # type: ignore
except ImportError:
    import jobs  # type: ignore
    import mailer  # type: ignore
    import scheduler  # type: ignore
    from this_week import feedback_packet_id  # type: ignore

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(hours=12)  # a reminder this late says something no longer true

# notice -> (the plan status it is about, subject, body)
NOTICES = {
    "checkin": (
        "awaiting_feedback",
        "How did this week go?",
        "It's time for the Friday check-in for {names}. It takes a couple of minutes, and your "
        "answers shape next week.\n\n"
        "If you skip it, we'll still plan next week.\n",
    ),
    "nudge": (
        "awaiting_pick",
        "Pick next week's theme",
        "Three ideas for next week are ready for {names}.\n\n"
        "If you haven't picked by noon on Sunday, we'll choose one for you.\n",
    ),
    "lastcall": (
        "awaiting_pick",
        "Pick a theme by noon today",
        "Next week's theme is still open for {names}.\n\n"
        "If you haven't picked by noon today, we'll choose one for you.\n",
    ),
    "ready": (
        "ready",
        "A week is ready to print",
        "The week of {week} is written and ready to print for {names}.\n",
    ),
}


def allowed() -> set[str]:
    return {
        a.strip().lower() for a in os.environ.get("PARENT_EMAILS_TO", "").split(",") if a.strip()
    }


def recipients(conn: sqlite3.Connection, family_id: str) -> list[str]:
    """The confirmed emails of this family's working accounts that are on the list."""
    on_list = allowed()
    if not on_list:
        return []
    rows = conn.execute(
        "SELECT username FROM app_user WHERE family_id=? AND disabled=0 "
        "AND email_verified_at IS NOT NULL AND username LIKE '%_@_%' ORDER BY username",
        (family_id,),
    )
    return [r[0] for r in rows if r[0].lower() in on_list]


def _names(metadata_blobs: list[str | None]) -> str:
    names = []
    for blob in metadata_blobs:
        words = str(json.loads(blob or "{}").get("name") or "").split()
        names.append(words[0] if words else "your child")
    names = list(dict.fromkeys(names))
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _link() -> str:
    host = os.environ.get("AUTH_ALLOWED_HOSTS", "").split(",")[0].strip()
    return f"\nOpen This week: https://{host}/week\n" if host else ""


def send(conn: sqlite3.Connection, job: jobs.Job, now: datetime | None = None) -> str:
    """Send this notice if it still applies. Returns "sent", or why there was nothing to send.
    Raises MailError."""
    now = now or jobs.utcnow()
    notice = job.payload["notice"]
    status, subject, body = NOTICES[notice]
    to = recipients(conn, job.family_id)
    if not to:
        return "no listed address"
    if notice != "ready" and now - jobs.parse_iso(job.created_at) > STALE_AFTER:
        return "too late"
    # A reminder covers every child of the family still waiting; "ready" is about one week.
    which, value = (
        ("p.plan_id", job.payload["plan_id"])
        if notice == "ready"
        else ("p.week_start", job.payload["week_start"])
    )
    rows = conn.execute(
        "SELECT p.student_id, p.week_start, p.pick_deadline, s.metadata_blob "
        "FROM week_plan p JOIN student_profiles s "
        "ON s.student_id=p.student_id AND s.family_id=p.family_id "
        f"WHERE p.family_id=? AND p.status=? AND {which}=? ORDER BY s.student_id",  # noqa: S608
        (job.family_id, status, value),
    ).fetchall()
    if notice in ("nudge", "lastcall"):
        rows = [r for r in rows if not r[2] or r[2] > jobs.iso(now)]
    if notice == "checkin":  # a child with no written week has nothing to check in on
        today = now.astimezone(scheduler.family_tz(conn, job.family_id)).date()
        rows = [r for r in rows if feedback_packet_id(conn, job.family_id, r[0], today)]
    if not rows:
        return "nothing waiting"
    if missing := mailer.missing():
        raise mailer.MailError("mail is off: set " + " and ".join(missing), "setting")
    monday = date.fromisoformat(rows[0][1])
    text = body.format(names=_names([r[3] for r in rows]), week=f"{monday:%B} {monday.day}")
    if refused := mailer.send(to, subject, text + _link()):
        logger.warning("%s email: %d of %d addresses refused", notice, refused, len(to))
    return "sent"
