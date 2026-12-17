"""Erasing a child or a family: every row, every file, nothing of anyone else's, nothing outside."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import db_utils  # noqa: E402
import erasure  # noqa: E402
from auth import clock, lockout, passwords, service, store  # noqa: E402
from auth.__main__ import main as cli  # noqa: E402
from auth.web import COOKIE_NAME  # noqa: E402
from main import app  # noqa: E402
from migrations import apply_migrations  # noqa: E402

PASSWORD = "correct horse battery"
STAMP = "2026-11-25T15:00:00Z"
WEEK = "2026-11-23"


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = tmp_path / "erase.db"
    monkeypatch.setenv("CURRICULUM_DB_PATH", str(db))
    monkeypatch.setattr(db_utils, "DB_FILE", str(db))
    for name in ("AUTH_REQUIRED", "AUTH_BACKOFF_SCALE", "COOKIE_SECURE", "AUTH_ALLOWED_HOSTS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(passwords, "CURRENT", passwords.ScryptParams(n=2**10, r=8, p=1))
    monkeypatch.setattr(lockout, "_last_prune", float("-inf"))
    monkeypatch.setattr(service, "_slots", None)
    roots = SimpleNamespace(
        artifacts=tmp_path / "app" / "artifacts",
        logs=tmp_path / "app" / "logs",
        runs=tmp_path / "authoring_runs",
    )
    for d in vars(roots).values():
        d.mkdir(parents=True)
    monkeypatch.setattr(erasure, "ARTIFACTS", roots.artifacts)
    monkeypatch.setattr(erasure, "LOGS", roots.logs)
    monkeypatch.setenv("AUTHORING_RUNS_DIR", str(roots.runs))
    apply_migrations(db)
    yield db, roots


def q(db: Path, sql: str, *args) -> list[tuple]:
    conn = sqlite3.connect(db)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def family(name: str = "The Lovelaces") -> str:
    conn = store.connect()
    try:
        return store.create_family(conn, name)
    finally:
        conn.close()


def seed_child(db, roots, fam: str, sid: str, marker: str, packet: str | None = None) -> list:
    """A child with a row in every table that can hold one, and a file in every folder. Returns
    the files (none when ``packet`` is given: the caller places its own)."""
    packet, plan = packet or f"pkt_{sid}", f"wp_{sid}"
    files = []
    sheet = roots.artifacts / f"plan_{sid}_{WEEK}" / "monday" / "sheet.html"
    if packet == f"pkt_{sid}":
        sheet.parent.mkdir(parents=True)
        sheet.write_text(f"<p>{marker}</p>")
        log = roots.logs / f"weekly_plan_{sid}_x.json"
        log.write_text(json.dumps({"request": {"student_id": sid}, "response": marker}))
        run = roots.logs / "generate-weekly" / f"run_{sid}"
        run.mkdir(parents=True)
        (run / "run_metadata.json").write_text(json.dumps({"student_id": sid}))
        (run / "prompt.json").write_text(json.dumps({"prompt": f"Parent notes: {marker}"}))
        record, failed = roots.runs / f"{packet}.json", roots.runs / f"pk_{plan}.json"
        record.write_text("{}")
        failed.write_text(json.dumps({"final_errors": [marker]}))
        files = [sheet.parent.parent, log, run, record, failed]

    conn = sqlite3.connect(db)
    conn.execute("PRAGMA foreign_keys = ON")
    meta = json.dumps({"name": marker, "notes": f"{marker} likes owls"})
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
    return files


def child_rows(db: Path, sid: str) -> dict[str, int]:
    """Rows per table that still name the child (seeded with packet pkt_<sid>, plan wp_<sid>)."""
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


def gone(db, sid) -> bool:
    return not any(child_rows(db, sid).values())


def whole(db, sid) -> bool:
    return all(n == 1 for n in child_rows(db, sid).values())


# --- a child -------------------------------------------------------------------------------------


def test_erasing_a_child_removes_every_row_and_file_and_keeps_its_sibling(env):
    db, roots = env
    fam = family()
    ada = seed_child(db, roots, fam, "stu_ada", "Adaline")
    bo = seed_child(db, roots, fam, "stu_bo", "Bogdan")

    report = erasure.erase_child(fam, "stu_ada")

    assert gone(db, "stu_ada")
    assert not any(p.exists() for p in ada)
    assert report.files_removed == 6 and report.files_left == []
    assert q(
        db, "SELECT family_id, student_id, prompt_tokens FROM llm_usage WHERE usage_id='u_stu_ada'"
    ) == [(fam, None, 100)]
    assert whole(db, "stu_bo") and all(p.exists() for p in bo)


def test_a_child_of_another_family_is_untouched(env):
    db, roots = env
    mine, theirs = family(), family("Others")
    other = seed_child(db, roots, theirs, "stu_other", "Otto")
    assert erasure.erase_child(mine, "stu_other") is None
    assert whole(db, "stu_other") and all(p.exists() for p in other)


def test_an_id_that_starts_another_childs_id_removes_only_its_own_files(env):
    db, roots = env
    fam = family()
    seed_child(db, roots, fam, "stu_a", "Anna")
    longer = seed_child(db, roots, fam, "stu_a_b", "Anabel")  # plan_stu_a_* would match it
    erasure.erase_child(fam, "stu_a")
    assert all(p.exists() for p in longer)


def test_links_are_removed_and_never_followed(env, tmp_path):
    db, roots = env
    fam = family()
    seed_child(db, roots, fam, "stu_ada", "Adaline")
    precious = tmp_path / "precious"
    (precious / "monday").mkdir(parents=True)
    (precious / "monday" / "keep.html").write_text("keep me")
    # The week folder of a second child is a link to a folder outside; a sheet is a link too.
    seed_child(db, roots, fam, "stu_bo", "Bogdan", packet="pkt_bo2")
    week = roots.artifacts / f"plan_stu_bo_{WEEK}"
    week.symlink_to(precious, target_is_directory=True)
    sheet = roots.artifacts / f"plan_stu_ada_{WEEK}" / "monday" / "link.html"
    sheet.symlink_to(precious / "monday" / "keep.html")
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE worksheet_artifacts SET file_path=? WHERE packet_id='pkt_stu_ada'", (str(sheet),)
    )
    conn.commit()
    conn.close()

    erasure.erase_child(fam, "stu_ada")
    erasure.erase_child(fam, "stu_bo")

    assert (precious / "monday" / "keep.html").read_text() == "keep me"
    assert not sheet.is_symlink() and not week.is_symlink()


def test_nothing_outside_the_folders_is_touched_whatever_the_ids_and_paths_say(env, tmp_path):
    db, roots = env
    fam = family()
    outside = tmp_path / "app" / "precious.txt"
    outside.write_text("keep me")
    (roots.runs.parent / "precious.json").write_text("keep me")
    seed_child(db, roots, fam, "../x", "Xena", packet="../precious")  # run record ../precious.json
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE worksheet_artifacts SET file_path=?",
        (str(roots.artifacts / ".." / "precious.txt"),),
    )
    for path in (str(roots.artifacts), "/", ""):  # the root itself, the disk, nothing
        conn.execute(
            "INSERT INTO worksheet_artifacts (packet_id, daily_lesson_id, day_label, kind, "
            "file_format, file_path, created_at, family_id) SELECT packet_id, daily_lesson_id, "
            "day_label, kind, file_format, ?, created_at, ? FROM worksheet_artifacts LIMIT 1",
            (path, fam),
        )
    conn.commit()
    conn.close()

    report = erasure.erase_child(fam, "../x")

    assert report.files_removed == 0 and q(db, "SELECT COUNT(*) FROM student_profiles") == [(0,)]
    assert outside.exists() and (roots.runs.parent / "precious.json").exists()
    assert roots.artifacts.is_dir()


def test_missing_folders_are_fine(env):
    db, roots = env
    fam = family()
    seed_child(db, roots, fam, "stu_ada", "Adaline", packet="pkt_only_rows")
    for d in vars(roots).values():
        d.rmdir()
    assert erasure.erase_child(fam, "stu_ada").files_removed == 0


def test_a_crash_while_removing_files_keeps_every_row(env, monkeypatch):
    db, roots = env
    fam = family()
    seed_child(db, roots, fam, "stu_ada", "Adaline")

    def crash(*_args):
        raise RuntimeError("power cut")

    monkeypatch.setattr(erasure, "_remove", crash)
    with pytest.raises(RuntimeError):
        erasure.erase_child(fam, "stu_ada")
    assert whole(db, "stu_ada")


def test_a_file_that_cannot_be_removed_is_reported_and_the_rows_still_go(env, monkeypatch):
    db, roots = env
    fam = family()
    seed_child(db, roots, fam, "stu_ada", "Adaline")

    def refuse(path):
        raise PermissionError(path)

    monkeypatch.setattr(erasure.shutil, "rmtree", refuse)
    report = erasure.erase_child(fam, "stu_ada")
    assert str(roots.artifacts / f"plan_stu_ada_{WEEK}") in report.files_left
    assert gone(db, "stu_ada")


def test_the_deleted_text_is_not_left_in_the_database_file(env):
    db, roots = env
    fam = family()
    seed_child(db, roots, fam, "stu_ada", "Zqxwvutsrlemon")
    seed_child(db, roots, fam, "stu_bo", "Bogdan")
    erasure.erase_child(fam, "stu_ada")
    blobs = b"".join(p.read_bytes() for p in db.parent.glob(db.name + "*"))
    assert b"Zqxwvutsrlemon" not in blobs and b"Bogdan" in blobs


# --- a family ------------------------------------------------------------------------------------


def make_login(fam: str, name: str):
    """A login with a session, a sign-in code, lockout rows and an invite request."""
    conn = store.connect()
    try:
        user = store.create_user(conn, name, PASSWORD, fam)
        token = store.create_session(conn, user.id, "pytest")
        conn.execute(
            "INSERT INTO auth_challenge (challenge_id, purpose, subject, code_hash, created_at, "
            "expires_at) VALUES (?,?,?,?,?,?)",
            (f"ch_{name}", "verify_email", name, "h", 0, 1),
        )
        for scope, key in (
            ("user", name), ("user_ip", f"{name}|1.2.3.4"), ("ip", "1.2.3.4"),
            ("user", f"register:{name}"), ("user_ip", f"verify:{name}|1.2.3.4"),
        ):  # fmt: skip
            conn.execute(
                "INSERT OR IGNORE INTO login_attempt (scope, key, failures, window_start) "
                "VALUES (?,?,1,0)",
                (scope, key),
            )
        conn.execute(
            "INSERT INTO invite_request (request_id, email, requested_at, last_requested_at) "
            "VALUES (?,?,0,0)",
            (f"r_{name}", name),
        )
    finally:
        conn.close()
    return user, token


def test_erasing_a_family_removes_children_logins_and_the_family(env):
    db, roots = env
    fam, other = family(), family("Others")
    ada = seed_child(db, roots, fam, "stu_ada", "Adaline")
    otto = seed_child(db, roots, other, "stu_otto", "Otto")
    user, _ = make_login(fam, "ada.parent@example.com")
    make_login(other, "otto.parent@example.com")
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

    report = erasure.erase_family(fam)

    assert report.children == 1 and gone(db, "stu_ada")
    assert not any(p.exists() for p in ada)
    for table in ("family", "app_user", "family_settings", "jobs"):
        assert q(db, f"SELECT COUNT(*) FROM {table} WHERE family_id=?", fam) == [(0,)]
    assert q(db, "SELECT COUNT(*) FROM auth_session WHERE user_id=?", user.id) == [(0,)]
    assert q(db, "SELECT subject FROM auth_challenge") == [("otto.parent@example.com",)]
    assert q(db, "SELECT email FROM invite_request") == [("otto.parent@example.com",)]
    assert {k for (k,) in q(db, "SELECT key FROM login_attempt")} == {
        "1.2.3.4",
        "otto.parent@example.com",
        "otto.parent@example.com|1.2.3.4",
        "register:otto.parent@example.com",
        "verify:otto.parent@example.com|1.2.3.4",
    }
    assert q(db, "SELECT created_by, used_by FROM invite") == [(None, None)]
    assert q(db, "SELECT family_id, target FROM audit_log") == [(None, "stu_ada")]
    assert q(db, "SELECT family_id, student_id FROM llm_usage WHERE usage_id='u_stu_ada'") == [
        (None, None)
    ]
    assert whole(db, "stu_otto") and all(p.exists() for p in otto)
    assert q(db, "SELECT COUNT(*) FROM app_user WHERE family_id=?", other) == [(1,)]
    assert erasure.erase_family(fam) == erasure.Report()  # a second time finds nothing


def test_the_self_host_family_keeps_its_row(env):
    db, roots = env
    seed_child(db, roots, "fam_local", "stu_ada", "Adaline")
    erasure.erase_family("fam_local")
    assert q(db, "SELECT family_id FROM family") == [("fam_local",)]
    assert gone(db, "stu_ada")


# Every table with a column that names a family, child, login or email, and how erasure handles
# it. A new such table fails this test until erasure.py handles it and it is listed here.
NAMING = {"family_id", "student_id", "user_id", "username", "email", "subject"}
HANDLED = {
    # deleted, directly or by cascade
    "student_profiles", "weekly_packets", "daily_lessons", "worksheet_artifacts", "packet_feedback",
    "week_documents", "prep_checks", "week_plan", "loop_event", "jobs", "family_settings",
    "app_user", "auth_session", "user_permission", "auth_challenge", "invite_request", "family",
    "session", "parent_user", "auth_identity",
    # kept with the ids cleared
    "llm_usage", "audit_log",
    # not family data: its "subject" is math or reading
    "standards",
}  # fmt: skip


def test_every_table_that_names_a_family_child_or_login_is_handled(env):
    db, _ = env
    named = {
        table
        for (table,) in q(db, "SELECT name FROM sqlite_master WHERE type='table'")
        if NAMING & {r[1] for r in q(db, f"PRAGMA table_info({table})")}
    }
    assert named == HANDLED


# --- the routes ----------------------------------------------------------------------------------


@pytest.fixture
def signed_in(env, monkeypatch):
    db, roots = env
    monkeypatch.setenv("AUTH_REQUIRED", "1")
    clock.set_source(lambda: 1_000_000.0)
    fam = family()
    _, token = make_login(fam, "parent")
    c = TestClient(app)
    c.cookies.set(COOKIE_NAME, token)
    yield c, db, roots, fam
    clock.set_source(None)


def test_removing_a_child_through_the_api_erases_its_files(signed_in):
    c, db, roots, fam = signed_in
    ada = seed_child(db, roots, fam, "stu_ada", "Adaline")
    seed_child(db, roots, family("Others"), "stu_otto", "Otto")
    assert c.delete("/student/stu_otto").status_code == 404
    assert whole(db, "stu_otto")
    assert c.delete("/student/stu_ada").status_code == 204
    assert gone(db, "stu_ada") and not any(p.exists() for p in ada)
    assert c.delete("/student/stu_ada").status_code == 404


def test_closing_the_account_erases_the_family_and_signs_out(signed_in):
    c, db, roots, fam = signed_in
    ada = seed_child(db, roots, fam, "stu_ada", "Adaline")
    r = c.post("/account/delete", json={"password": PASSWORD, "confirm": "delete"})
    assert r.status_code == 200, r.text
    assert COOKIE_NAME in r.headers["set-cookie"] and "Max-Age=0" in r.headers["set-cookie"]
    assert q(db, "SELECT COUNT(*) FROM family WHERE family_id=?", fam) == [(0,)]
    assert not any(p.exists() for p in ada)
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
    assert whole(db, "stu_ada") and c.get("/students").status_code == 200


def test_repeated_wrong_passwords_lock_the_close(signed_in):
    c, *_ = signed_in
    body = {"password": "wrong password!!", "confirm": "delete"}
    codes = [c.post("/account/delete", json=body).status_code for _ in range(8)]
    assert codes[0] == 403 and 429 in codes


@pytest.mark.parametrize("case", ["admin", "admin in the family", "fam_local"])
def test_a_family_with_an_admin_or_the_login_off_family_closes_from_the_command_line(
    signed_in, case
):
    c, db, roots, fam = signed_in
    assert c.get("/auth/me").json()["can_close_account"] is True
    conn = store.connect()
    if case == "fam_local":
        fam = "fam_local"
        c.cookies.set(COOKIE_NAME, make_login(fam, "local.parent")[1])
    else:
        if case == "admin in the family":
            make_login(fam, "owner")
        store.grant(conn, "parent" if case == "admin" else "owner", "admin")
    conn.close()
    seed_child(db, roots, fam, "stu_ada", "Adaline")
    assert c.get("/auth/me").json()["can_close_account"] is False
    r = c.post("/account/delete", json={"password": PASSWORD, "confirm": "delete"})
    assert r.status_code == 409
    assert erasure.erase_family(fam, closable_only=True) is None  # checked again under the lock
    assert whole(db, "stu_ada")


def test_with_login_off_there_is_no_account_to_close(env):
    r = TestClient(app).post("/account/delete", json={"password": PASSWORD, "confirm": "delete"})
    assert r.status_code == 404


# --- the command line ----------------------------------------------------------------------------


def test_the_command_line_shows_what_goes_then_erases_with_the_family_id(env, capsys):
    db, roots = env
    fam = family()
    ada = seed_child(db, roots, fam, "stu_ada", "Adaline")
    make_login(fam, "parent@example.com")

    for confirm in ([], ["--yes", "fam_wrong"]):
        assert cli(["delete-family", "parent@example.com", *confirm]) == 1
        err = capsys.readouterr().err
        assert "Nothing was changed" in err and f"--yes {fam}" in err
        assert "1 children" in err and "parent@example.com" in err
    assert whole(db, "stu_ada")

    assert cli(["delete-family", "Parent@Example.com", "--yes", fam]) == 0
    assert f"Erased family {fam}: 1 children" in capsys.readouterr().out
    assert gone(db, "stu_ada") and not any(p.exists() for p in ada)
    assert q(db, "SELECT COUNT(*) FROM app_user") == [(0,)]
    assert cli(["delete-family", "nobody", "--yes", fam]) == 1


def test_the_command_line_warns_about_an_admin_family(env, capsys):
    make_login(family(), "owner")
    conn = store.connect()
    store.grant(conn, "owner", "admin")
    conn.close()
    assert cli(["delete-family", "owner"]) == 1
    assert "WARNING: this family has an admin login." in capsys.readouterr().err
