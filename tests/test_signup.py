"""Sign-up mode (invite or open) and invite requests from the landing page (src/auth/signup.py)."""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import admin_api  # noqa: E402
import db_utils  # noqa: E402
import mailer  # noqa: E402
from auth import (  # noqa: E402
    clock,
    invite_mail,
    lockout,
    passwords,
    registration,
    service,
    signup,
    store,
)
from main import app  # noqa: E402
from migrations import apply_migrations  # noqa: E402

PW = "correct horse battery"
EMAIL = "ana@example.com"
WHY = "We want more time together, and our son learns best at his own pace."
INVITE_RE = re.compile(r"\b([ABCDEFGHJKMNPQRSTVWXYZ23456789]{10})\b")
SIGNIN_RE = re.compile(r"\b(\d{6})\b")


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture(autouse=True)
def now(tmp_path, monkeypatch):
    db = tmp_path / "signup.db"
    monkeypatch.setenv("CURRICULUM_DB_PATH", str(db))
    monkeypatch.setattr(db_utils, "DB_FILE", str(db))
    monkeypatch.setenv("AUTH_REQUIRED", "1")
    monkeypatch.setenv("MAILER_OUTBOX", str(tmp_path / "outbox.jsonl"))
    for k in (
        "SMTP_HOST",
        "AUTH_BACKOFF_SCALE",
        "AUTH_ALLOWED_HOSTS",
        "SIGNUP_MODE",
        "ADMIN_NOTIFY_EMAIL",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(passwords, "CURRENT", passwords.ScryptParams(n=2**10, r=8, p=1))
    passwords._dummy.clear()
    monkeypatch.setattr(lockout, "_last_prune", float("-inf"))
    monkeypatch.setattr(service, "_slots", None)
    fake = Clock()
    clock.set_source(fake)
    send_later = registration.send_later
    monkeypatch.setattr(registration, "send_later", lambda *a: send_later(*a).join())
    monkeypatch.setattr(invite_mail, "wake", invite_mail.drain)  # no sending thread here: inline
    apply_migrations(db)
    yield fake
    clock.set_source(None)


@pytest.fixture
def client():
    return TestClient(app)


def rows(sql, *args):
    conn = store.connect()
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def outbox():
    path = Path(mailer.os.environ["MAILER_OUTBOX"])
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def ask(c, email=EMAIL, **extra):
    return c.post("/auth/request-invite", json={"email": email, "reason": WHY, **extra})


def admin_client():
    conn = store.connect()
    try:
        store.create_user(conn, "boss", PW)
        store.grant(conn, "boss", "admin")
    finally:
        conn.close()
    c = TestClient(app)
    assert c.post("/auth/login", json={"username": "boss", "password": PW}).status_code == 200
    return c


# --- the mode ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, mode",
    [(None, "invite"), ("", "invite"), ("open", "open"), (" OPEN ", "open"), ("yes", "invite")],
)
def test_the_mode_is_invite_unless_set_to_open(monkeypatch, value, mode):
    if value is None:
        monkeypatch.delenv("SIGNUP_MODE", raising=False)
    else:
        monkeypatch.setenv("SIGNUP_MODE", value)
    assert signup.signup_mode() == mode


def register(c, email=EMAIL, code=""):
    return c.post(
        "/auth/register",
        json={"email": email, "password": PW, "family_name": "The Anas", "invite_code": code},
    )


def test_invite_mode_still_needs_a_code(client):
    r = client.post(
        "/auth/register", json={"email": EMAIL, "password": PW, "family_name": "The Anas"}
    )
    assert r.status_code == 400 and r.json() == {"detail": "invalid_invite"}
    assert rows("SELECT COUNT(*) FROM app_user") == [(0,)]


def test_open_mode_registers_without_a_code_and_mails_a_sign_in_code(client, monkeypatch):
    monkeypatch.setenv("SIGNUP_MODE", "open")
    r = register(client)
    assert r.status_code == 202 and r.json() == {"status": "check_email"}
    [msg] = outbox()
    code = SIGNIN_RE.search(msg["body"]).group(1)
    r = client.post("/auth/verify", json={"email": EMAIL, "code": code, "password": PW})
    assert r.status_code == 200
    assert rows("SELECT COUNT(*) FROM invite") == [(0,)]


def test_open_mode_ignores_a_code_and_spends_nothing(client, monkeypatch):
    conn = store.connect()
    try:
        code = store.create_invite(conn, None)[0]
    finally:
        conn.close()
    monkeypatch.setenv("SIGNUP_MODE", "open")
    assert register(client, code=code).status_code == 202
    assert rows("SELECT used_at FROM invite") == [(None,)]


