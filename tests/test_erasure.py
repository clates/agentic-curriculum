"""Erasing a child or a family: every row, every file, nothing of anyone else's."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import db_utils  # noqa: E402
import erasure  # noqa: E402
from auth import clock, lockout, passwords, service, store  # noqa: E402
from auth.web import COOKIE_NAME  # noqa: E402
from main import app  # noqa: E402
from migrations import apply_migrations  # noqa: E402

PASSWORD = "correct horse battery"
FAST = passwords.ScryptParams(n=2**10, r=8, p=1)
STAMP = "2026-11-25T15:00:00Z"
WEEK = "2026-11-23"


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = tmp_path / "erase.db"
    monkeypatch.setenv("CURRICULUM_DB_PATH", str(db))
    monkeypatch.setattr(db_utils, "DB_FILE", str(db))
    for name in ("AUTH_REQUIRED", "AUTH_BACKOFF_SCALE", "COOKIE_SECURE", "AUTH_ALLOWED_HOSTS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(passwords, "CURRENT", FAST)
    monkeypatch.setattr(lockout, "_last_prune", float("-inf"))
    monkeypatch.setattr(service, "_slots", None)
    roots = erasure.FileRoots(
        artifacts=tmp_path / "app" / "artifacts",
        logs=tmp_path / "app" / "logs",
        authoring_runs=tmp_path / "authoring_runs",
    )
    for d in (roots.artifacts, roots.logs, roots.authoring_runs):
        d.mkdir(parents=True)
    monkeypatch.setattr(erasure.FileRoots, "default", classmethod(lambda cls, _db: roots))
    apply_migrations(db)
    yield db, roots


def q(db: Path, sql: str, *args) -> list[tuple]:
    conn = sqlite3.connect(db)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def family(db: Path, name: str = "The Lovelaces") -> str:
    conn = store.connect()
    try:
        return store.create_family(conn, name)
    finally:
        conn.close()


def seed_child(db: Path, roots: erasure.FileRoots, fam: str, sid: str, marker: str) -> dict:
    """One child with a row in every table that can hold a child, and a file in every folder."""
    packet, plan = f"pkt_{sid}", f"wp_{sid}"
    week_dir = roots.artifacts / f"plan_{sid}_{WEEK}" / "monday"
    week_dir.mkdir(parents=True)
    sheet = week_dir / "sheet.html"
    sheet.write_text(f"<p>{marker}</p>")
    log = roots.logs / f"weekly_plan_{sid}_x.json"
    log.write_text(json.dumps({"request": {"student_id": sid}, "response": marker}))
    run = roots.logs / "generate-weekly" / f"run_{sid}"
    run.mkdir(parents=True)
    (run / "run_metadata.json").write_text(json.dumps({"student_id": sid}))
    (run / "prompt.json").write_text(json.dumps({"prompt": f"Parent notes: {marker}"}))
    record = roots.authoring_runs / f"{packet}.json"
    record.write_text("{}")

    meta = json.dumps({"name": marker, "notes": f"{marker} likes owls"})
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("")
    conn.execute(
        "INSERT INTO student_profiles (student_id, progress_blob, plan_rules_blob, metadata_blob, "
        "family_id) VALUES (?,?,?,?,?)",
        (sid, "{}", "{}", meta, fam),
    )
    conn.execute(
        "INSERT INTO weekly_packets (packet_id, student_id, grade_level, subject, week_of, status, "
        "payload_json, created_at, updated_at, family_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (packet, sid, 2, "Math", WEEK, "ready", json.dumps({"child": marker}), STAMP, STAMP, fam),
    )
    lesson = conn.execute(
        "INSERT INTO daily_lessons (packet_id, day_label, lesson_plan_json, created_at, family_id) "
        "VALUES (?,?,?,?,?)",
        (packet, "Monday", "{}", STAMP, fam),
    ).lastrowid
    conn.execute(
        "INSERT INTO worksheet_artifacts (packet_id, daily_lesson_id, day_label, kind, file_format, "
        "file_path, created_at, family_id) VALUES (?,?,?,?,?,?,?,?)",
        (packet, lesson, "Monday", "worksheet", "html", str(sheet), STAMP, fam),
    )
    conn.execute(
        "INSERT INTO packet_feedback (packet_id, student_id, completed_at, family_id) "
        "VALUES (?,?,?,?)",
        (packet, sid, STAMP, fam),
    )
    conn.execute(
        "INSERT INTO week_documents (family_id, packet_id, schema_version, doc_json, created_at, "
        "updated_at) VALUES (?,?,?,?,?,?)",
        (fam, packet, 1, json.dumps({"title": marker}), STAMP, STAMP),
    )
    conn.execute(
        "INSERT INTO prep_checks (family_id, packet_id, check_id, position, day, standard_id, kind) "
        "VALUES (?,?,?,?,?,?,?)",
        (fam, packet, "c1", 0, "Monday", "std", "quiz"),
    )
    conn.execute(
        "INSERT INTO week_plan (plan_id, family_id, student_id, week_start, outlines_json, "
        "created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        (plan, fam, sid, WEEK, json.dumps({"for": marker}), STAMP, STAMP),
    )
    conn.execute(
        "INSERT INTO loop_event (family_id, plan_id, event_type, from_status, to_status, "
        "created_at) VALUES (?,?,?,?,?,?)",
        (fam, plan, "created", "awaiting_feedback", "awaiting_feedback", STAMP),
    )
    conn.execute(
        "INSERT INTO jobs (family_id, kind, payload_json, idempotency_key, state, run_after, "
        "last_error, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (fam, "author", json.dumps({"plan_id": plan}), f"author:{plan}", "dead", STAMP,
         f"ValueError: {marker}", STAMP, STAMP),
    )  # fmt: skip
    conn.execute(
        "INSERT INTO llm_usage (usage_id, family_id, student_id, task, model, prompt_tokens, "
        "status, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (f"u_{sid}", fam, sid, "author", "m", 100, "ok", STAMP),
    )
    conn.commit()
    conn.close()
    return {"files": [sheet, log, run, record], "packet": packet, "plan": plan}


def child_rows(db: Path, sid: str) -> dict[str, int]:
    tables = {
        "student_profiles": "student_id=?",
        "weekly_packets": "student_id=?",
        "daily_lessons": "packet_id='pkt_'||?",
        "worksheet_artifacts": "packet_id='pkt_'||?",
        "packet_feedback": "student_id=?",
        "week_documents": "packet_id='pkt_'||?",
        "prep_checks": "packet_id='pkt_'||?",
        "week_plan": "student_id=?",
        "loop_event": "plan_id='wp_'||?",
        "jobs": "json_extract(payload_json,'$.plan_id')='wp_'||?",
        "llm_usage": "student_id=?",
    }
    return {t: q(db, f"SELECT COUNT(*) FROM {t} WHERE {w}", sid)[0][0] for t, w in tables.items()}


def all_gone(counts: dict[str, int]) -> bool:
    return not any(counts.values())


# --- a child ---------------------------------------------------------------------------------------


def test_erasing_a_child_removes_every_row_and_file_and_keeps_its_sibling(env):
    db, roots = env
    fam = family(db)
    ada = seed_child(db, roots, fam, "stu_ada", "Adaline")
    bo = seed_child(db, roots, fam, "stu_bo", "Bogdan")

    report = erasure.erase_child(str(db), fam, "stu_ada", roots)

    assert report is not None and report.children == ["stu_ada"]
    assert all_gone(child_rows(db, "stu_ada"))
    assert not any(p.exists() for p in ada["files"])
    assert not (roots.artifacts / f"plan_stu_ada_{WEEK}").exists()
    assert report.files_removed == 5 and report.files_left == []
    assert all(v == 1 for v in child_rows(db, "stu_bo").values())
    assert all(p.exists() for p in bo["files"])


def test_usage_rows_keep_their_numbers_without_the_child(env):
    db, roots = env
    fam = family(db)
    seed_child(db, roots, fam, "stu_ada", "Adaline")
    erasure.erase_child(str(db), fam, "stu_ada", roots)
    assert q(db, "SELECT family_id, student_id, prompt_tokens FROM llm_usage") == [(fam, None, 100)]


def test_a_child_of_another_family_is_untouched(env):
    db, roots = env
    mine, theirs = family(db), family(db, "Others")
    other = seed_child(db, roots, theirs, "stu_other", "Otto")
    assert erasure.erase_child(str(db), mine, "stu_other", roots) is None
    assert all(v == 1 for v in child_rows(db, "stu_other").values())
    assert all(p.exists() for p in other["files"])


def test_an_id_that_starts_another_childs_id_removes_only_its_own_files(env):
    db, roots = env
    fam = family(db)
    seed_child(db, roots, fam, "stu_a", "Anna")
    longer = seed_child(db, roots, fam, "stu_a_b", "Anabel")  # plan_stu_a_* would match it
    erasure.erase_child(str(db), fam, "stu_a", roots)
    assert all(p.exists() for p in longer["files"])
    assert (roots.artifacts / f"plan_stu_a_b_{WEEK}").exists()


def test_a_link_to_outside_is_removed_but_its_target_is_not(env, tmp_path):
    db, roots = env
    fam = family(db)
    seed_child(db, roots, fam, "stu_ada", "Adaline")
    outside = tmp_path / "precious.txt"
    outside.write_text("keep me")
    link = roots.artifacts / f"plan_stu_ada_{WEEK}" / "monday" / "link.html"
    link.symlink_to(outside)
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE worksheet_artifacts SET file_path=? WHERE packet_id='pkt_stu_ada'", (str(outside),)
    )
    conn.commit()
    conn.close()
    erasure.erase_child(str(db), fam, "stu_ada", roots)
    assert outside.read_text() == "keep me"
    assert not link.exists() and not link.is_symlink()


def test_the_deleted_text_is_not_left_in_the_database_file(env):
    db, roots = env
    fam = family(db)
    seed_child(db, roots, fam, "stu_ada", "Zqxwvutsrlemon")
    seed_child(db, roots, fam, "stu_bo", "Bogdan")
    erasure.erase_child(str(db), fam, "stu_ada", roots)
    blobs = b"".join(p.read_bytes() for p in db.parent.glob(db.name + "*"))
    assert b"Zqxwvutsrlemon" not in blobs
    assert b"Bogdan" in blobs


# --- a family --------------------------------------------------------------------------------------


def make_login(db: Path, fam: str, name: str, admin: bool = False):
    conn = store.connect()
    try:
        user = store.create_user(conn, name, PASSWORD, fam)
        if admin:
            store.grant(conn, name, "admin")
        token = store.create_session(conn, user.id, "pytest")
        conn.execute(
            "INSERT INTO auth_challenge (challenge_id, purpose, subject, code_hash, created_at, "
            "expires_at) VALUES (?,?,?,?,?,?)",
            (f"ch_{name}", "verify_email", name, "h", 0, 1),
        )
        for scope, key in (("user", name), ("user_ip", f"{name}|1.2.3.4"), ("ip", "1.2.3.4")):
            conn.execute(
                "INSERT OR IGNORE INTO login_attempt (scope, key, failures, window_start) "
                "VALUES (?,?,1,0)",
                (scope, key),
            )
        conn.execute(
            "INSERT INTO login_attempt (scope, key, failures, window_start) VALUES ('user',?,1,0)",
            (f"register:{name}",),
        )
    finally:
        conn.close()
    return user, token


def test_erasing_a_family_removes_children_logins_and_the_family(env):
    db, roots = env
    fam, other = family(db), family(db, "Others")
    ada = seed_child(db, roots, fam, "stu_ada", "Adaline")
    otto = seed_child(db, roots, other, "stu_otto", "Otto")
    user, _ = make_login(db, fam, "ada.parent@example.com")
    make_login(db, other, "otto.parent@example.com")
    conn = store.connect()
    code, _ = store.create_invite(conn, user.id)
    store.consume_invite(conn, code, user.id)
    conn.execute(
        "INSERT INTO family_settings (family_id, timezone, updated_at) VALUES (?,?,?)",
        (fam, "America/New_York", STAMP),
    )
    conn.execute(
        "INSERT INTO audit_log (family_id, user_id, action, target, created_at) "
        "VALUES (?,?,?,?,?)",
        (fam, "usr_admin", "view", "stu_ada", STAMP),
    )
    conn.close()

    report = erasure.erase_family(str(db), fam, roots)

    assert report.children == ["stu_ada"]
    assert all_gone(child_rows(db, "stu_ada"))
    assert not any(p.exists() for p in ada["files"])
    assert q(db, "SELECT COUNT(*) FROM family WHERE family_id=?", fam) == [(0,)]
    assert q(db, "SELECT COUNT(*) FROM app_user WHERE family_id=?", fam) == [(0,)]
    assert q(db, "SELECT COUNT(*) FROM auth_session WHERE user_id=?", user.id) == [(0,)]
    assert q(db, "SELECT COUNT(*) FROM family_settings WHERE family_id=?", fam) == [(0,)]
    assert q(db, "SELECT subject FROM auth_challenge") == [("otto.parent@example.com",)]
    assert sorted(k for (k,) in q(db, "SELECT key FROM login_attempt")) == [
        "1.2.3.4",
        "otto.parent@example.com",
        "otto.parent@example.com|1.2.3.4",
        "register:otto.parent@example.com",
    ]
    assert q(db, "SELECT created_by, used_by FROM invite") == [(None, None)]
    assert q(db, "SELECT family_id, target FROM audit_log") == [(None, "stu_ada")]
    # the other family is whole
    assert all(v == 1 for v in child_rows(db, "stu_otto").values())
    assert all(p.exists() for p in otto["files"])
    assert q(db, "SELECT COUNT(*) FROM app_user WHERE family_id=?", other) == [(1,)]


def test_erasing_a_family_twice_removes_nothing_the_second_time(env):
    db, roots = env
    fam = family(db)
    seed_child(db, roots, fam, "stu_ada", "Adaline")
    erasure.erase_family(str(db), fam, roots)
    again = erasure.erase_family(str(db), fam, roots)
    assert again.as_dict() == {"children": 0, "rows": {}, "files_removed": 0, "files_left": 0}


def test_the_self_host_family_keeps_its_row(env):
    db, roots = env
    seed_child(db, roots, "fam_local", "stu_ada", "Adaline")
    erasure.erase_family(str(db), "fam_local", roots)
    assert q(db, "SELECT family_id FROM family") == [("fam_local",)]
    assert all_gone(child_rows(db, "stu_ada"))


# Every table that can name a family or a child, and what erasure does with it. A new table with a
# family_id or student_id column fails this test until erasure.py handles it and it is listed here.
HANDLED = {
    "student_profiles", "weekly_packets", "daily_lessons", "worksheet_artifacts", "packet_feedback",
    "week_documents", "prep_checks", "week_plan", "loop_event", "jobs", "family_settings",
    "app_user", "session", "parent_user", "family",
}  # fmt: skip
KEPT_WITHOUT_IDS = {"llm_usage", "audit_log"}


def test_every_table_that_names_a_family_or_child_is_handled(env):
    db, _ = env
    named = set()
    for (table,) in q(db, "SELECT name FROM sqlite_master WHERE type='table'"):
        cols = {r[1] for r in q(db, f"PRAGMA table_info({table})")}
        if cols & {"family_id", "student_id"}:
            named.add(table)
    assert named == HANDLED | KEPT_WITHOUT_IDS


# --- the routes --------------------------------------------------------------------------------


@pytest.fixture
def signed_in(env, monkeypatch):
    db, roots = env
    monkeypatch.setenv("AUTH_REQUIRED", "1")
    clock.set_source(lambda: 1_000_000.0)
    fam = family(db)
    _, token = make_login(db, fam, "parent")
    c = TestClient(app)
    c.cookies.set(COOKIE_NAME, token)
    yield c, db, roots, fam
    clock.set_source(None)


def test_removing_a_child_through_the_api_erases_its_files(signed_in):
    c, db, roots, fam = signed_in
    ada = seed_child(db, roots, fam, "stu_ada", "Adaline")
    assert c.delete("/student/stu_ada").status_code == 204
    assert all_gone(child_rows(db, "stu_ada"))
    assert not any(p.exists() for p in ada["files"])
    assert c.delete("/student/stu_ada").status_code == 404


def test_another_familys_child_cannot_be_removed(signed_in):
    c, db, roots, _ = signed_in
    other = family(db, "Others")
    seed_child(db, roots, other, "stu_otto", "Otto")
    assert c.delete("/student/stu_otto").status_code == 404
    assert child_rows(db, "stu_otto")["student_profiles"] == 1


def test_closing_the_account_erases_the_family_and_signs_out(signed_in):
    c, db, roots, fam = signed_in
    ada = seed_child(db, roots, fam, "stu_ada", "Adaline")
    r = c.post("/account/delete", json={"password": PASSWORD, "confirm": "delete"})
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] is True and r.json()["children"] == 1
    assert COOKIE_NAME in r.headers["set-cookie"] and "Max-Age=0" in r.headers["set-cookie"]
    assert q(db, "SELECT COUNT(*) FROM family WHERE family_id=?", fam) == [(0,)]
    assert not any(p.exists() for p in ada["files"])
    assert c.get("/students").status_code == 401


@pytest.mark.parametrize(
    "body, status",
    [
        ({"password": "wrong password!!", "confirm": "delete"}, 403),
        ({"password": PASSWORD, "confirm": "yes"}, 422),
        ({"password": PASSWORD}, 422),
    ],
)
def test_closing_the_account_needs_the_password_and_the_word(signed_in, body, status):
    c, db, roots, fam = signed_in
    seed_child(db, roots, fam, "stu_ada", "Adaline")
    assert c.post("/account/delete", json=body).status_code == status
    assert child_rows(db, "stu_ada")["student_profiles"] == 1
    assert c.get("/students").status_code == 200


def test_repeated_wrong_passwords_lock_the_close(signed_in):
    c, *_ = signed_in
    codes = [
        c.post(
            "/account/delete", json={"password": f"wrong {i} xxxxxxx", "confirm": "delete"}
        ).status_code
        for i in range(8)
    ]
    assert codes[0] == 403 and 429 in codes


def test_an_admin_closes_their_account_from_the_command_line(signed_in):
    c, db, _, fam = signed_in
    conn = store.connect()
    store.grant(conn, "parent", "admin")
    conn.close()
    r = c.post("/account/delete", json={"password": PASSWORD, "confirm": "delete"})
    assert r.status_code == 409
    assert q(db, "SELECT COUNT(*) FROM family WHERE family_id=?", fam) == [(1,)]


def test_with_login_off_there_is_no_account_to_close(env):
    r = TestClient(app).post("/account/delete", json={"password": PASSWORD, "confirm": "delete"})
    assert r.status_code == 404


def test_closing_needs_a_session(env, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "1")
    r = TestClient(app).post("/account/delete", json={"password": PASSWORD, "confirm": "delete"})
    assert r.status_code == 401


# --- the command line --------------------------------------------------------------------------


def run_cli(db: Path, *args):
    import os

    env = {**os.environ, "CURRICULUM_DB_PATH": str(db), "PYTHONPATH": str(ROOT / "src")}
    env["AUTHORING_RUNS_DIR"] = str(db.parent / "authoring_runs")
    return subprocess.run(
        [sys.executable, "-m", "auth", *args], cwd=ROOT / "src", env=env,
        capture_output=True, text=True, stdin=subprocess.DEVNULL,
    )  # fmt: skip


def test_the_command_line_asks_for_yes_then_erases(env):
    db, roots = env
    fam = family(db)
    seed_child(db, roots, fam, "stu_ada", "Adaline")
    make_login(db, fam, "parent@example.com")

    dry = run_cli(db, "delete-family", "parent@example.com")
    assert dry.returncode == 1 and "Nothing was changed" in dry.stderr
    assert "1 children" in dry.stderr and "parent@example.com" in dry.stderr
    assert child_rows(db, "stu_ada")["student_profiles"] == 1

    done = run_cli(db, "delete-family", "Parent@Example.com", "--yes")
    assert done.returncode == 0, done.stderr
    assert f"Erased family {fam}: 1 children" in done.stdout
    assert all_gone(child_rows(db, "stu_ada"))
    assert q(db, "SELECT COUNT(*) FROM app_user") == [(0,)]


def test_the_command_line_refuses_an_unknown_login(env):
    db, _ = env
    r = run_cli(db, "delete-family", "nobody", "--yes")
    assert r.returncode == 1 and "No such user" in r.stderr
