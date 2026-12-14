# Deleting a child or a family

What is removed when a parent removes a child or closes the account, and what is kept. The code is
`src/erasure.py`; `tests/test_erasure.py` fails when a new table that holds a family or child id is
not handled there.

## The routes

| Route | Who | What |
|---|---|---|
| `DELETE /student/{student_id}` | The child's family | Erases the child (below). 204, or 404 for a child that doesn't exist or is another family's |
| `POST /account/delete` | A signed-in parent who is not an admin | Erases the whole family and clears the session cookie |

`POST /account/delete` takes `{"password": "...", "confirm": "delete"}`.

| Status | When |
|---|---|
| 200 `{"deleted": true, "children": n, "rows": {...}, "files_removed": n, "files_left": n}` | Done |
| 403 `wrong_password` | The password didn't match. Counts toward the sign-in lockout |
| 409 `admin_account` | The account has the `admin` permission. Use the command line instead |
| 422 | `confirm` is not the word `delete`, or a field is missing or extra |
| 429 `too_many_attempts` | Locked out after wrong passwords; `Retry-After` says how long |
| 404 | Login is off (`AUTH_REQUIRED` unset): there is no account to close |
| 401 | No session |

## The command

```bash
python -m auth delete-family <username>          # shows what would go, changes nothing
python -m auth delete-family <username> --yes    # erases it
```

It erases the family the login belongs to, admins included. Run it in the app container (prefix in
[Manage accounts](../how-to/manage-accounts.md)). It exits 1 if any file could not be removed and
lists them.

## What is removed

For each child:

| Where | What |
|---|---|
| `student_profiles` | Name, interests, grades, notes |
| `weekly_packets`, `daily_lessons`, `worksheet_artifacts`, `week_documents`, `prep_checks` | Every week and its pages |
| `packet_feedback` | Check-ins |
| `week_plan`, `loop_event` | Week ideas, picks and the loop's history |
| `jobs` | Queued, failed and finished jobs for the child's weeks (a failed job's error can quote the child) |
| `artifacts/plan_<child>_<week>/` | Printable worksheets from the older plan generator |
| `logs/weekly_plan_<child>_*.json` | The older plan endpoint's request and response logs |
| `logs/generate-weekly/<run>/` | The older plan generator's prompt logs, when `run_metadata.json` names the child |
| `<db folder>/authoring_runs/<week>.json` | Run records of the child's weeks (or `AUTHORING_RUNS_DIR`) |

For the family, on top of every child: logins (`app_user`), sessions, permissions, sign-in codes
sent to the login's email, lockout rows keyed by the login name, the time zone setting, the
family's remaining jobs, and the family row. The self-host family `fam_local` keeps its row so the
app still starts with login off.

Files are matched exactly (`plan_<id>_<YYYY-MM-DD>`; logs are opened and their child id compared),
so a child whose id starts another child's id never takes the other's files. A file outside the
app's `artifacts/` and `logs/` folders is never touched; a symbolic link is removed, never
followed.

Deleted rows are overwritten in the database file (`PRAGMA secure_delete`) and the write-ahead log
is folded back afterwards.

## What is kept, and why

| Where | What is kept | Why |
|---|---|---|
| `llm_usage` | Token counts and cost, with the family and child ids cleared | The monthly spend still adds up. The rows never held text |
| `audit_log` | Admin looks at a family's data, ids only, with the family id cleared | The security record of who looked |
| `invite` | The invite the family used, with who made and used it cleared | One-time codes are kept so they can't be reused |
| `login_attempt` rows keyed by address only | Failed sign-ins by address | Shared by everyone who signs in from that address |
| The Caddy access log | Addresses and paths, up to 30 days | Rolls off on its own ([Read the access log](../how-to/read-the-access-log.md)) |
| Database backups | A full copy as it was that night | Each backup is deleted when it expires |

## Not covered

- A week the worker is writing at the moment the child is removed: saving it fails (the child's
  row is gone and the database refuses it), but the older plan generator writes its worksheet
  files before the database, so a run in flight can leave a folder under `artifacts/`. Removing
  the child again does nothing (the child is already gone); delete the folder by hand.
- Email the app already sent (sign-up codes) stays in the parent's inbox and in the mail
  provider's logs.
- Push notifications already sent by the older trio generator (`src/ntfy.py`), which can carry a
  child's first name.