def test_open_mode_limits_registrations_from_one_address(client, monkeypatch):
    monkeypatch.setenv("SIGNUP_MODE", "open")
    answers = [register(client, email=f"p{i}@example.com").status_code for i in range(25)]
    assert answers[:10] == [202] * 10 and answers[-1] == 429
    assert rows("SELECT COUNT(*) FROM app_user")[0][0] <= lockout.IP_CEILING


def test_a_verified_email_in_open_mode_looks_the_same_and_mails_nothing(client, monkeypatch):
    conn = store.connect()
    try:
        store.create_user(conn, EMAIL, PW)
    finally:
        conn.close()
    monkeypatch.setenv("SIGNUP_MODE", "open")
    assert register(client).json() == {"status": "check_email"}
    assert outbox() == []


# --- asking for an invite ------------------------------------------------------------------


def test_a_request_keeps_the_email_grades_and_reason_only(client, now):
    r = ask(client, email="  Ana@Example.COM ", grades=["2", "k", "1"])
    assert r.status_code == 202 and r.json() == {"status": "received"}
    assert rows("SELECT email, grades, reason, times_asked, invited_at FROM invite_request") == [
        (EMAIL, "K,1,2", WHY, 1, None)
    ]
    assert outbox() == []  # nothing is mailed until an admin sends the invite


def test_the_reason_is_trimmed_and_kept_on_one_line(client, now):
    ask(client, reason="  More time\r\n\n together,\tat home.\x00 ")
    assert rows("SELECT reason FROM invite_request") == [("More time together, at home.",)]


@pytest.mark.parametrize("reason", [None, "", "   \n\t "])
def test_a_request_without_a_reason_is_refused_plainly(client, reason):
    body = {"email": EMAIL} if reason is None else {"email": EMAIL, "reason": reason}
    r = client.post("/auth/request-invite", json=body)
    assert r.status_code == 400
    assert r.json() == {
        "detail": "Tell me a little about why you\u2019d like to try homeschooling."
    }
    assert rows("SELECT COUNT(*) FROM invite_request") == [(0,)]


def test_a_reason_up_to_the_limit_is_kept_and_a_longer_one_refused(client, now):
    assert ask(client, reason="a" * signup.REASON_MAX).status_code == 202
    assert rows("SELECT LENGTH(reason) FROM invite_request") == [(signup.REASON_MAX,)]
    r = ask(client, email="bo@example.com", reason="a" * (signup.REASON_MAX + 1))
    assert r.status_code == 400
    assert r.json() == {"detail": f"Keep it to {signup.REASON_MAX} characters, please."}
    assert rows("SELECT COUNT(*) FROM invite_request") == [(1,)]


def test_asking_again_later_keeps_the_latest_reason(client, now):
    ask(client, reason="First reason.")
    now.t += 60
    ask(client, reason="Too soon: not kept.")
    assert rows("SELECT reason FROM invite_request") == [("First reason.",)]
    now.t += signup.REASK_QUIET_S
    ask(client, reason="Latest reason.")
    assert rows("SELECT reason, times_asked FROM invite_request") == [("Latest reason.", 2)]


def test_asking_again_answers_the_same_and_keeps_one_row(client, now):
    ask(client, grades=["K"])
    now.t += signup.REASK_QUIET_S
    r = ask(client)
    assert r.status_code == 202 and r.json() == {"status": "received"}
    assert rows("SELECT grades, times_asked FROM invite_request") == [("K", 2)]


def test_asking_again_within_the_quiet_time_changes_nothing(client, now):
    ask(client, grades=["K"])
    for _ in range(5):
        now.t += 60
        r = ask(client, grades=["8"])
        assert r.status_code == 202 and r.json() == {"status": "received"}
    assert rows("SELECT grades, times_asked FROM invite_request") == [("K", 1)]


def test_the_answer_reads_nothing_about_the_email(client, monkeypatch):
    """The answer is sent before the email is read: through the whole route, up to the background
    task that stores the request (stubbed here), only the caller's address is counted."""
    conn = store.connect()
    try:
        store.create_user(conn, EMAIL, PW)
    finally:
        conn.close()
    seen, kept = [], []
    connect = store.connect

    def traced():
        conn = connect()
        conn.set_trace_callback(seen.append)
        return conn

    monkeypatch.setattr(store, "connect", traced)
    monkeypatch.setattr(signup, "keep_request", lambda *a: kept.append(a))
    r = ask(client, grades=["1"])
    assert r.status_code == 202 and kept == [(EMAIL, "1", WHY)]
    assert seen and not [sql for sql in seen if "invite_request" in sql or "app_user" in sql]
    assert not [sql for sql in seen if EMAIL in sql]


