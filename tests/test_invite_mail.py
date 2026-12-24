"""The invite emails (src/auth/invite_mail.py): queued in the database, sent and retried by a thread
in the app, and shown truthfully in the admin panel."""

from __future__ import annotations

import json
import re
import smtplib
import sqlite3
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import db_utils  # noqa: E402
import mailer  # noqa: E402
from auth import clock, invite_mail, lockout, passwords, service, signup, store  # noqa: E402
from main import app  # noqa: E402
from migrations import MIGRATIONS_DIR, apply_migrations  # noqa: E402

PW = "correct horse battery"
EMAIL = "ana@example.com"
OPS = "ops@example.org"
WHY = "Our son learns best at his own pace."
CODE_RE = re.compile(r"\b([ABCDEFGHJKMNPQRSTVWXYZ23456789]{10})\b")


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


class Mail:
    """Stands in for the mail server: refuses while ``down``, keeps what it accepted."""

    def __init__(self):
        self.down: Exception | None = None
        self.tried: list[dict] = []
        self.accepted: list[dict] = []
        self.refused = 0

    def send(self, to, subject, body, fallback_from=None):
        mail = {"to": [to] if isinstance(to, str) else to, "subject": subject, "body": body}
        self.tried.append(mail)
        if self.down:
            raise self.down
        self.accepted.append(mail)
        return self.refused

    def to(self, address):
        return [m for m in self.accepted if address in m["to"]]


