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

With ``ADMIN_NOTIFY_EMAIL`` set (comma-separated; unset means off), each request stored for the
first time sends the operator one mail with the grades, never the email or the note. At most
``NOTIFY_MAX`` go out in ``NOTIFY_WINDOW_S``, counted in ``audit_log`` so the limit holds across
processes and restarts. A mail that fails is logged by type, counts towards the limit and is not
retried; the request stays in the admin list.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import mailer

from . import clock, lockout, registration, store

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

# The operator's mails: at most this many in any window this long, so a flood can't fill the inbox.
NOTIFY_MAX = 10
NOTIFY_WINDOW_S = 24 * 3600
NOTIFY_ACTION = "invite_requests.notify"
NOTIFY_SUBJECT = "New CurricuLearn invite request"
NOTIFY_BODY = (
    "A family asked for an invite.\n\n"
    "Grades: {grades}\n\n"
    'To answer, sign in as an admin and open "Admin". The request is under "Invite requests".\n'
)
NOTIFY_LAST = (
    "\nThis is the last of these mails for now: at most {max} are sent in 24 hours. "
    "Later requests are still listed there.\n"
)

INVITE_SUBJECT = "Your CurricuLearn invite"
INVITE_BODY = (
    "Thanks for asking about CurricuLearn. Here is your invite code:\n\n"
    "{code}\n\n"
    "It works once, until {expires}.\n\n"
    "To create your account, open {signup_url} and enter the code with your email and a "
    "password.\n\n"
    "If you didn't ask for this, you can ignore this email.\n"
)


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
            "Tell us a little about why you\u2019d like to try homeschooling."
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
    the first time is then mailed to the operator, after the commit."""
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
        _notify_operator(grades)  # never the note: it is the family's own words


def _notify_operator(grades: str) -> None:
    """Mail ADMIN_NOTIFY_EMAIL about one new request. Any failure is logged by type only."""
    to = [a.strip() for a in os.environ.get("ADMIN_NOTIFY_EMAIL", "").split(",") if a.strip()]
    if not to:
        return
    try:
        left = _claim_notice(clock.now())
        if left is None:
            return
        body = NOTIFY_BODY.format(grades=grades.replace(",", ", ") or "not given")
        if left == 0:
            body += NOTIFY_LAST.format(max=NOTIFY_MAX)
        mailer.send(to, NOTIFY_SUBJECT, body, fallback_from=to[0])
    except Exception as exc:  # noqa: BLE001 - the request is stored; the admin list has it
        logger.warning("operator not told of an invite request: %s", type(exc).__name__)


def _claim_notice(now: float) -> int | None:
    """Count one mail against the limit, before it is sent. Returns how many are left, or None
    when the limit is reached."""
    conn = store.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")  # two processes can't both take the last one
        try:
            (sent,) = conn.execute(
                "SELECT COUNT(*) FROM audit_log WHERE action=? AND created_at > ?",
                (NOTIFY_ACTION, _audit_time(now - NOTIFY_WINDOW_S)),
            ).fetchone()
            if sent < NOTIFY_MAX:
                conn.execute(
                    "INSERT INTO audit_log (action, created_at) VALUES (?,?)",
                    (NOTIFY_ACTION, _audit_time(now)),
                )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return NOTIFY_MAX - sent - 1 if sent < NOTIFY_MAX else None


def _audit_time(seconds: float) -> str:  # the same text as admin_api's audit rows
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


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
    conn.execute(
        "INSERT INTO invite_request "
        "(request_id, email, grades, reason, requested_at, last_requested_at) "
        "VALUES (?,?,?,?,?,?)",
        (uuid.uuid4().hex, address, grades, reason, now, now),
    )
    return True


def _iso(seconds: float | None) -> str | None:
    if seconds is None:
        return
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds")


def list_requests(conn: sqlite3.Connection) -> list[dict]:
    """Waiting requests first (oldest first), then the ones already sent an invite."""
    rows = conn.execute(
        "SELECT request_id, email, grades, requested_at, last_requested_at, times_asked, "
        "invited_at, reason FROM invite_request "
        "ORDER BY invited_at IS NOT NULL, COALESCE(invited_at, requested_at)"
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
        }
        for r in rows
    ]


class HasAccount(Exception):
    """The request's email already has an account: no invite is made."""


def send_invite(
    conn: sqlite3.Connection,
    request_id: str,
    created_by: str | None,
    audit: Callable[[sqlite3.Connection], None] | None = None,
):
    """Make an invite code for a request and mark it sent. Returns (email, code, expires) or None
    when there is no such request; raises HasAccount when its email already has an account.
    ``audit`` runs inside the same transaction, so the audit row and the invite commit together.
    The caller mails the code (``mail_invite_later``)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT email FROM invite_request WHERE request_id=?", (request_id,)
        ).fetchone()
        if row is None:
            conn.execute("ROLLBACK")
            return
        if store.get_user(conn, row[0]):
            raise HasAccount
        code, expires = store.create_invite(conn, created_by)
        conn.execute(
            "UPDATE invite_request SET invited_at=? WHERE request_id=?", (clock.now(), request_id)
        )
        if audit is not None:
            audit(conn)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return row[0], code, expires


def remove_request(conn: sqlite3.Connection, request_id: str) -> bool:
    return (
        conn.execute("DELETE FROM invite_request WHERE request_id=?", (request_id,)).rowcount == 1
    )


def _mail_invite(email: str, code: str, expires: float, signup_url: str) -> None:
    """Any failure is logged by type only. The admin can send a new invite."""
    when = datetime.fromtimestamp(expires, UTC)
    day = f"{when:%B} {when.day}, {when.year}"
    try:
        mailer.send(
            email,
            INVITE_SUBJECT,
            INVITE_BODY.format(code=code, expires=day, signup_url=signup_url),
        )
    except Exception as exc:  # noqa: BLE001 - a bad port or an outbox OSError count too
        logger.warning("invite not sent: %s", type(exc).__name__)


def mail_invite_later(email: str, code: str, expires: float, signup_url: str) -> threading.Thread:
    thread = threading.Thread(
        target=_mail_invite, args=(email, code, expires, signup_url), daemon=True
    )
    thread.start()
    return thread