def test_known_new_and_repeat_emails_get_identical_answers(client):
    conn = store.connect()
    try:
        store.create_user(conn, "known@example.com", PW)
    finally:
        conn.close()
    ask(client, email="asked@example.com")
    answers = [
        ask(client, email=e) for e in ("known@example.com", "asked@example.com", "new@example.com")
    ]
    assert len({(r.status_code, r.content, r.headers.get("content-length")) for r in answers}) == 1


def test_a_failure_while_storing_is_logged_without_the_email(client, monkeypatch, caplog):
    def broken(*_a):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(signup, "_save_request", broken)
    r = ask(client)
    assert r.status_code == 202 and r.json() == {"status": "received"}
    assert "OperationalError" in caplog.text and EMAIL not in caplog.text


def test_an_email_with_an_account_answers_the_same_and_stores_nothing(client, now):
    conn = store.connect()
    try:
        store.create_user(conn, EMAIL, PW)
    finally:
        conn.close()
    assert ask(client).json() == {"status": "received"}
    assert rows("SELECT COUNT(*) FROM invite_request") == [(0,)]


@pytest.mark.parametrize(
    "body",
    [
        {"email": "not-an-email"},
        {"email": "a@b.c\r\nBcc: x@y.z"},
        {"email": EMAIL, "grades": ["9"]},
        {"email": EMAIL, "grades": ["Sam, age 6"]},
    ],
)
def test_bad_input_gets_a_plain_400_and_stores_nothing(client, body):
    r = client.post("/auth/request-invite", json=body)
    assert r.status_code == 400 and isinstance(r.json()["detail"], str)
    assert rows("SELECT COUNT(*) FROM invite_request") == [(0,)]


def test_too_many_grades_is_refused(client):
    r = ask(client, grades=list(signup.GRADES) + ["K"])
    assert r.status_code == 422


def test_the_hidden_field_drops_the_request_quietly(client, now):
    r = ask(client, website="https://spam.example")
    assert r.status_code == 202 and r.json() == {"status": "received"}
    assert rows("SELECT COUNT(*) FROM invite_request") == [(0,)]


def test_requests_from_one_address_are_held(client):
    answers = [ask(client, email=f"p{i}@example.com").status_code for i in range(25)]
    assert answers[-1] == 429
    assert rows("SELECT COUNT(*) FROM invite_request")[0][0] <= lockout.IP_CEILING


def test_requests_stop_being_stored_past_the_waiting_cap(client, monkeypatch, now):
    monkeypatch.setattr(signup, "MAX_WAITING", 1)
    ask(client, email="one@example.com")
    now.t += 1
    assert ask(client, email="two@example.com").json() == {"status": "received"}
    assert rows("SELECT email FROM invite_request") == [("one@example.com",)]


def test_a_cross_site_request_is_refused(client):
    r = client.post(
        "/auth/request-invite", json={"email": EMAIL}, headers={"origin": "https://evil.example"}
    )
    assert r.status_code == 403
    assert rows("SELECT COUNT(*) FROM invite_request") == [(0,)]


# --- telling the operator --------------------------------------------------------------------


@pytest.fixture
def operator(monkeypatch):
    monkeypatch.setenv("ADMIN_NOTIFY_EMAIL", "ops@example.org")


def test_a_new_request_mails_the_operator_the_grades_only(client, operator, caplog):
    with caplog.at_level("DEBUG"):
        ask(client, grades=["2", "K"])
    (mail,) = outbox()
    assert mail["to"] == ["ops@example.org"]
    assert mail["subject"] == "New OtterOtter invite request"
    assert "Grades: K, 2" in mail["body"]
    assert EMAIL not in json.dumps(mail) and "ana" not in json.dumps(mail).lower()
    assert "own pace" not in json.dumps(mail) and "own pace" not in caplog.text  # nor the reason
    assert EMAIL not in caplog.text
    (row,) = rows("SELECT * FROM audit_log")
    assert EMAIL not in str(row)


def test_no_grades_given_says_so(client, operator):
    ask(client)
    assert "Grades: not given" in outbox()[0]["body"]


def test_several_operator_addresses_get_one_mail(client, monkeypatch):
    monkeypatch.setenv("ADMIN_NOTIFY_EMAIL", "a@example.org, b@example.org")
    ask(client)
    assert [m["to"] for m in outbox()] == [["a@example.org", "b@example.org"]]