@pytest.fixture(autouse=True)
def now(tmp_path, monkeypatch):
    db = tmp_path / "invites.db"
    monkeypatch.setenv("CURRICULUM_DB_PATH", str(db))
    monkeypatch.setattr(db_utils, "DB_FILE", str(db))
    monkeypatch.setenv("AUTH_REQUIRED", "1")
    monkeypatch.setenv("SMTP_HOST", "smtp.invalid")
    monkeypatch.setenv("SMTP_FROM", "app@example.org")
    monkeypatch.setenv("ADMIN_NOTIFY_EMAIL", OPS)
    for k in ("MAILER_OUTBOX", "SMTP_USER", "SMTP_PORT", "AUTH_ALLOWED_HOSTS", "SIGNUP_MODE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(passwords, "CURRENT", passwords.ScryptParams(n=2**10, r=8, p=1))
    passwords._dummy.clear()
    monkeypatch.setattr(lockout, "_last_prune", float("-inf"))
    monkeypatch.setattr(service, "_slots", None)
    fake = Clock()
    clock.set_source(fake)
    apply_migrations(db)
    yield fake
    clock.set_source(None)


@pytest.fixture
def mail(monkeypatch):
    server = Mail()
    monkeypatch.setattr(mailer, "send", server.send)
    return server


def rows(sql, *args):
    conn = store.connect()
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def ask(email=EMAIL, **extra):
    r = TestClient(app).post("/auth/request-invite", json={"email": email, "reason": WHY, **extra})
    assert r.status_code == 202 and r.json() == {"status": "received"}


@pytest.fixture
def boss():
    return signed_in("boss", admin=True)


def signed_in(name, admin=False):
    conn = store.connect()
    try:
        store.create_user(conn, name, PW)
        if admin:
            store.grant(conn, name, "admin")
    finally:
        conn.close()
    c = TestClient(app)
    assert c.post("/auth/login", json={"username": name, "password": PW}).status_code == 200
    return c


def listed(boss):
    return boss.get("/admin-api/invite-requests").json()


def card(boss):
    [request] = listed(boss)["requests"]
    return request


def invite(boss):
    r = boss.post(f"/admin-api/invite-requests/{card(boss)['id']}/invite")
    assert r.status_code == 200, r.text
    return r.json()


def run_out(now):
    """Every attempt, with its wait."""
    for _ in range(invite_mail.MAX_ATTEMPTS + 2):
        invite_mail.drain()
        now.t += max(invite_mail.RETRY_S) + 1


def codes(mails):
    return [CODE_RE.search(m["body"]).group(1) for m in mails]


def usable(code):
    """Whether signing up with the code would work (rolled back, so asking doesn't spend it)."""
    conn = store.connect()
    try:
        conn.execute("BEGIN")
        ok = store.consume_invite(conn, code, None)
        conn.execute("ROLLBACK")
        return ok
    finally:
        conn.close()


# --- an invite to a family -------------------------------------------------------------------


def test_sent_is_shown_only_once_the_mail_server_accepted_it(boss, mail, now):
    ask()
    assert card(boss)["mail"] == "none"
    assert invite(boss) == {"email": EMAIL}
    assert (card(boss)["mail"], card(boss)["invited_at"]) == ("sending", None)
    assert mail.tried == [] and rows("SELECT * FROM invite") == []  # no code exists yet
    invite_mail.drain()
    assert card(boss)["mail"] == "sent" and card(boss)["invited_at"]
    [code] = codes(mail.to(EMAIL))
    assert usable(code)
    [(created_by, expires)] = rows("SELECT created_by, expires_at FROM invite")
    assert created_by.startswith("usr_") and expires == now.t + store.INVITE_DAYS * 86400


def test_a_restart_between_the_press_and_the_send_loses_nothing(boss, mail):
    ask()
    invite(boss)  # and the app stops here, before any thread has looked
    with TestClient(app):  # a new app: its start-up starts the sender
        for _ in range(200):
            if card(boss)["mail"] == "sent":
                break
            threading.Event().wait(0.02)
    assert card(boss)["mail"] == "sent"
    assert len(mail.to(EMAIL)) == 1 and len(mail.to(OPS)) == 1


def test_a_crash_in_the_middle_of_a_send_is_picked_up_with_a_fresh_code(boss, mail, now):
    ask()
    invite(boss)

    class Killed(BaseException):
        pass

    mail.down = Killed()
    with pytest.raises(Killed):
        invite_mail.drain()
    lost = codes(m for m in mail.tried if EMAIL in m["to"])
    mail.down = None
    invite_mail.drain()
    assert mail.to(EMAIL) == []  # it may still be going: nobody else takes it yet
    now.t += invite_mail.CLAIM_S + 1
    invite_mail.drain()
    [code] = codes(mail.to(EMAIL))
    assert usable(code) and [usable(c) for c in lost] == [False] and code not in lost


def test_one_failure_then_success(boss, mail, now, caplog):
    ask()
    invite(boss)
    mail.down = mailer.MailError("mail transport failed: SMTPServerDisconnected", "connect")
    invite_mail.drain()
    assert (card(boss)["mail"], card(boss)["problem"]) == ("retrying", "connect")
    assert rows("SELECT * FROM invite") == []
    mail.down = None
    invite_mail.drain()
    assert mail.accepted == []  # not before its wait is over
    now.t += invite_mail.RETRY_S[0]
    invite_mail.drain()
    assert (card(boss)["mail"], card(boss)["problem"]) == ("sent", None)
    first, second = codes(m for m in mail.tried if EMAIL in m["to"])
    assert first != second and not usable(first) and usable(second)
    assert EMAIL not in caplog.text


def test_failing_for_good_says_so_and_can_be_sent_again(boss, mail, now):
    ask()
    invite(boss)
    mail.down = mailer.MailError("no", "recipient")
    run_out(now)
    tries = [m for m in mail.tried if EMAIL in m["to"]]
    assert len(tries) == invite_mail.MAX_ATTEMPTS
    assert (card(boss)["mail"], card(boss)["problem"]) == ("failed", "recipient")
    assert card(boss)["invited_at"] is None and rows("SELECT * FROM invite") == []
    mail.down = None
    invite(boss)
    assert (card(boss)["mail"], card(boss)["problem"]) == ("sending", None)
    invite_mail.drain()
    assert card(boss)["mail"] == "sent" and usable(codes(mail.to(EMAIL))[0])


def test_a_crash_on_every_attempt_ends_as_not_sent(boss, mail, now):
    ask()
    invite(boss)
    for _ in range(invite_mail.MAX_ATTEMPTS):
        assert invite_mail._claim() is not None
        now.t += invite_mail.CLAIM_S + 1
        rows("DELETE FROM invite_mail WHERE kind='notice'")
    invite_mail.drain()
    assert card(boss)["mail"] == "failed" and mail.tried == []


def test_pressing_twice_sends_one_and_a_new_invite_keeps_the_first_code(boss, mail):
    ask()
    invite(boss)
    invite(boss)
    invite_mail.drain()
    assert len(mail.to(EMAIL)) == 1
    invite(boss)
    invite_mail.drain()
    first, second = codes(mail.to(EMAIL))
    assert usable(first) and usable(second)


def test_a_press_during_a_send_does_not_start_a_second_one(boss, mail):
    ask()
    invite(boss)
    accept = mail.send

    def send(to, *a, **k):
        if to == EMAIL:
            invite(boss)
        return accept(to, *a, **k)

    mailer.send = send  # undone by the mail fixture's monkeypatch
    invite_mail.drain()
    assert len(mail.to(EMAIL)) == 1 and card(boss)["mail"] == "sent"


def test_removing_a_request_stops_its_mail_and_its_code(boss, mail):
    ask()
    invite(boss)
    request_id = card(boss)["id"]
    accept = mail.send

    def send(to, *a, **k):
        if to == EMAIL:
            assert boss.delete(f"/admin-api/invite-requests/{request_id}").status_code == 200
        return accept(to, *a, **k)

    mailer.send = send
    invite_mail.drain()
    assert rows("SELECT * FROM invite_mail") == [] and rows("SELECT * FROM invite") == []
    invite_mail.drain()
    assert len(mail.to(EMAIL)) == 1


def test_an_invite_without_mail_settings_is_not_sent_and_names_the_setting(boss, mail, monkeypatch):
    monkeypatch.delenv("SMTP_HOST")
    ask()
    invite(boss)
    invite_mail.drain()
    assert (card(boss)["mail"], card(boss)["problem"]) == ("failed", "setting")
    assert listed(boss)["mail_missing"] == ["SMTP_HOST"]
    assert mail.tried == [] and rows("SELECT * FROM invite") == []


def test_an_invite_from_before_this_table_is_not_called_sent(boss):
    ask()
    rows("UPDATE invite_request SET invited_at=?", clock.now())
    assert card(boss)["mail"] == "unknown"


def test_the_waiting_and_unsent_ones_come_first(boss, mail, now):
    for name in ("sent", "failed", "new"):
        ask(f"{name}@example.com")
        now.t += 1
    ids = {r["email"]: r["id"] for r in listed(boss)["requests"]}
    boss.post(f"/admin-api/invite-requests/{ids['sent@example.com']}/invite")
    boss.post(f"/admin-api/invite-requests/{ids['failed@example.com']}/invite")
    accept = mail.send

    def send(to, *a, **k):
        if to == "failed@example.com":
            raise mailer.MailError("no")
        return accept(to, *a, **k)

    mailer.send = send
    invite_mail.drain()
    assert [(r["email"], r["mail"]) for r in listed(boss)["requests"]] == [
        ("failed@example.com", "retrying"),
        ("new@example.com", "none"),
        ("sent@example.com", "sent"),
    ]


# --- the notices to the operator -------------------------------------------------------------


def test_a_notice_survives_a_failure_and_goes_out_later(boss, mail, now, caplog):
    mail.down = mailer.MailError("no", "login")
    ask(grades=["2"])
    invite_mail.drain()
    assert listed(boss)["notices"] == {"missing": [], "unsent": 1}
    mail.down = None
    now.t += invite_mail.RETRY_S[0]
    invite_mail.drain()
    [notice] = mail.to(OPS)
    assert "Grades: 2" in notice["body"]
    assert EMAIL not in json.dumps(notice) and "own pace" not in json.dumps(notice)
    assert listed(boss)["notices"] == {"missing": [], "unsent": 0}
    assert EMAIL not in caplog.text and OPS not in caplog.text


def test_a_notice_that_never_went_out_is_shown_until_its_family_is_answered(boss, mail, now):
    mail.down = mailer.MailError("no")
    ask()
    run_out(now)
    assert len(mail.tried) == invite_mail.MAX_ATTEMPTS
    assert listed(boss)["notices"]["unsent"] == 1
    mail.down = None
    invite(boss)
    invite_mail.drain()
    assert listed(boss)["notices"]["unsent"] == 0


def test_unsent_notices_use_none_of_the_daily_limit(mail, now):
    mail.down = mailer.MailError("no")
    for i in range(invite_mail.NOTIFY_MAX + 3):
        signup.keep_request(f"down{i}@example.com", "K", WHY)
    run_out(now)
    assert rows("SELECT COUNT(*) FROM audit_log") == [(0,)]
    mail.down = None
    for i in range(invite_mail.NOTIFY_MAX + 3):
        signup.keep_request(f"up{i}@example.com", "K", WHY)
    invite_mail.drain()
    assert len(mail.to(OPS)) == invite_mail.NOTIFY_MAX
    assert ["last of these" in m["body"] for m in mail.to(OPS)].count(True) == 1
    assert "last of these" in mail.to(OPS)[-1]["body"]
    now.t += invite_mail.NOTIFY_WINDOW_S + 1
    invite_mail.drain()
    assert len(mail.to(OPS)) == invite_mail.NOTIFY_MAX  # past the limit is dropped, not saved up


def test_a_notice_being_sent_holds_its_place_in_the_limit(mail, monkeypatch):
    monkeypatch.setattr(invite_mail, "NOTIFY_MAX", 1)
    for name in ("one", "two"):
        signup.keep_request(f"{name}@example.com", "K", WHY)
    assert invite_mail._claim() is not None
    assert invite_mail._claim() is None  # another process: the only place is taken for now
    assert rows("SELECT COUNT(*) FROM invite_mail") == [(2,)]


@pytest.mark.parametrize(
    "unset, missing",
    [
        (["ADMIN_NOTIFY_EMAIL"], ["ADMIN_NOTIFY_EMAIL"]),
        (["SMTP_HOST"], ["SMTP_HOST"]),
        (["ADMIN_NOTIFY_EMAIL", "SMTP_HOST"], ["ADMIN_NOTIFY_EMAIL", "SMTP_HOST"]),
        ([], []),
        (["SMTP_FROM"], []),  # the operator's own address is the sender then
    ],
)
def test_missing_settings_are_named_in_the_panel_and_at_start_up(
    boss, mail, monkeypatch, caplog, unset, missing
):
    for name in unset:
        monkeypatch.delenv(name)
    assert listed(boss)["notices"]["missing"] == missing
    ask()
    invite_mail.drain()
    assert len(mail.tried) == (0 if missing else 1)
    caplog.clear()
    with TestClient(app):
        pass
    warned = [r.getMessage() for r in caplog.records if "invite request" in r.getMessage()]
    assert len(warned) == (1 if missing else 0)
    assert all(name in warned[0] for name in missing)
    assert OPS not in caplog.text


def test_no_sender_address_stops_invites_and_is_named(boss, monkeypatch):
    monkeypatch.delenv("SMTP_FROM")
    assert listed(boss)["mail_missing"] == ["SMTP_FROM"]


# --- a test email ----------------------------------------------------------------------------


def test_a_test_email_goes_to_the_operator_and_reports_the_answer(boss, mail, caplog):
    r = boss.post("/admin-api/test-email")
    assert r.status_code == 200 and r.json() == {"accepted": True, "problem": None, "to": [OPS]}
    assert [m["to"] for m in mail.accepted] == [[OPS]]
    mail.down = mailer.MailError(f"refused {OPS}", "login")
    r = boss.post("/admin-api/test-email")
    assert r.json() == {"accepted": False, "problem": "login", "to": [OPS]}
    mail.down = ValueError("bad port")
    assert boss.post("/admin-api/test-email").json()["problem"] == "other"
    mail.down, mail.refused = None, 1  # one of several addresses was refused
    assert boss.post("/admin-api/test-email").json()["problem"] == "recipient"
    assert OPS not in caplog.text and OPS not in repr(rows("SELECT * FROM audit_log"))


def test_test_emails_are_limited_and_leave_the_notices_alone(boss, mail, now):
    for _ in range(invite_mail.TEST_MAX):
        assert boss.post("/admin-api/test-email").status_code == 200
    r = boss.post("/admin-api/test-email")
    assert r.status_code == 429 and r.json() == {"detail": "too_many"}
    assert len(mail.accepted) == invite_mail.TEST_MAX
    ask()
    invite_mail.drain()
    assert len(mail.accepted) == invite_mail.TEST_MAX + 1
    now.t += invite_mail.TEST_WINDOW_S + 1
    assert boss.post("/admin-api/test-email").status_code == 200


def test_a_test_email_with_notices_off_sends_nothing(boss, mail, monkeypatch):
    monkeypatch.delenv("ADMIN_NOTIFY_EMAIL")
    r = boss.post("/admin-api/test-email")
    assert r.status_code == 409 and r.json() == {"detail": "notices_off"}
    assert mail.tried == [] and rows("SELECT * FROM audit_log") == []


def test_only_an_admin_can_send_a_test_email(mail):
    assert TestClient(app).post("/admin-api/test-email").status_code == 401
    assert signed_in("parent").post("/admin-api/test-email").status_code == 404
    evil = signed_in("boss2", admin=True).post(
        "/admin-api/test-email", headers={"origin": "https://evil.example"}
    )
    assert evil.status_code == 403
    assert mail.tried == []


# --- what is kept, and the public form -------------------------------------------------------


def test_no_code_or_private_text_is_kept_or_logged(boss, mail, now, caplog):
    caplog.set_level("DEBUG")
    ask()
    invite(boss)
    mail.down = mailer.MailError(f"refused {EMAIL}")
    dumps = [dump()]
    invite_mail.drain()
    dumps.append(dump())
    mail.down = None
    now.t += invite_mail.RETRY_S[0]
    invite_mail.drain()
    dumps.append(dump())
    made = codes(m for m in mail.tried if EMAIL in m["to"])
    assert len(made) == 2
    for code in made:
        assert not [d for d in dumps if code in d] and code not in caplog.text
    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("auth"))
    assert "invite email not sent" in ours
    assert EMAIL not in caplog.text and WHY not in caplog.text
    kept = repr(rows("SELECT * FROM invite_mail"))
    assert EMAIL not in kept and WHY not in kept and OPS not in kept


