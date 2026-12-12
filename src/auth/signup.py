"""How a family gets in: the sign-up mode, and invite requests from the landing page.

``SIGNUP_MODE`` picks one of two ways, read at call time by the API and by the web app:

- ``invite`` (the default, and what any unknown value means): sign-up needs an invite code. The
  landing page shows a form that asks for one; an admin sends the code from the admin page.
- ``open``: anyone can create an account with an email they can confirm. No invite code.

An invite request keeps only an email and, if given, the grades the family teaches. It is deleted
when that email confirms an account, or when an admin removes it. The request route answers the
same whether or not the email asked before or has an account, in body, status and time: it checks
the form and counts the request against the caller's address (the same limit as resending a
sign-in code) before it answers, and only stores the request after the answer has gone
(``keep_request``). An email that asks again within ``REASK_QUIET_S`` changes nothing. No mail goes
out until an admin presses "Send an invite".
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import mailer
import ntfy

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
    address: str = ""  # with "ok": the normalized email and grades to hand to keep_request
    grades: str = ""


def clean_grades(raw: list[str]) -> str:
    """Known grades only, in school order, as ``K,1,2``. Raises RegistrationError otherwise."""
    picked = {g.strip().upper() for g in raw}
    if not picked <= set(GRADES):
        raise registration.RegistrationError("Choose grades from kindergarten to grade 8.")
    return ",".join(g for g in GRADES if g in picked)


def request_invite(email: str, grades: list[str], ip: str) -> Result:
    """Check the form and count the request against the caller's address. Reads nothing about the
    email, so the answer can't depend on it; ``keep_request`` stores it after the answer."""
    address = registration.normalize_email(email)
    if not address:
        raise registration.RegistrationError("Enter a valid email address.")
    picked = clean_grades(grades)
    conn = store.connect()
    try:
        wait = lockout.reserve_ip(conn, ip, clock.now())
    finally:
        conn.close()
    if wait > 0:
        return Result("locked", retry_after=int(wait))
    return Result("ok", address=address, grades=picked)


def keep_request(address: str, grades: str) -> None:
    """Store a checked request. Runs as a background task after the answer has been sent, so how
    long this takes (a write or none, a known email or not) says nothing to the caller. A failure
    is logged by type only. A new request sends the operator a note."""
    try:
        conn = store.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                new = _save_request(conn, address, grades, clock.now())
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 - the answer is gone; nothing to tell the caller
        logger.warning("invite request not kept: %s", type(exc).__name__)
        return
    if new:
        tell_operator_later()


def _save_request(conn: sqlite3.Connection, address: str, grades: str, now: float) -> bool:
    """Inside the transaction: True when this is a new, stored request."""
    found = conn.execute("SELECT 1 FROM invite_request WHERE email=?", (address,)).fetchone()
    if found:  # counted again only when the last counted ask is over REASK_QUIET_S old
        conn.execute(
            "UPDATE invite_request SET last_requested_at=?, times_asked=times_asked+1, "
            "grades=CASE WHEN ?='' THEN grades ELSE ? END "
            "WHERE email=? AND last_requested_at <= ?",
            (now, grades, grades, address, now - REASK_QUIET_S),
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
        "INSERT INTO invite_request (request_id, email, grades, requested_at, last_requested_at) "
        "VALUES (?,?,?,?,?)",
        (uuid.uuid4().hex, address, grades, now, now),
    )
    return True


def forget_request(conn: sqlite3.Connection, email: str) -> None:
    """The email now has an account: its request is no longer needed."""
    conn.execute("DELETE FROM invite_request WHERE email=?", (email,))


def _iso(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds")


def list_requests(conn: sqlite3.Connection) -> list[dict]:
    """Waiting requests first (oldest first), then the ones already sent an invite."""
    rows = conn.execute(
        "SELECT request_id, email, grades, requested_at, last_requested_at, times_asked, "
        "invited_at FROM invite_request "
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
        }
        for r in rows
    ]


def send_invite(conn: sqlite3.Connection, request_id: str, created_by: str | None):
    """Make an invite code for a request and mark it sent. Returns (email, code, expires) or None
    when there is no such request. The caller mails the code (``mail_invite_later``)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT email FROM invite_request WHERE request_id=?", (request_id,)
        ).fetchone()
        if row is None:
            conn.execute("ROLLBACK")
            return None
        code, expires = store.create_invite(conn, created_by)
        conn.execute(
            "UPDATE invite_request SET invited_at=? WHERE request_id=?", (clock.now(), request_id)
        )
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


def tell_operator_later() -> threading.Thread:
    """A push to the operator's topic. It names no one: the email stays on the admin page."""
    thread = threading.Thread(
        target=ntfy.notify,
        args=("New invite request", "A family asked for an invite. Open Admin to send one."),
        daemon=True,
    )
    thread.start()
    return thread
