"""How a family gets in: the sign-up mode, and invite requests.

``SIGNUP_MODE`` picks one of two ways, read at call time by the API:

- ``invite`` (the default, and what any unknown value means): ``POST /auth/register`` needs an
  invite code.
- ``open``: anyone can create an account with an email they can confirm. No invite code.

``POST /auth/request-invite`` keeps an email, a short note on why the family would like to try
homeschooling (required, ``REASON_MAX`` characters at most, whitespace collapsed to single spaces)
and, if given, the grades the family teaches. Only
admins see the requests, through ``/admin-api/invite-requests``, which can send one an invite code
by mail or remove it. A request is deleted when its email confirms an account, or when an admin
removes it.

The request route checks the form and counts the request against the caller's address (the same
limit as resending a sign-in code), then answers; the email is read and stored only after the
answer has been sent (``keep_request``). An email that asks again within ``REASK_QUIET_S`` changes
nothing; a later counted ask keeps its grades (if any) and its note. Past ``MAX_WAITING`` waiting requests new ones are dropped (logged, same answer). No
mail goes to the person who asked until an admin sends the invite.

A request stored for the first time queues a notice to the operator, and "send" queues the invite;
``invite_mail`` sends both.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from . import clock, invite_mail, lockout, registration, store

logger = logging.getLogger(__name__)

MODES = ("invite", "open")
GRADES = ("K", "1", "2", "3", "4", "5", "6", "7", "8")
# Past this many waiting requests, new ones are dropped (the answer stays the same). A guard
# against a flood from many addresses, far above what a pilot needs.
MAX_WAITING = 5000
# A quiet limit per email: asking again within this many seconds of the last counted ask changes
# nothing (the answer is the same), so repeats can't run up times_asked or keep rewriting grades.
REASK_QUIET_S = 3600
# The note on why the family would like to try homeschooling: required, at most this many characters
# once trimmed. The form stops typing at the same length.
REASON_MAX = 500


def signup_mode() -> str:
    """``open`` only when SIGNUP_MODE says so exactly; anything else is ``invite``."""
    value = os.environ.get("SIGNUP_MODE", "").strip().lower()
    return value if value in MODES else "invite"


def invite_required() -> bool:
    return signup_mode() == "invite"


@dataclass(frozen=True)
class Result:
    kind: str  # "ok" | "locked"
    retry_after: int = 0
    address: str = ""  # with "ok": the normalized email, grades and note to hand to keep_request
    grades: str = ""
    reason: str = ""


def clean_grades(raw: list[str]) -> str:
    """Known grades only, in school order, as ``K,1,2``. Raises RegistrationError otherwise."""
    picked = {g.strip().upper() for g in raw}
    if not picked <= set(GRADES):
        raise registration.RegistrationError("Choose grades from kindergarten to grade 8.")
    return ",".join(g for g in GRADES if g in picked)


def clean_reason(raw: str) -> str:
    """The note on one line: control characters and runs of whitespace become one space, ends
    trimmed. Raises RegistrationError when it is empty or longer than REASON_MAX."""
    text = "".join(" " if unicodedata.category(c) == "Cc" else c for c in raw)
    text = " ".join(text.split())
    if not text:
        raise registration.RegistrationError(
            "Tell me a little about why you\u2019d like to try homeschooling."
        )
    if len(text) > REASON_MAX:
        raise registration.RegistrationError(f"Keep it to {REASON_MAX} characters, please.")
    return text


def request_invite(email: str, grades: list[str], ip: str, reason: str = "") -> Result:
    """Check the form and count the request against the caller's address. Reads nothing about the
    email, so the answer can't depend on it; ``keep_request`` stores it after the answer."""
    address = registration.normalize_email(email)
    if not address:
        raise registration.RegistrationError("Enter a valid email address.")
    picked = clean_grades(grades)
    why = clean_reason(reason)
    conn = store.connect()
    try:
        wait = lockout.reserve_ip(conn, ip, clock.now())
    finally:
        conn.close()
    if wait > 0:
        return Result("locked", retry_after=int(wait))
    return Result("ok", address=address, grades=picked, reason=why)


