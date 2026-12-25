"""The weekly emails to a parent: who gets one, when it still applies, and what it says."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

import job_registry
import jobs
import loop_state as ls
import mailer
import notice_mail
import scheduler
import week_plan as wp
from migrations import apply_migrations
from outline_models import OutlineSet

FAM = "fam_a"
MONDAY = "2026-01-12"
PARENT = "parent@example.com"
NY = ZoneInfo("America/New_York")


def outlines():
    def o(i, d):
        ids = ["VA.MATH.2.1"]
        return dict(option_id=i, title=i, hook="h", difficulty=d, standard_ids=ids)

    return OutlineSet.model_validate(
        {"options": [o("a", "easier"), o("b", "on_level"), o("c", "stretch")]}
    )


def to_pick(conn, plan):
    ls.advance(conn, plan.family_id, plan.plan_id, ls.Event("feedback_submitted"))
    wp.store_outlines(conn, plan.family_id, plan.plan_id, outlines())
    ls.advance(conn, plan.family_id, plan.plan_id, ls.Event("outlines_ready"))


@pytest.fixture
def conn(tmp_path):
    path = str(tmp_path / "n.db")
    apply_migrations(path)
    c = jobs.connect(path)
    c.execute("INSERT INTO family (family_id, name, created_at) VALUES (?,?,?)", (FAM, "A", "x"))
    c.commit()
    yield c
    c.close()


@pytest.fixture
def outbox(tmp_path, monkeypatch):
    path = tmp_path / "outbox.jsonl"
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setenv("MAILER_OUTBOX", str(path))
    monkeypatch.setenv("PARENT_EMAILS_TO", f"other@example.com, {PARENT.upper()}")
    monkeypatch.setenv("AUTH_ALLOWED_HOSTS", "school.example.com,second.example.com")
    return lambda: [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def add_user(conn, email=PARENT, fam=FAM, verified="1", disabled=0):
    conn.execute(
        "INSERT INTO app_user (id, username, password_hash, family_id, created_at, disabled, "
        "email_verified_at) VALUES (?,?,'h',?,'1',?,?)",
        (f"u_{email}", email, fam, disabled, verified),
    )
    conn.commit()


def add_child(conn, sid, name, fam=FAM, last_week=True):
    conn.execute(
        "INSERT INTO student_profiles (student_id, progress_blob, plan_rules_blob, "
        "metadata_blob, family_id) VALUES (?,'{}','{}',?,?)",
        (sid, json.dumps({"name": name}), fam),
    )
    conn.commit()
    if last_week:  # something to check in on
        conn.execute(
            "INSERT INTO weekly_packets (packet_id, student_id, grade_level, subject, week_of, "
            "status, payload_json, created_at, updated_at, family_id) "
            "VALUES (?,?,1,'Math','2026-01-05','ready','{}','2026-01-02','2026-01-02',?)",
            (f"pk_{sid}", sid, fam),
        )
        conn.commit()
    return wp.create_plan(conn, fam, sid, MONDAY)


def to_ready(conn, plan):
    to_pick(conn, plan)
    ls.advance(
        conn, plan.family_id, plan.plan_id, ls.Event("pick_made", payload={"option_id": "a"})
    )
    ls.advance(
        conn, plan.family_id, plan.plan_id, ls.Event("authoring_done", payload={"packet_id": "p"})
    )


def job(conn, notice, plan_ids=()):
    payload = {"notice": notice, "week_start": MONDAY, "plan_ids": list(plan_ids)}
    if notice == "ready":
        payload["plan_id"] = plan_ids[0]
    return jobs.enqueue(conn, FAM, "send_notice", f"{notice}:k", payload)[0]


def test_a_reminder_names_every_child_still_waiting_and_links_to_the_week(conn, outbox):
    add_user(conn)
    first, second, third = (
        add_child(conn, f"s{i}", n) for i, n in enumerate(["Ann Lee", "Bo", "Cy"])
    )
    to_pick(conn, first)
    to_pick(conn, second)
    # queued when only the first was waiting: the second is included, the third is not
    assert notice_mail.send(conn, job(conn, "nudge", [first.plan_id])) == "sent"
    (mail,) = outbox()
    assert mail["to"] == [PARENT]
    assert "Ann and Bo" in mail["body"] and "Lee" not in mail["body"] and "Cy" not in mail["body"]
    assert "https://school.example.com/week" in mail["body"]
    assert "Ann" not in mail["subject"]


def test_another_familys_children_are_never_named(conn, outbox):
    add_user(conn)
    to_pick(conn, add_child(conn, "s1", "Ann"))
    to_pick(conn, add_child(conn, "s2", "Zed", fam="fam_local"))
    assert notice_mail.send(conn, job(conn, "nudge")) == "sent"
    (mail,) = outbox()
    assert "Ann" in mail["body"] and "Zed" not in mail["body"]


def test_no_check_in_email_for_a_child_with_no_week_to_check_in_on(conn, outbox):
    add_user(conn)
    add_child(conn, "s1", "Ann", last_week=False)
    assert notice_mail.send(conn, job(conn, "checkin")) == "nothing waiting"
    add_child(conn, "s2", "Bo")
    assert notice_mail.send(conn, job(conn, "checkin")) == "sent"
    assert "Ann" not in outbox()[0]["body"]


def test_no_last_call_after_the_pick_deadline(conn, outbox):
    add_user(conn)
    plan = add_child(conn, "s1", "Ann")
    to_pick(conn, plan)
    j = job(conn, "lastcall")
    now = jobs.utcnow()
    conn.execute("UPDATE week_plan SET pick_deadline=?", (jobs.iso(now),))
    assert notice_mail.send(conn, j, now=now) == "nothing waiting"
    assert notice_mail.send(conn, j, now=now - timedelta(minutes=1)) == "sent"


def test_nothing_is_sent_once_the_parent_has_done_it(conn, outbox):
    add_user(conn)
    plan = add_child(conn, "s1", "Ann")
    checkin = job(conn, "checkin", [plan.plan_id])
    to_pick(conn, plan)
    assert notice_mail.send(conn, checkin) == "nothing waiting"
    assert outbox() == []


def test_ready_is_about_one_week_and_stops_once_it_is_printed(conn, outbox):
    add_user(conn)
    ann, bo = add_child(conn, "s1", "Ann"), add_child(conn, "s2", "Bo")
    to_ready(conn, ann)
    to_ready(conn, bo)
    ready = job(conn, "ready", [ann.plan_id])
    assert notice_mail.send(conn, ready) == "sent"
    (mail,) = outbox()
    assert "January 12" in mail["body"] and "Ann" in mail["body"] and "Bo" not in mail["body"]
    ls.advance(conn, FAM, ann.plan_id, ls.Event("marked_printed"))
    assert notice_mail.send(conn, ready) == "nothing waiting"


@pytest.mark.parametrize(
    "user",
    [
        dict(email="stranger@example.com"),  # not on the list
        dict(verified=None),  # address not confirmed
        dict(disabled=1),
        dict(fam="fam_local"),  # on the list, but another family's account
        dict(email="chris"),  # a user name, not an address
    ],
)
def test_only_a_listed_confirmed_address_of_this_family_is_mailed(conn, outbox, user):
    add_user(conn, **user)
    plan = add_child(conn, "s1", "Ann")
    assert notice_mail.send(conn, job(conn, "checkin", [plan.plan_id])) == "no listed address"
    assert outbox() == []


def test_off_when_the_list_is_unset(conn, outbox, monkeypatch):
    monkeypatch.delenv("PARENT_EMAILS_TO")
    add_user(conn)
    plan = add_child(conn, "s1", "Ann")
    assert notice_mail.send(conn, job(conn, "checkin", [plan.plan_id])) == "no listed address"
    assert outbox() == []


def test_a_late_reminder_is_dropped(conn, outbox):
    add_user(conn)
    plan = add_child(conn, "s1", "Ann")
    j = job(conn, "checkin", [plan.plan_id])
    queued = jobs.parse_iso(j.created_at)
    assert notice_mail.send(conn, j, now=queued + timedelta(hours=13)) == "too late"
    assert notice_mail.send(conn, j, now=queued + timedelta(hours=11)) == "sent"


def test_a_failed_send_raises_so_the_job_is_retried(conn, outbox, monkeypatch):
    add_user(conn)
    plan = add_child(conn, "s1", "Ann")
    j = job(conn, "checkin", [plan.plan_id])

    def refuse(*a, **k):
        raise mailer.MailError("down", "connect")

    monkeypatch.setattr(notice_mail.mailer, "send", refuse)
    with pytest.raises(mailer.MailError):
        notice_mail.send(conn, j)
    monkeypatch.undo()
    monkeypatch.setenv("PARENT_EMAILS_TO", PARENT)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("MAILER_OUTBOX", raising=False)
    with pytest.raises(mailer.MailError, match="SMTP_HOST"):  # not silently "sent"
        notice_mail.send(conn, j)


def test_the_worker_sends_a_queued_notice(conn, outbox, tmp_path):
    import importlib
    import sys

    saved = dict(job_registry._HANDLERS)
    sys.modules.pop("job_handlers_real", None)
    try:
        importlib.import_module("job_handlers_real")
        add_user(conn)
        plan = add_child(conn, "s1", "Ann")
        to_ready(conn, plan)
        ctx = job_registry.JobContext(
            job(conn, "ready", [plan.plan_id]), str(tmp_path / "n.db"), lambda: True
        )
        job_registry.get_handler("send_notice")(ctx)
        assert [m["to"] for m in outbox()] == [[PARENT]]
    finally:
        job_registry._HANDLERS.clear()
        job_registry._HANDLERS.update(saved)
        sys.modules.pop("job_handlers_real", None)


def test_the_scheduler_queues_ready_once_and_not_for_old_news(conn):
    plan = add_child(conn, "s1", "Ann")
    to_ready(conn, plan)
    now = jobs.utcnow()

    def ready_keys():
        rows = conn.execute("SELECT idempotency_key FROM jobs WHERE kind='send_notice'")
        return [r[0] for r in rows if r[0].startswith("ready:")]

    scheduler.tick(now + timedelta(hours=25), conn)
    assert ready_keys() == []
    scheduler.tick(now, conn)
    scheduler.tick(now + timedelta(minutes=5), conn)
    assert ready_keys() == [f"ready:{plan.plan_id}"]
    # the names erasure matches on, and enough tries to outlast a mail outage
    row = conn.execute(
        "SELECT payload_json, max_attempts FROM jobs WHERE idempotency_key LIKE 'ready:%'"
    ).fetchone()
    assert json.loads(row[0])["plan_id"] == plan.plan_id and row[1] == 10


def test_a_weekend_sends_each_reminder_once(conn, outbox):
    """Scheduler and sender together, for a parent who does nothing until Sunday's email."""
    add_user(conn)
    add_child(conn, "s1", "Ann")
    seen = []

    def step(now):
        scheduler.tick(now, conn)
        for r in conn.execute(
            "SELECT id FROM jobs WHERE kind='send_notice' ORDER BY id"
        ).fetchall():
            if r[0] not in seen:
                seen.append(r[0])
                notice_mail.send(conn, jobs.get_job(conn, r[0]), now=now)

    step(datetime(2026, 1, 9, 15, tzinfo=NY))
    step(datetime(2026, 1, 9, 15, 5, tzinfo=NY))
    step(
        datetime(2026, 1, 10, 10, tzinfo=NY)
    )  # no check-in: moved on, the ideas are not written yet
    plan = wp.get_plan(conn, FAM, conn.execute("SELECT plan_id FROM week_plan").fetchone()[0])
    wp.store_outlines(conn, plan.family_id, plan.plan_id, outlines())
    ls.advance(conn, plan.family_id, plan.plan_id, ls.Event("outlines_ready"))
    step(datetime(2026, 1, 10, 10, 5, tzinfo=NY))
    step(datetime(2026, 1, 11, 8, tzinfo=NY))
    step(datetime(2026, 1, 11, 8, 5, tzinfo=NY))
    assert [m["subject"] for m in outbox()] == [
        "How did this week go?",
        "Pick next week's theme",
        "Pick a theme by noon today",
    ]
