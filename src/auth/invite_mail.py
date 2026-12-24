"""The emails about invite requests: a notice to the operator, and the invite to the family.

Both are rows in ``invite_mail``, written in the same transaction as what they are about, and sent
by one thread in the app (``start``), so a restart or a mail server that is down loses none. The
app sends them, not the job worker: a worker writing a week is busy for minutes, may not be running
at all, and its jobs belong to a family, which these don't.

A failed try is repeated after each wait in ``RETRY_S``; then the row is ``failed``, and the admin
panel offers to send it again. A sender that dies mid-send is given up on after ``CLAIM_S``, which
costs a try. The family may then get two emails; both say to use the newest code.

A code is made for each try and stored (as a hash) only once the mail server has accepted the
email, so a code that was never sent never works, and no plain code is kept or logged.

``ADMIN_NOTIFY_EMAIL`` (comma-separated) gets the notices: the grades, never the family's email or
note. At most ``NOTIFY_MAX`` are sent in ``NOTIFY_WINDOW_S``, counted in ``audit_log`` when one is
accepted; past that they are dropped. Failures are logged by type only.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import mailer

from . import clock, store

logger = logging.getLogger(__name__)

RETRY_S = (60, 300, 1800)  # the wait after the first, second and third failed try
MAX_ATTEMPTS = len(RETRY_S) + 1
CLAIM_S = 180  # well above a slow send; the mailer gives up on a silent server after 15 s
POLL_S = 5.0

# The operator's mails: at most this many in any window this long, so a flood can't fill the inbox.
NOTIFY_MAX = 10
NOTIFY_WINDOW_S = 24 * 3600
NOTIFY_ACTION = "invite_requests.notify"
TEST_MAX = 5
TEST_WINDOW_S = 600
TEST_ACTION = "invite_requests.test_email"

NOTIFY_SUBJECT = "New OtterOtter invite request"
NOTIFY_BODY = (
    "A family asked for an invite.\n\n"
    "Grades: {grades}\n\n"
    'To answer, sign in as an admin and open "Admin". The request is under "Invite requests".\n'
)
NOTIFY_LAST = (
    "\nThis is the last of these mails for now: at most {max} are sent in 24 hours. "
    "Later requests are still listed there.\n"
)
TEST_SUBJECT = "OtterOtter test email"
TEST_BODY = "This is the test email you asked for. Emails about new invite requests come here.\n"
INVITE_SUBJECT = "Your OtterOtter invite"
INVITE_BODY = (
    "Thanks for asking about OtterOtter. Here is your invite code:\n\n"
    "{code}\n\n"
    "It works once, until {expires}. If you got more than one of these emails, use the code in "
    "the newest one.\n\n"
    "To create your account, open {signup_url} and enter the code with your email and a "
    "password.\n\n"
    "If you didn't ask for this, you can ignore this email.\n"
)

_wake = threading.Event()


@dataclass(frozen=True)
class Mail:
    request_id: str
    kind: str  # "notice" | "invite"
    claim: str
    attempts: int
    email: str
    grades: str
    signup_url: str | None
    created_by: str | None
    last: bool = False  # a notice that takes the last place in the daily limit


# --- settings ------------------------------------------------------------------------------


def operators() -> list[str]:
    return [a.strip() for a in os.environ.get("ADMIN_NOTIFY_EMAIL", "").split(",") if a.strip()]


def notices_missing() -> list[str]:
    """The settings to add before the operator gets any notice; empty when they are on."""
    to = operators()
    no_address = [] if to else ["ADMIN_NOTIFY_EMAIL"]
    return no_address + mailer.missing(fallback_from=to[0] if to else "the address to be set")


def warn_if_off() -> None:
    """At start-up: say in the log that nobody will be told of new requests."""
    if missing := notices_missing():
        logger.warning("no emails about new invite requests: set %s", " and ".join(missing))


# --- the queue -----------------------------------------------------------------------------


@contextmanager
def _write():
    """A connection inside one write transaction."""
    conn = store.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def queue_notice(conn: sqlite3.Connection, request_id: str) -> None:
    """Inside the transaction that stores a new request. Nothing is queued with notices off."""
    if not notices_missing():
        conn.execute(
            "INSERT INTO invite_mail (request_id, kind, next_at) VALUES (?,'notice',?)",
            (request_id, clock.now()),
        )


def queue_invite(
    conn: sqlite3.Connection, request_id: str, created_by: str | None, signup_url: str
) -> None:
    """Inside the caller's transaction: send this request an invite, with a full set of tries.
    One that is being sent right now is left alone."""
    now = clock.now()
    conn.execute(
        "INSERT INTO invite_mail (request_id, kind, next_at, signup_url, created_by) "
        "VALUES (?,'invite',?,?,?) ON CONFLICT (request_id, kind) DO UPDATE SET "
        "state='queued', attempts=0, next_at=excluded.next_at, claim=NULL, problem=NULL, "
        "signup_url=excluded.signup_url, created_by=excluded.created_by "
        "WHERE state <> 'sending' OR next_at <= excluded.next_at",
        (request_id, now, signup_url, created_by),
    )


def unsent_notices(conn: sqlite3.Connection) -> int:
    """Notices that failed at least once and aren't out, for families not yet sent an invite."""
    (n,) = conn.execute(
        "SELECT COUNT(*) FROM invite_mail m JOIN invite_request r USING (request_id) "
        "WHERE m.kind='notice' AND m.state <> 'sent' AND m.problem IS NOT NULL "
        "AND r.invited_at IS NULL"
    ).fetchone()
    return n