def dump():
    conn = store.connect()
    try:
        return "\n".join(conn.iterdump())
    finally:
        conn.close()


def test_the_public_answer_never_waits_for_mail(mail):
    ask()
    assert mail.tried == []  # stored and queued only: the sender's own thread does the rest
    assert rows("SELECT kind, state FROM invite_mail") == [("notice", "queued")]


def test_the_sender_outlives_a_broken_database(monkeypatch, caplog):
    calls = threading.Semaphore(0)

    def broken(_stopping=None):
        calls.release()
        raise sqlite3.OperationalError(f"locked {EMAIL}")

    monkeypatch.setattr(invite_mail, "drain", broken)
    monkeypatch.setattr(invite_mail, "POLL_S", 0.01)
    stop = invite_mail.start()
    assert calls.acquire(timeout=5) and calls.acquire(timeout=5)
    stop()
    assert "OperationalError" in caplog.text and EMAIL not in caplog.text


def test_a_stop_leaves_the_rest_queued_for_the_next_start(mail):
    """A restart sends what is in hand and starts nothing new, so nothing is cut off."""
    for i in range(3):
        ask(f"family{i}@example.com")
    stopping = threading.Event()
    send = mail.send

    def then_stop(*args, **kwargs):
        stopping.set()
        return send(*args, **kwargs)

    mailer.send = then_stop  # the `mail` fixture puts the real one back
    invite_mail.drain(stopping)
    assert len(mail.accepted) == 1
    invite_mail.drain()
    assert len(mail.accepted) == 3


