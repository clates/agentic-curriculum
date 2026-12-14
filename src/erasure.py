"""Erase a child, or a whole family, from everywhere this app keeps them.

A parent who removes a child, or closes the family's account, expects the child to be gone, not
hidden. This module is the one place that knows every table and every folder that can hold a
family's data, so a new table or folder is added here (and ``tests/test_erasure.py`` fails when a
family-scoped table is left out).

What goes, for a child:
  - the profile (name, interests, grades, notes), its weeks, days, worksheets, check-ins, plans,
    week ideas, the loop's history and its queued or failed jobs (a failed job's error can quote
    the child's data);
  - files on disk: printable worksheets under ``artifacts/plan_<child>_<week>/``, the older plan
    generator's request logs (``logs/weekly_plan_<child>_*.json``) and prompt logs
    (``logs/generate-weekly/<run>/``), and the authoring run records named after its weeks.

What goes, for a family, on top of every child: the logins, sessions, sign-in codes, lockout rows
keyed by the login name, permissions, settings and jobs, then the family itself.

What stays, on purpose, without the child or family attached:
  - ``llm_usage`` rows (token counts and cost) keep their numbers so the monthly spend still adds
    up; their family and child ids are cleared. They never held any text.
  - ``audit_log`` rows record that an admin looked at a family's data. They hold ids only and are
    kept as the security record; the family id is cleared when the family goes.
  - Backups taken before the erasure keep the data until they age out (see
    ``docs/how-to/back-up-the-database.md``).

Deleted rows are overwritten in the database file (``PRAGMA secure_delete``), and the write-ahead
log is checkpointed afterwards, so the text does not linger in free pages.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FAMILY = "fam_local"  # the self-host family; its row stays so login-off keeps working
_DATE = r"\d{4}-\d{2}-\d{2}"


@dataclass
class ErasureReport:
    """What one erasure removed. ``files_left`` lists files that could not be removed."""

    children: list[str] = field(default_factory=list)
    rows: Counter = field(default_factory=Counter)
    files_removed: int = 0
    files_left: list[str] = field(default_factory=list)

    def add(self, other: ErasureReport) -> None:
        self.children += other.children
        self.rows.update(other.rows)
        self.files_removed += other.files_removed
        self.files_left += other.files_left

    def as_dict(self) -> dict:
        return {
            "children": len(self.children),
            "rows": dict(sorted(self.rows.items())),
            "files_removed": self.files_removed,
            "files_left": len(self.files_left),
        }


# --- where files live ----------------------------------------------------------------------------


@dataclass(frozen=True)
class FileRoots:
    """The folders that can hold a family's files. Tests point these at a temporary folder."""

    artifacts: Path
    logs: Path
    authoring_runs: Path

    @classmethod
    def default(cls, db_path: str) -> FileRoots:
        runs = os.environ.get("AUTHORING_RUNS_DIR")
        return cls(
            artifacts=PROJECT_ROOT / "artifacts",
            logs=PROJECT_ROOT / "logs",
            authoring_runs=(
                Path(runs) if runs else Path(db_path).resolve().parent / "authoring_runs"
            ),
        )


def _inside(path: Path, root: Path) -> bool:
    """True when ``path`` (symlinks resolved) is inside ``root``: nothing outside is ever touched."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def _remove(path: Path, root: Path, report: ErasureReport) -> None:
    """Remove a file or folder inside ``root``. A symlink is removed itself, never followed."""
    if path.is_symlink():
        if not _inside(path.parent, root):
            return
    elif not path.exists() or not _inside(path, root):
        return
    try:
        if path.is_dir() and not path.is_symlink():
            count = sum(1 for p in path.rglob("*") if p.is_file())
            shutil.rmtree(path)
            report.files_removed += count
        else:
            path.unlink()
            report.files_removed += 1
    except OSError as exc:
        logger.warning("erasure: could not remove %s: %s", path, exc)
        report.files_left.append(str(path))


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _child_files(
    roots: FileRoots, student_id: str, packet_ids: Iterable[str], artifact_paths: Iterable[str]
) -> list[tuple[Path, Path]]:
    """Every file or folder on disk that belongs to this child, each with the root it must stay in.

    Names are matched exactly (``plan_<id>_<date>``), and logs are opened and compared, because a
    child id can be a prefix of another child's, and two ids can clean up to the same file name."""
    found: list[tuple[Path, Path]] = []
    for raw in artifact_paths:
        if raw:
            p = Path(raw)
            found.append(((p if p.is_absolute() else PROJECT_ROOT / p), roots.artifacts))
    week_dir = re.compile(rf"plan_{re.escape(student_id)}_{_DATE}")
    if roots.artifacts.is_dir():
        found += [
            (d, roots.artifacts) for d in roots.artifacts.iterdir() if week_dir.fullmatch(d.name)
        ]
    if roots.logs.is_dir():
        for f in roots.logs.glob("weekly_plan_*.json"):
            if (_read_json(f).get("request") or {}).get("student_id") == student_id:
                found.append((f, roots.logs))
        runs = roots.logs / "generate-weekly"
        if runs.is_dir():
            for meta in runs.glob("*/run_metadata.json"):
                if _read_json(meta).get("student_id") == student_id:
                    found.append((meta.parent, roots.logs))
    for packet_id in packet_ids:
        record = roots.authoring_runs / f"{packet_id}.json"
        if record.name == f"{packet_id}.json" and "/" not in packet_id:
            found.append((record, roots.authoring_runs))
    return found