_DUE = "state IN ('queued','sending') AND next_at <= ?"


def _claim() -> Mail | None:
    """Take the next mail that is due, invites first, or None."""
    now = clock.now()
    conn = store.connect()
    try:  # the usual answer is no: find that out without the write lock
        if not conn.execute(f"SELECT 1 FROM invite_mail WHERE {_DUE} LIMIT 1", (now,)).fetchone():
            return None
    finally:
        conn.close()
    with _write() as conn:
        while row := conn.execute(
            "SELECT m.request_id, m.kind, m.attempts, r.email, r.grades, m.signup_url, "
            "m.created_by FROM invite_mail m JOIN invite_request r USING (request_id) "
            f"WHERE {_DUE} ORDER BY m.kind='notice', r.requested_at LIMIT 1",
            (now,),
        ).fetchone():
            request_id, kind, attempts = row[:3]
            mine = (request_id, kind)
            if attempts >= MAX_ATTEMPTS:  # its last sender died
                conn.execute(
                    "UPDATE invite_mail SET state='failed', claim=NULL, "
                    "problem=COALESCE(problem,'other') WHERE request_id=? AND kind=?",
                    mine,
                )
                continue
            last = False
            if kind == "notice":
                sent, going = _notices_used(conn, now)
                if sent >= NOTIFY_MAX:
                    conn.execute("DELETE FROM invite_mail WHERE request_id=? AND kind=?", mine)
                    continue
                if sent + going >= NOTIFY_MAX:  # wait to see whether that one gets through
                    conn.execute(
                        "UPDATE invite_mail SET next_at=? WHERE request_id=? AND kind=?",
                        (now + RETRY_S[0], *mine),
                    )
                    continue
                last = sent + going == NOTIFY_MAX - 1
            claim = uuid.uuid4().hex
            conn.execute(
                "UPDATE invite_mail SET state='sending', attempts=attempts+1, next_at=?, claim=? "
                "WHERE request_id=? AND kind=?",
                (now + CLAIM_S, claim, *mine),
            )
            return Mail(request_id, kind, claim, attempts + 1, *row[3:], last=last)
    return None


def _notices_used(conn: sqlite3.Connection, now: float) -> tuple[int, int]:
    """Notices accepted in the window, and ones another sender has in hand."""
    (going,) = conn.execute(
        "SELECT COUNT(*) FROM invite_mail WHERE kind='notice' AND state='sending' AND next_at > ?",
        (now,),
    ).fetchone()
    return _audited(conn, NOTIFY_ACTION, now - NOTIFY_WINDOW_S), going


def _audited(conn: sqlite3.Connection, action: str, since: float) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE action=? AND created_at > ?",
        (action, _audit_time(since)),
    ).fetchone()[0]


def _audit_time(seconds: float) -> str:  # the same text as admin_api's audit rows
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# --- sending -------------------------------------------------------------------------------


def drain(stopping: threading.Event | None = None) -> None:
    """Send everything that is due now. Once ``stopping`` is set the rest stays queued."""
    while not (stopping and stopping.is_set()) and (mail := _claim()):
        try:
            if mail.kind == "notice":
                _send_notice(mail)
            else:
                _send_invite(mail)
        except Exception as exc:  # noqa: BLE001 - a bad port or an outbox OSError count too
            logger.warning("invite email not sent (%s): %s", mail.kind, type(exc).__name__)
            _failed(mail, getattr(exc, "kind", "other"))


