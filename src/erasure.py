"""Erase a child, or a whole family, from everywhere this app keeps them.

The one place that knows every table and folder holding a family's data: a new one is added here,
and ``tests/test_erasure.py`` fails when a table naming a family, child, login or email is not
listed. What goes and what stays: ``docs/reference/deleting-data.md``.

Rows go in one transaction with ``secure_delete`` on (deleted text is overwritten, not just
unlinked), mostly through the schema's ``ON DELETE CASCADE`` from ``student_profiles``,
``app_user`` and ``family``; the write-ahead log is checkpointed after. Files go just before the
commit, only strictly inside ``artifacts/``, ``logs/`` and the authoring-runs folder; a link is removed,
never followed.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from auth import store
from authoring.pipeline import runs_dir
from db_utils import get_db_path

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = PROJECT_ROOT / "artifacts"
LOGS = PROJECT_ROOT / "logs"


@dataclass
class Report:
    children: int = 0
    files_removed: int = 0
    files_left: list[str] = field(default_factory=list)


def _json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _entries(folder: Path) -> list[Path]:
    return sorted(folder.iterdir()) if folder.is_dir() else []


def _child_files(conn, family_id: str, student_id: str) -> list[tuple[Path, Path]]:
    """(path, the root it must stay inside) for every file that belongs to the child. Names are
    matched exactly and logs are opened, so a child whose id starts another's never takes theirs."""
    key = (family_id, student_id)
    sheets = conn.execute(
        "SELECT a.file_path FROM worksheet_artifacts a JOIN weekly_packets p "
        "ON p.family_id=a.family_id AND p.packet_id=a.packet_id "
        "WHERE p.family_id=? AND p.student_id=?",
        key,
    )
    found = [(PROJECT_ROOT / path, ARTIFACTS) for (path,) in sheets if path]
    # The older generator's week folder: artifacts/plan_<child>_<YYYY-MM-DD>/
    week = re.compile(rf"plan_{re.escape(student_id)}_\d{{4}}-\d{{2}}-\d{{2}}")
    found += [(d, ARTIFACTS) for d in _entries(ARTIFACTS) if week.fullmatch(d.name)]
    # Its request logs (logs/weekly_plan_*.json) and prompt logs (logs/generate-weekly/<run>/).
    found += [
        (f, LOGS)
        for f in _entries(LOGS)
        if f.name.startswith("weekly_plan_")
        and (_json(f).get("request") or {}).get("student_id") == student_id
    ]
    found += [
        (d, LOGS)
        for d in _entries(LOGS / "generate-weekly")
        if _json(d / "run_metadata.json").get("student_id") == student_id
    ]
    # Authoring run records are named after the week's packet id; a failed run after the packet
    # id it would have had, pk_<plan_id> (job_handlers_real.packet_id_for).
    names = conn.execute(
        "SELECT packet_id FROM weekly_packets WHERE family_id=?1 AND student_id=?2 "
        "UNION SELECT 'pk_' || plan_id FROM week_plan WHERE family_id=?1 AND student_id=?2",
        key,
    )
    runs = runs_dir()
    found += [(runs / f"{n}.json", runs) for (n,) in names if "/" not in n]
    return found


def _remove(path: Path, root: Path, report: Report) -> None:
    """Remove a file or folder strictly inside ``root``; a link is removed itself, never followed."""
    link = path.is_symlink()
    if not (link or path.exists()):
        return
    real = path.parent.resolve() / path.name if link else path.resolve()
    if root.resolve() not in real.parents:
        return
    try:
        if link or not path.is_dir():
            path.unlink()
            report.files_removed += 1
        else:
            report.files_removed += sum(1 for p in path.rglob("*") if not p.is_dir())
            shutil.rmtree(path)
    except OSError:
        report.files_left.append(str(path))


def _erase_children(conn, family_id: str, children: list[str]) -> list[tuple[Path, Path]]:
    """Delete the children's rows (inside the caller's transaction); return their files."""
    files = []
    for student_id in children:
        key = (family_id, student_id)
        files += _child_files(conn, family_id, student_id)
        # Jobs name the plan in their payload, and a failed job's error can quote the child.
        conn.execute(
            "DELETE FROM jobs WHERE family_id=? AND json_extract(payload_json, '$.plan_id') IN "
            "(SELECT plan_id FROM week_plan WHERE family_id=? AND student_id=?)",
            (family_id, *key),
        )
        conn.execute("UPDATE llm_usage SET student_id=NULL WHERE family_id=? AND student_id=?", key)
        # Cascades to weeks, days, worksheets, week documents, prep checks, check-ins, week plans
        # and the loop's history.
        conn.execute("DELETE FROM student_profiles WHERE family_id=? AND student_id=?", key)
    return files


def _erase_logins(conn, family_id: str) -> None:
    names = [
        r[0] for r in conn.execute("SELECT username FROM app_user WHERE family_id=?", (family_id,))
    ]
    for name in names:
        conn.execute("DELETE FROM auth_challenge WHERE subject=?", (name,))
        conn.execute("DELETE FROM invite_request WHERE email=?", (name,))
        store.clear_attempts(conn, name)
    # Cascades to sessions and permissions; invites keep their row with who made or used it cleared.
    conn.execute("DELETE FROM app_user WHERE family_id=?", (family_id,))


def _run(change) -> Report | None:
    """Run ``change(conn)`` in one secure-delete transaction and remove the files it returns
    before the commit: a crash rolls the rows back, and running it again finds every file left."""
    conn = sqlite3.connect(get_db_path(), isolation_level=None, timeout=30)
    try:
        conn.execute("PRAGMA foreign_keys = ON")  # the deletes cascade
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            result = change(conn)
            if result is None:
                conn.execute("ROLLBACK")
                return None
            children, files = result
            report = Report(children=children)
            for path, root in files:
                _remove(path, root, report)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:  # a failed COMMIT may have ended it already
                conn.execute("ROLLBACK")
            raise
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    if report.files_left:
        logger.warning("erasure: could not remove %s", report.files_left)
    return report


def erase_child(family_id: str, student_id: str) -> Report | None:
    """Erase one child of one family. None when the family has no such child."""

    def change(conn):
        found = conn.execute(
            "SELECT 1 FROM student_profiles WHERE family_id=? AND student_id=?",
            (family_id, student_id),
        ).fetchone()
        return (1, _erase_children(conn, family_id, [student_id])) if found else None

    return _run(change)


def erase_family(family_id: str, closable_only: bool = False) -> Report | None:
    """Erase a family: every child, every login, its settings and jobs, then the family row. A
    second call finds nothing. ``closable_only``: None, changing nothing, unless the family may
    close in the app (``store.family_can_close``, checked under the transaction's write lock)."""

    def change(conn):
        if closable_only and not store.family_can_close(conn, family_id):
            return None
        children = [
            r[0]
            for r in conn.execute(
                "SELECT student_id FROM student_profiles WHERE family_id=?", (family_id,)
            )
        ]
        files = _erase_children(conn, family_id, children)
        _erase_logins(conn, family_id)
        conn.execute("UPDATE llm_usage SET family_id=NULL WHERE family_id=?", (family_id,))
        for table in ("jobs", "family_settings", "session", "parent_user"):
            conn.execute(f"DELETE FROM {table} WHERE family_id=?", (family_id,))
        # The login-off family keeps its row so the app still starts; any other family goes, and
        # its audit_log rows stay with the family id cleared (ON DELETE SET NULL).
        if family_id != store.DEFAULT_FAMILY:
            conn.execute("DELETE FROM family WHERE family_id=?", (family_id,))
        return len(children), files

    return _run(change)