# --- the database --------------------------------------------------------------------------------


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _delete(conn, report: ErasureReport, table: str, where: str, params: tuple) -> None:
    if table in _tables(conn):
        n = conn.execute(f"DELETE FROM {table} WHERE {where}", params).rowcount
        if n:
            report.rows[table] += n


def _in(values: list[str]) -> str:
    return ",".join("?" * len(values)) or "NULL"


def family_children(conn: sqlite3.Connection, family_id: str) -> list[str]:
    """Every child id the family has: a profile, or weeks left from before profiles were required."""
    rows = conn.execute(
        "SELECT student_id FROM student_profiles WHERE family_id=? "
        "UNION SELECT student_id FROM weekly_packets WHERE family_id=? ORDER BY 1",
        (family_id, family_id),
    ).fetchall()
    return [r[0] for r in rows]


def _erase_child_rows(conn, family_id: str, student_id: str, report: ErasureReport):
    """Delete the child's rows (no commit). Returns its week ids and worksheet file paths."""
    packets = [
        r[0]
        for r in conn.execute(
            "SELECT packet_id FROM weekly_packets WHERE family_id=? AND student_id=?",
            (family_id, student_id),
        )
    ]
    plans = [
        r[0]
        for r in conn.execute(
            "SELECT plan_id FROM week_plan WHERE family_id=? AND student_id=?",
            (family_id, student_id),
        )
    ]
    paths = [
        r[0]
        for r in conn.execute(
            f"SELECT file_path FROM worksheet_artifacts WHERE packet_id IN ({_in(packets)})",
            packets,
        )
    ]
    # Jobs carry the plan id in their payload, and a failed job's error can quote the child.
    _delete(
        conn,
        report,
        "jobs",
        f"family_id=? AND (json_extract(payload_json, '$.plan_id') IN ({_in(plans)}) "
        "OR json_extract(payload_json, '$.student_id') = ?)",
        (family_id, *plans, student_id),
    )
    _delete(conn, report, "loop_event", f"plan_id IN ({_in(plans)})", tuple(plans))
    _delete(conn, report, "week_plan", "family_id=? AND student_id=?", (family_id, student_id))
    _delete(
        conn, report, "packet_feedback", "family_id=? AND student_id=?", (family_id, student_id)
    )
    _delete(conn, report, "prep_checks", f"packet_id IN ({_in(packets)})", tuple(packets))
    _delete(conn, report, "week_documents", f"packet_id IN ({_in(packets)})", tuple(packets))
    _delete(conn, report, "worksheet_artifacts", f"packet_id IN ({_in(packets)})", tuple(packets))
    _delete(conn, report, "daily_lessons", f"packet_id IN ({_in(packets)})", tuple(packets))
    _delete(conn, report, "weekly_packets", "family_id=? AND student_id=?", (family_id, student_id))
    _delete(
        conn, report, "student_profiles", "family_id=? AND student_id=?", (family_id, student_id)
    )
    if "llm_usage" in _tables(conn):
        conn.execute(
            "UPDATE llm_usage SET student_id=NULL WHERE family_id=? AND student_id=?",
            (family_id, student_id),
        )
    report.children.append(student_id)
    return packets, paths