# --- the migration ---------------------------------------------------------------------------


def test_migration_0016_keeps_the_data_and_the_old_code_can_still_run(tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    for path in MIGRATIONS_DIR.glob("*.sql"):
        if path.name < "0016":
            (old / path.name).write_text(path.read_text())
    db = tmp_path / "live.db"
    apply_migrations(db, old)
    conn = sqlite3.connect(db, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    insert = (
        "INSERT INTO invite_request (request_id, email, grades, reason, requested_at, "
        "last_requested_at) VALUES (?,?,'K','why',1,1)"
    )
    conn.execute(insert, ("r1", "a@example.com"))
    before = conn.execute("SELECT * FROM invite_request").fetchall()
    assert apply_migrations(db) == [16]
    assert conn.execute("SELECT * FROM invite_request").fetchall() == before
    # The statements the version before this one runs.
    conn.execute(insert, ("r2", "b@example.com"))
    conn.execute("UPDATE invite_request SET invited_at=2 WHERE request_id='r1'")
    conn.execute("INSERT INTO invite_mail (request_id, kind, next_at) VALUES ('r1','notice',1)")
    conn.execute("DELETE FROM invite_request WHERE request_id='r1'")
    assert conn.execute("SELECT * FROM invite_mail").fetchall() == []
    conn.close()


# --- the mailer ------------------------------------------------------------------------------


class SMTP:
    error: Exception | None = None
    at = "send"
    refused: dict = {}

    def __init__(self, *_a, **_k):
        if SMTP.at == "connect":
            raise SMTP.error

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        if SMTP.at == "quit":
            raise SMTP.error

    def starttls(self, context=None):
        pass

    def send_message(self, msg, to_addrs=None):
        if SMTP.at == "send" and SMTP.error:
            raise SMTP.error
        return SMTP.refused


@pytest.mark.parametrize(
    "at, error, kind",
    [
        ("connect", ConnectionRefusedError(), "connect"),
        ("send", smtplib.SMTPServerDisconnected("gone"), "connect"),
        ("send", smtplib.SMTPAuthenticationError(535, b"no"), "login"),
        ("send", smtplib.SMTPRecipientsRefused({EMAIL: (550, b"no")}), "recipient"),
        ("send", smtplib.SMTPSenderRefused(550, b"no", "x"), "sender"),
        ("send", smtplib.SMTPDataError(554, b"no"), "other"),
    ],
)
def test_the_mailer_says_what_kind_of_failure_it_was(monkeypatch, at, error, kind):
    monkeypatch.setattr(smtplib, "SMTP", SMTP)
    monkeypatch.setattr(SMTP, "at", at)
    monkeypatch.setattr(SMTP, "error", error)
    with pytest.raises(mailer.MailError) as caught:
        mailer.send(EMAIL, "S", "B")
    assert caught.value.kind == kind and EMAIL not in str(caught.value)


def test_an_accepted_mail_is_sent_even_when_hanging_up_fails(monkeypatch):
    monkeypatch.setattr(smtplib, "SMTP", SMTP)
    monkeypatch.setattr(SMTP, "at", "quit")
    monkeypatch.setattr(SMTP, "error", smtplib.SMTPResponseException(421, b"bye"))
    monkeypatch.setattr(SMTP, "refused", {"b@example.com": (550, b"no")})
    assert mailer.send([EMAIL, "b@example.com"], "S", "B") == 1
