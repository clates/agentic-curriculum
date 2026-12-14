# Deleting a child or a family

What is removed when a parent removes a child or closes the account, and what is kept. The code is
`src/erasure.py`; `tests/test_erasure.py` fails when a new table that names a family, child, login
or email is not handled there.

## The routes

| Route | Who | What |
|---|---|---|
| `DELETE /student/{student_id}` | The child's family | Erases the child (below). 204, or 404 for a child that doesn't exist or is another family's |
| `POST /account/delete` | A signed-in parent who is not an admin | Erases the whole family and clears the session cookie |

`POST /account/delete` takes `{"password": "...", "confirm": "delete"}`.

| Status | When |
|---|---|
| 200 `{"deleted": true}` | Done |
| 401 | No session |
| 403 `wrong_password` | The password didn't match. Counts toward the sign-in lockout |
| 404 | Login is off (`AUTH_REQUIRED` unset): there is no account to close |
| 409 `admin_account` | The account has the `admin` permission. Use the command line instead |
| 422 | `confirm` is not the word `delete`, or a field is missing or extra |
| 429 `too_many_attempts` | Locked out after wrong passwords; `Retry-After` says how long |
| 503 `busy` | Too many password checks at once. Nothing was deleted |

## The command

```bash
python -m auth delete-family <username>          # shows what would go, changes nothing
python -m auth delete-family <username> --yes    # erases it
```

It erases the family the login belongs to, admins included. Run it in the app container (prefix in
[Manage accounts](../how-to/manage-accounts.md)). It exits 1 for an unknown login, without
`--yes`, or when a file could not be removed (it lists them).

## What is removed

For each child:

| Where | What |
|---|---|
| `student_profiles` | Name, interests, grades, notes |
| `weekly_packets`, `daily_lessons`, `worksheet_artifacts`, `week_documents`, `prep_checks` | Every week and its pages |
| `packet_feedback` | Check-ins |
| `week_plan`, `loop_event` | Week ideas, picks and the loop's history |
| `jobs` | Jobs for the child's weeks (a failed job's error can quote the child) |
| `artifacts/plan_<child>_<YYYY-MM-DD>/` and the files `worksheet_artifacts` names | Printable worksheets from the older plan generator |
| `logs/weekly_plan_*.json` whose request names the child | The older plan endpoint's request and response logs |
| `logs/generate-weekly/<run>/` whose `run_metadata.json` names the child | The older plan generator's prompt logs |
| `authoring_runs/<packet_id>.json` beside the database (or `AUTHORING_RUNS_DIR`) | Run records of the child's weeks, failed runs included |

For the family, on top of every child: logins (`app_user`), sessions, permissions, sign-in codes
(`auth_challenge`) and invite requests (`invite_request`) for the login's email, lockout rows keyed
by the login name or email, the time zone setting, the family's other jobs, and the family row. The
login-off family `fam_local` keeps its row so the app still starts.

Rows are deleted in one transaction with `PRAGMA secure_delete` on, so their text is overwritten in
the database file, and the write-ahead log is folded back afterwards. Files are removed after the
commit. A file is removed only when it is strictly inside the app's `artifacts/`, `logs/` or
authoring-runs folder; a symbolic link is removed, never followed. Names are matched exactly, so a
child whose id starts another child's id never takes the other's files.

## What is kept

| Where | What is kept |
|---|---|
| `llm_usage` | Token counts and cost, with the family and child ids cleared |
| `audit_log` | Admin looks at a family's data (ids only), with the family id cleared |
| `invite` | The invite the family used, with who made and used it cleared |
| `login_attempt` rows keyed by address only | Failed sign-ins by address, shared by everyone at that address |
| The Caddy access log | Addresses and paths, up to 30 days ([Read the access log](../how-to/read-the-access-log.md)) |
| Email already sent | Sign-up codes and notices, in the parent's inbox and the mail provider's logs |

## Not covered

A week being written at the moment the child is removed: saving it fails (the child's rows are
gone), but its run record (`authoring_runs/pk_<plan_id>.json`) or, from the older plan generator,
its folder under `artifacts/` can be left behind. Removing the child again finds nothing; delete
them by hand.