def keep_request(address: str, grades: str, reason: str) -> None:
    """Store a checked request. Runs as a background task after the answer has been sent, so the
    answer goes out before the email is read. A failure is logged by type only. A request stored for
    the first time queues the operator's notice in the same transaction."""
    try:
        conn = store.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                is_new = _save_request(conn, address, grades, reason, clock.now())
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 - the answer is gone; nothing to tell the caller
        logger.warning("invite request not kept: %s", type(exc).__name__)
        return
    if is_new:
        invite_mail.wake()


def _save_request(
    conn: sqlite3.Connection, address: str, grades: str, reason: str, now: float
) -> bool:
    """Inside the transaction: store a new request, count a repeat, or drop it. True when new."""
    found = conn.execute("SELECT 1 FROM invite_request WHERE email=?", (address,)).fetchone()
    if found:  # counted again only when the last counted ask is over REASK_QUIET_S old
        conn.execute(
            "UPDATE invite_request SET last_requested_at=?, times_asked=times_asked+1, "
            "grades=CASE WHEN ?='' THEN grades ELSE ? END, reason=? "
            "WHERE email=? AND last_requested_at <= ?",
            (now, grades, grades, reason, address, now - REASK_QUIET_S),
        )
        return False
    if store.get_user(conn, address):  # already has an account: nothing to keep
        return False
    (waiting,) = conn.execute(
        "SELECT COUNT(*) FROM invite_request WHERE invited_at IS NULL"
    ).fetchone()
    if waiting >= MAX_WAITING:
        logger.warning("invite request dropped: %d already waiting", waiting)
        return False
    request_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO invite_request "
        "(request_id, email, grades, reason, requested_at, last_requested_at) "
        "VALUES (?,?,?,?,?,?)",
        (request_id, address, grades, reason, now, now),
    )
    invite_mail.queue_notice(conn, request_id)
    return True


def _iso(seconds: float | None) -> str | None:
    if seconds is None:
        return
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds")


def _mail_state(state: str | None, problem: str | None, invited_at: float | None) -> str:
    """Where the latest invite's email is: none, sending, retrying, sent, failed, or unknown (made
    before the app kept track of whether the email went out)."""
    if state is None:
        return "none" if invited_at is None else "unknown"
    if state in ("queued", "sending"):
        return "retrying" if problem else "sending"
    return state


def list_requests(conn: sqlite3.Connection) -> list[dict]:
    """Requests with no invite out first (oldest first), then the ones sent one."""
    rows = conn.execute(
        "SELECT r.request_id, r.email, r.grades, r.requested_at, r.last_requested_at, "
        "r.times_asked, r.invited_at, r.reason, m.state, m.attempts, m.problem "
        "FROM invite_request r "
        "LEFT JOIN invite_mail m ON m.request_id = r.request_id AND m.kind = 'invite' "
        "ORDER BY r.invited_at IS NOT NULL AND COALESCE(m.state, 'sent') = 'sent', "
        "COALESCE(r.invited_at, r.requested_at)"
    ).fetchall()
    return [
        {
            "id": r[0],
            "email": r[1],
            "grades": [g for g in r[2].split(",") if g],
            "requested_at": _iso(r[3]),
            "last_requested_at": _iso(r[4]),
            "times_asked": r[5],
            "invited_at": _iso(r[6]),
            "reason": r[7],
            "mail": _mail_state(r[8], r[10], r[6]),
            "problem": r[10],
        }
        for r in rows
    ]


class HasAccount(Exception):
    """The request's email already has an account: no invite is made."""


def send_invite(
    conn: sqlite3.Connection,
    request_id: str,
    created_by: str | None,
    signup_url: str,
    audit: Callable[[sqlite3.Connection], None] | None = None,
) -> str | None:
    """Queue an invite for a request (``invite_mail`` makes the code and sends it). Returns its
    email, or None when there is no such request; raises HasAccount when that email already has an
    account. ``audit`` runs inside the same transaction, so both commit together."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT email FROM invite_request WHERE request_id=?", (request_id,)
        ).fetchone()
        if row is None:
            conn.execute("ROLLBACK")
            return None
        if store.get_user(conn, row[0]):
            raise HasAccount
        invite_mail.queue_invite(conn, request_id, created_by, signup_url)
        if audit is not None:
            audit(conn)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    invite_mail.wake()
    return row[0]


def remove_request(conn: sqlite3.Connection, request_id: str) -> bool:
    return (
        conn.execute("DELETE FROM invite_request WHERE request_id=?", (request_id,)).rowcount == 1
    )