def _erase_login_rows(conn, family_id: str, report: ErasureReport) -> None:
    users = conn.execute(
        "SELECT id, username FROM app_user WHERE family_id=?", (family_id,)
    ).fetchall()
    ids = [u[0] for u in users]
    names = [u[1] for u in users]
    _delete(conn, report, "auth_session", f"user_id IN ({_in(ids)})", tuple(ids))
    _delete(conn, report, "user_permission", f"user_id IN ({_in(ids)})", tuple(ids))
    conn.execute(f"UPDATE invite SET created_by=NULL WHERE created_by IN ({_in(ids)})", ids)
    conn.execute(f"UPDATE invite SET used_by=NULL WHERE used_by IN ({_in(ids)})", ids)
    _delete(conn, report, "auth_challenge", f"subject IN ({_in(names)})", tuple(names))
    # Lockout keys: the name, name|address, and the register:/verify: keys for an email.
    for name in names:
        _delete(
            conn,
            report,
            "login_attempt",
            "key=? OR key LIKE ? ESCAPE '\\' OR key=? OR key=?",
            (name, _like_prefix(name) + "|%", f"register:{name}", f"verify:{name}"),
        )
    _delete(conn, report, "app_user", "family_id=?", (family_id,))
    # Tables from the first tenancy design (migration 0002); empty on most installs.
    _delete(conn, report, "session", "family_id=?", (family_id,))
    legacy = [
        r[0]
        for r in conn.execute("SELECT user_id FROM parent_user WHERE family_id=?", (family_id,))
    ]
    _delete(conn, report, "auth_identity", f"user_id IN ({_in(legacy)})", tuple(legacy))
    _delete(conn, report, "parent_user", "family_id=?", (family_id,))


def _like_prefix(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, isolation_level=None, timeout=30)
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA secure_delete = ON")  # overwrite deleted rows, don't just unlink them
    return conn


def _checkpoint(conn: sqlite3.Connection) -> None:
    """Best effort: fold the write-ahead log into the database so old pages do not linger in it."""
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.Error as exc:
        logger.info("erasure: checkpoint skipped: %s", exc)


def _remove_files(files: list[tuple[Path, Path]], report: ErasureReport) -> None:
    seen: set[Path] = set()
    for path, root in files:
        key = Path(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            _remove(path, root, report)


# --- the two entry points ------------------------------------------------------------------------


def erase_child(
    db_path: str, family_id: str, student_id: str, roots: FileRoots | None = None
) -> ErasureReport | None:
    """Erase one child of one family. None when the family has no such child (nothing changes)."""
    roots = roots or FileRoots.default(db_path)
    conn = _connect(db_path)
    report = ErasureReport()
    try:
        if student_id not in family_children(conn, family_id):
            return None
        conn.execute("BEGIN IMMEDIATE")
        try:
            packets, paths = _erase_child_rows(conn, family_id, student_id, report)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        _checkpoint(conn)
    finally:
        conn.close()
    # Files go after the commit: a failed commit must not leave a profile with its weeks missing.
    _remove_files(_child_files(roots, student_id, packets, paths), report)
    return report


def erase_family(db_path: str, family_id: str, roots: FileRoots | None = None) -> ErasureReport:
    """Erase a family: every child, every login, its settings and jobs, then the family row (the
    self-host family ``fam_local`` keeps its row, emptied, so the app still starts with login off).
    Safe to repeat: a second call finds nothing and removes nothing."""
    roots = roots or FileRoots.default(db_path)
    conn = _connect(db_path)
    report = ErasureReport()
    pending: list[tuple[str, list[str], list[str]]] = []  # files are removed after the commit
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            children = family_children(conn, family_id)
            for student_id in children:
                packets, paths = _erase_child_rows(conn, family_id, student_id, report)
                pending.append((student_id, packets, paths))
            _delete(conn, report, "jobs", "family_id=?", (family_id,))
            _delete(conn, report, "week_plan", "family_id=?", (family_id,))
            _delete(conn, report, "family_settings", "family_id=?", (family_id,))
            _erase_login_rows(conn, family_id, report)
            conn.execute(
                "UPDATE llm_usage SET family_id=NULL, student_id=NULL WHERE family_id=?",
                (family_id,),
            )
            conn.execute("UPDATE audit_log SET family_id=NULL WHERE family_id=?", (family_id,))
            if family_id != DEFAULT_FAMILY:
                _delete(conn, report, "family", "family_id=?", (family_id,))
            else:
                conn.execute(
                    "UPDATE family SET name='Local family' WHERE family_id=?", (family_id,)
                )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        _checkpoint(conn)
    finally:
        conn.close()
    for student_id, packets, paths in pending:
        _remove_files(_child_files(roots, student_id, packets, paths), report)
    return report


def family_of_login(db_path: str, username: str) -> str | None:
    """The family id of a login name (case is ignored), for the command line."""
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT family_id FROM app_user WHERE lower(username)=lower(?)", (username.strip(),)
        ).fetchone()
    finally:
        conn.close()
    return row[0] if row else None