def test_a_repeat_mails_the_operator_nothing_more(client, operator, now):
    ask(client)
    ask(client)  # inside the quiet time
    now.t += signup.REASK_QUIET_S
    ask(client)  # counted again, still not new
    assert rows("SELECT times_asked FROM invite_request") == [(2,)]
    assert len(outbox()) == 1


def test_an_email_with_an_account_mails_the_operator_nothing(client, operator):
    conn = store.connect()
    try:
        store.create_user(conn, EMAIL, PW)
    finally:
        conn.close()
    ask(client)
    assert outbox() == []


def test_a_dropped_request_mails_the_operator_nothing(client, operator, monkeypatch):
    monkeypatch.setattr(signup, "MAX_WAITING", 0)
    ask(client)
    assert outbox() == []


@pytest.mark.parametrize("value", [None, "", "  ", " , "])
def test_no_operator_address_means_no_mail(client, monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("ADMIN_NOTIFY_EMAIL", value)
    ask(client)
    assert rows("SELECT email FROM invite_request") == [(EMAIL,)]
    assert outbox() == [] and rows("SELECT * FROM audit_log") == []


def test_a_failed_operator_mail_keeps_the_request_and_the_answer(
    client, operator, monkeypatch, caplog
):
    def broken(*_a, **_k):
        raise mailer.MailError(f"refused {EMAIL}")

    monkeypatch.setattr(mailer, "send", broken)
    r = ask(client)
    assert r.status_code == 202 and r.json() == {"status": "received"}
    assert rows("SELECT email FROM invite_request") == [(EMAIL,)]
    assert "MailError" in caplog.text and EMAIL not in caplog.text


def test_the_operator_mail_goes_out_after_the_request_is_committed(client, operator, monkeypatch):
    seen = []

    def send(*_a, **_k):  # another connection sees the row and can write: no transaction is open
        conn = store.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            seen.extend(conn.execute("SELECT email FROM invite_request").fetchall())
            conn.execute("ROLLBACK")
        finally:
            conn.close()

    monkeypatch.setattr(mailer, "send", send)
    ask(client)
    assert seen == [(EMAIL,)]


def test_a_flood_of_requests_sends_the_operator_a_few_mails_a_day(operator, now):
    """The count is in the database, so it holds across processes and restarts, and removing the
    requests does not reset it."""
    for i in range(invite_mail.NOTIFY_MAX + 5):
        signup.keep_request(f"p{i}@example.com", "K", WHY)
        now.t += 1
    mails = outbox()
    assert len(mails) == invite_mail.NOTIFY_MAX
    assert ["last of these" in m["body"] for m in mails] == [False] * (
        invite_mail.NOTIFY_MAX - 1
    ) + [True]
    assert rows("SELECT COUNT(*) FROM invite_request") == [(invite_mail.NOTIFY_MAX + 5,)]
    conn = store.connect()
    try:
        conn.execute("DELETE FROM invite_request")
    finally:
        conn.close()
    signup.keep_request("later@example.com", "", WHY)
    assert len(outbox()) == invite_mail.NOTIFY_MAX
    now.t += invite_mail.NOTIFY_WINDOW_S
    signup.keep_request("tomorrow@example.com", "", WHY)
    assert len(outbox()) == invite_mail.NOTIFY_MAX + 1


# --- the admin side ------------------------------------------------------------------------


def test_only_admins_see_or_act_on_requests(client):
    ask(client)
    [(request_id,)] = rows("SELECT request_id FROM invite_request")
    conn = store.connect()
    try:
        store.create_user(conn, "parent", PW)
    finally:
        conn.close()
    parent = TestClient(app)
    parent.post("/auth/login", json={"username": "parent", "password": PW})
    assert parent.get("/admin-api/invite-requests").status_code == 404
    assert parent.post(f"/admin-api/invite-requests/{request_id}/invite").status_code == 404
    assert parent.delete(f"/admin-api/invite-requests/{request_id}").status_code == 404
    assert rows("SELECT COUNT(*) FROM invite_request") == [(1,)]


def test_an_admin_sends_an_invite_that_signs_the_family_up(client, now):
    ask(client, grades=["1"])
    boss = admin_client()
    listed = boss.get("/admin-api/invite-requests").json()
    assert listed["mode"] == "invite"
    [req] = listed["requests"]
    assert (req["email"], req["grades"], req["reason"], req["invited_at"]) == (
        EMAIL,
        ["1"],
        WHY,
        None,
    )

    r = boss.post(
        f"/admin-api/invite-requests/{req['id']}/invite", headers={"host": "homeschool.test"}
    )
    assert r.status_code == 200 and r.json()["email"] == EMAIL and "code" not in r.json()
    [msg] = outbox()
    assert msg["to"] == [EMAIL] and msg["subject"] == "Your OtterOtter invite"
    assert "http://homeschool.test/signup" in msg["body"]
    code = INVITE_RE.search(msg["body"]).group(1)
    assert rows("SELECT invited_at IS NOT NULL FROM invite_request") == [(1,)]

    assert register(client, code=code).status_code == 202
    sign_in = SIGNIN_RE.search(outbox()[-1]["body"]).group(1)
    r = client.post("/auth/verify", json={"email": EMAIL, "code": sign_in, "password": PW})
    assert r.status_code == 200
    assert rows("SELECT COUNT(*) FROM invite_request") == [(0,)]  # gone once the family is in


def test_the_mail_link_uses_the_allowed_host(client, monkeypatch):
    monkeypatch.setenv("AUTH_ALLOWED_HOSTS", "homeschool.example,other.example")
    ask(client)
    boss = admin_client()
    [req] = boss.get("/admin-api/invite-requests").json()["requests"]
    boss.post(f"/admin-api/invite-requests/{req['id']}/invite", headers={"host": "evil.example"})
    [msg] = outbox()
    assert "http://homeschool.example/signup" in msg["body"] and "evil" not in msg["body"]


def test_an_admin_removes_a_request(client):
    ask(client)
    boss = admin_client()
    [req] = boss.get("/admin-api/invite-requests").json()["requests"]
    assert boss.delete(f"/admin-api/invite-requests/{req['id']}").status_code == 200
    assert rows("SELECT COUNT(*) FROM invite_request") == [(0,)]
    assert boss.delete(f"/admin-api/invite-requests/{req['id']}").status_code == 404
    assert boss.post(f"/admin-api/invite-requests/{req['id']}/invite").status_code == 404


def test_admin_actions_on_requests_are_audited_without_the_email(client):
    ask(client)
    boss = admin_client()
    [req] = boss.get("/admin-api/invite-requests").json()["requests"]
    boss.get("/admin-api/invite-requests")  # a refetch within ten minutes adds no row
    boss.post(f"/admin-api/invite-requests/{req['id']}/invite")
    boss.delete(f"/admin-api/invite-requests/{req['id']}")
    boss.delete(f"/admin-api/invite-requests/{req['id']}")  # 404: nothing done, nothing logged
    [(boss_id,)] = rows("SELECT id FROM app_user WHERE username='boss'")
    logged = rows("SELECT family_id, user_id, action, target, detail_json FROM audit_log")
    assert logged == [
        (None, boss_id, "invite_requests.list", None, '{"requests": 1}'),
        (None, boss_id, "invite_requests.invite", req["id"], None),
        (None, boss_id, "invite_requests.remove", req["id"], None),
    ]
    assert EMAIL not in repr(rows("SELECT * FROM audit_log"))


def test_an_empty_list_is_not_audited(client):
    boss = admin_client()
    assert boss.get("/admin-api/invite-requests").json()["requests"] == []
    assert rows("SELECT COUNT(*) FROM audit_log") == [(0,)]


def test_an_invite_is_not_sent_to_an_email_with_an_account(client, now):
    ask(client)
    conn = store.connect()
    try:
        store.create_user(conn, EMAIL, PW)
    finally:
        conn.close()
    boss = admin_client()
    [req] = boss.get("/admin-api/invite-requests").json()["requests"]
    r = boss.post(f"/admin-api/invite-requests/{req['id']}/invite")
    assert r.status_code == 409 and r.json() == {"detail": "has_account"}
    assert outbox() == [] and rows("SELECT COUNT(*) FROM invite") == [(0,)]
    assert rows("SELECT invited_at FROM invite_request") == [(None,)]
    assert rows("SELECT action FROM audit_log") == [("invite_requests.list",)]


def test_a_failed_audit_row_undoes_the_invite(client, monkeypatch):
    ask(client)
    boss = admin_client()
    [req] = boss.get("/admin-api/invite-requests").json()["requests"]

    def broken(conn, *_a):
        conn.execute("INSERT INTO no_such_table VALUES (1)")

    monkeypatch.setattr(admin_api, "_audit", broken)
    with pytest.raises(sqlite3.OperationalError):
        boss.post(f"/admin-api/invite-requests/{req['id']}/invite")
    assert rows("SELECT COUNT(*) FROM invite") == [(0,)] and outbox() == []
    assert rows("SELECT invited_at FROM invite_request") == [(None,)]