def _send_notice(mail: Mail) -> None:
    if notices_missing():
        raise mailer.MailError("notices are off", "setting")
    body = NOTIFY_BODY.format(grades=mail.grades.replace(",", ", ") or "not given")
    if mail.last:
        body += NOTIFY_LAST.format(max=NOTIFY_MAX)
    _to_operators(NOTIFY_SUBJECT, body)
    with _write() as conn:
        _mark_sent(conn, mail)
        conn.execute(  # counted even if the request was removed meanwhile: the mail went out
            "INSERT INTO audit_log (action, created_at) VALUES (?,?)",
            (NOTIFY_ACTION, _audit_time(clock.now())),
        )


def _to_operators(subject: str, body: str) -> int:
    """How many of the operator's addresses the mail server refused (it accepted the others)."""
    to = operators()
    refused = mailer.send(to, subject, body, fallback_from=to[0]) or 0
    if refused:
        logger.warning("%d of %d ADMIN_NOTIFY_EMAIL addresses refused", refused, len(to))
    return refused


def _send_invite(mail: Mail) -> None:
    if mailer.missing():
        raise mailer.MailError("mail is off", "setting")
    code, expires = store.new_invite_code()
    when = datetime.fromtimestamp(expires, UTC)
    day = f"{when:%B} {when.day}, {when.year}"
    body = INVITE_BODY.format(code=code, expires=day, signup_url=mail.signup_url)
    mailer.send(mail.email, INVITE_SUBJECT, body)
    with _write() as conn:
        if _mark_sent(conn, mail):  # not for a request removed, or taken over, meanwhile
            store.save_invite(conn, code, expires, mail.created_by)
            conn.execute(
                "UPDATE invite_request SET invited_at=? WHERE request_id=?",
                (clock.now(), mail.request_id),
            )


def _mark_sent(conn: sqlite3.Connection, mail: Mail) -> bool:
    return (
        conn.execute(
            "UPDATE invite_mail SET state='sent', claim=NULL, problem=NULL "
            "WHERE request_id=? AND kind=? AND claim=?",
            (mail.request_id, mail.kind, mail.claim),
        ).rowcount
        == 1
    )


def _failed(mail: Mail, problem: str) -> None:
    """Try again later, or give up: after the last try, or at once when a setting is missing
    (settings are read at start-up, so waiting can't help)."""
    done = problem == "setting" or mail.attempts >= MAX_ATTEMPTS
    wait = 0 if done else RETRY_S[mail.attempts - 1]
    with _write() as conn:
        conn.execute(
            "UPDATE invite_mail SET state=?, claim=NULL, problem=?, next_at=? "
            "WHERE request_id=? AND kind=? AND claim=?",
            (
                "failed" if done else "queued",
                problem,
                clock.now() + wait,
                mail.request_id,
                mail.kind,
                mail.claim,
            ),
        )


def wake() -> None:
    """Something was queued (and committed): send it now, not at the next look."""
    _wake.set()


def start() -> Callable[[], None]:
    """Start the sending thread. Returns the function that stops it."""
    stopping = threading.Event()

    def run() -> None:
        while not stopping.is_set():
            _wake.clear()  # before looking, so a wake during the look is not lost
            try:
                drain(stopping)
            except Exception as exc:  # noqa: BLE001 - a locked database must not end the thread
                logger.warning("invite emails not looked at: %s", type(exc).__name__)
            if not stopping.is_set():
                _wake.wait(POLL_S)

    thread = threading.Thread(target=run, name="invite-mail", daemon=True)
    thread.start()

    def stop() -> None:
        stopping.set()
        _wake.set()
        thread.join(timeout=5)  # lets a send in hand finish

    return stop


# --- a test email --------------------------------------------------------------------------


def claim_test(audit: Callable[[sqlite3.Connection, str], None]) -> bool:
    """Count one test email against its limit; False when the limit is reached."""
    with _write() as conn:
        if _audited(conn, TEST_ACTION, clock.now() - TEST_WINDOW_S) >= TEST_MAX:
            return False
        audit(conn, _audit_time(clock.now()))
    return True


def send_test() -> str | None:
    """Mail the operator now. None when the mail server accepted it for every address, else the
    kind of failure."""
    try:
        return "recipient" if _to_operators(TEST_SUBJECT, TEST_BODY) else None
    except Exception as exc:  # noqa: BLE001 - reported by kind
        logger.warning("test email not sent: %s", type(exc).__name__)
        return getattr(exc, "kind", "other")
