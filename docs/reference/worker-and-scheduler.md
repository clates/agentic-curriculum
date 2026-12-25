# Worker and scheduler reference

Code: `src/jobs.py` (queue), `src/worker.py`, `src/scheduler.py`, `src/job_registry.py`,
`src/job_alerts.py`, `src/job_handlers_real.py`, `src/notice_mail.py`, `src/job_handlers_stub.py`. Schema: migration
`0010_jobs.sql`. Both processes use the same SQLite file as the app and apply pending migrations at
start-up.

Tasks: [Run the worker](../how-to/run-the-worker.md), [Recover a dead job](../how-to/recover-a-dead-job.md).
Background: [The weekly loop](../explanation/the-weekly-loop.md).

## Commands

Run from `src/`. In the container, `PYTHONPATH=/app/src` is already set.

| Command | Effect |
|---|---|
| `python -m worker` | worker loop |
| `python -m worker --scheduler` | worker plus a scheduler tick, in one process. The server runs this |
| `python -m scheduler` | scheduler only |
| `python -m worker --once` | runs everything runnable now, then exits |
| `python -m worker --status` | queue depth, running jobs, dead jobs. `--json` for machine output |
| `python -m worker --retry <id>` | puts dead job `<id>` back in the queue with its attempts reset |
| `python -m loop_integration seed-demo` | creates the made-up child `demo_child` |
| `python -m loop_integration start-week <student_id> [--week YYYY-MM-DD]` | starts a week for a child. Default: next Monday |
| `python ../scripts/demo_weekly_loop.py` | simulates a whole week on a temporary database |

Several workers on one database is safe: claims take SQLite's write lock. Two schedulers is
harmless, because every tick action is idempotent.

## Settings

| Variable | Default | Meaning |
|----------|---------|---------|
| `LOOP_JOBS_ENABLED` | unset (off) | `1` turns on the scheduler and the web app's hooks. Read by both `app` and `worker`. Off, nothing is planned or queued and no model is called. The loop console works either way |
| `CURRICULUM_DB_PATH` | `<repo>/curriculum.db` | the SQLite file |
| `WORKER_LEASE_SECONDS` | 300 | lease on a claimed job, heartbeated every third of it. A killed worker's job is reclaimed this long after its last heartbeat |
| `WORKER_POLL_SECONDS` | 2 | idle poll interval |
| `WORKER_SHUTDOWN_GRACE_SECONDS` | 30 | after SIGTERM, how long the running job may finish before it is released to the queue |
| `WORKER_HANDLER_MODULES` | empty | comma-separated modules whose `@handler("kind")` calls register real handlers |
| `SCHEDULER_INTERVAL_SECONDS` | 300 | tick interval |
| `SCHEDULER_DEFAULT_TZ` | `America/New_York` | timezone for families whose `family_settings.timezone` is NULL |
| `OUTLINE_MAX_REGENERATIONS` | 2 | how many times a family can ask for fresh ideas for one week. Read by `app` |
| `LOG_LEVEL` | `INFO` | log level of the worker and the scheduler |
| `AUTHOR_MAX_RUN_USD` | 1.50 | spend cap for one authoring attempt |
| `AUTHORING_RUNS_DIR` | `authoring_runs/` beside the database | where authoring run records are written |
| `PARENT_EMAILS_TO` | empty (off) | comma-separated addresses that may get the [weekly emails](#weekly-emails). Needs `SMTP_HOST`. The link in them uses the first host in `AUTH_ALLOWED_HOSTS` |
| `ALERT_EMAIL_TO` | empty | comma-separated recipients of the dead-job email. Email is off until this and `SMTP_HOST` are set |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | none, 587 | mail relay. STARTTLS, or implicit TLS on port 465 |
| `JOB_ALERT_SALT` | empty | salt for the family hash in alerts and `--status` |

## Handlers

| Kind | Real handler | Stub |
|---|---|---|
| `outline` | `job_handlers_real` | logs and succeeds |
| `author` | `job_handlers_real` | logs and succeeds |
| `send_notice` | `job_handlers_real`, `notice_mail` | logs and succeeds. No parent is emailed |

A real handler replaces the stub for its kind. Two real handlers for one kind is a start-up error.
The worker logs `STUB` or `real` for each kind at start-up.

Contract: a handler takes a `JobContext` (`job`, `connect()`, `heartbeat()`), returns on success
and raises to be retried. It must be idempotent: a job can run twice.
`send_notice` is the exception: a worker killed mid-send can send an email twice.

## Job states

`queued` → `running` → `succeeded`, or `dead` after the last failed attempt.

| Rule | Value |
|---|---|
| Attempts | 5; author 3; notices 10 (about 3 hours) |
| Backoff | exponential with jitter, 30 s base, 1 h cap |
| Crashed worker | job reclaimed after the lease expires; costs one attempt |
| Dead job | kept, never deleted; logged at ERROR at once |
| Dead-job email | one digest at most every 15 minutes, each job listed once; a failed send is retried |

Alert line format: `job=12 kind=author family=ab12cd34 attempts=5/5 error=TimeoutError`. No child
data or error text. The family hash is `sha256(JOB_ALERT_SALT + family_id)[:8]`.

## Idempotency keys

Don't change these.

| Job | Key |
|---|---|
| Outlines | `outlines:{plan}`, with `:r{n}` appended after a regeneration |
| Authoring | `author:{plan}:{option}` |
| Notices | `reminder:{family}:{week_start}`, `nudge:…`, `lastcall:…`, `ready:{plan}` |

## Scheduler windows

Family-local time, for the school week starting Monday.

| When | What |
|---|---|
| Friday 00:00 | the coming week's plan is created for each child |
| Friday 15:00 | check-in reminder |
| Saturday 10:00 | nudge to pick. Safety net: a child with no check-in is moved on so outlines still get made |
| Sunday 08:00 | last call |
| Sunday 12:00 | pick deadline: if nobody picked, one of the three outlines is chosen at random (fixed per plan) and authored. With no outlines, the week expires |
| Sunday 20:00 | print deadline |

Notices catch up to the latest window only. Each tick also re-enqueues the outline or author job
for any plan in `outlining` or `authoring`; the shared key makes that a no-op if the job exists.

## Weekly emails

| Email | Queued from | Sent only while |
|---|---|---|
| How did this week go? | Friday 15:00 | a child is waiting for its check-in and has a written week to check in on |
| Pick next week's theme | Saturday 10:00 | a child's three ideas are waiting for a pick and the pick deadline has not passed |
| Pick a theme by noon today | Sunday 08:00 | the same |
| A week is ready to print | at the first tick after a week becomes ready, an admin's release included | the week is ready and not yet marked printed |

- One reminder covers every child in the family who is waiting. "Ready to print" is one email per
  child's week.
- An email goes to each address that is in `PARENT_EMAILS_TO` and is the confirmed email of an
  enabled account in that family. With no such address, the job succeeds and nothing is sent.
- A reminder still unsent 12 hours after it was queued is dropped. "Ready to print" is queued only
  for a week that became ready in the last 24 hours.
- The body has the children's first names and a link to "This week". The subject has no name.

## Authoring

One attempt typically takes 3 to 5 minutes and costs about $0.18 to $0.30, capped by
`AUTHOR_MAX_RUN_USD`. One written by the fallback model takes longer. An author job gets 3 attempts. Each run writes a record to
`authoring_runs/<packet_id>.json` next to the database (`/data/authoring_runs/` on the server;
override with `AUTHORING_RUNS_DIR`): status, model, cost, time, rewrites, the skills left out and
the fact audit's findings.

| Fact audit result | Saved packet status | Plan status | What the parent sees |
|---|---|---|---|
| passed, or left with warnings only | `ready` | `ready` | the week, ready to print |
| turned off, or no model could run it (and none called anything false) | `ready` | `ready` | the week, ready to print. The loop console shows "facts not checked", and a failed audit logs a worker warning |
| a wrong statement is left that holds the week | `held` | `authoring`, with `needs_attention` and the reason `fact_check` | "We’re taking a closer look at this one" |

What holds a week:

| Finding still open | Holds the week |
|---|---|
| `false` | yes, unless its confidence is low and the writer kept the text with a reason |
| `misleading`, high confidence, in text the child reads (pages, titles) or hears (guide `say` callouts, "Say:" lines in prep checks) | yes |
| something called `false` in an answer that could not be used, when no model gave a usable one | yes |
| anything else | no; it is a warning on the week's review |

A held week's print, packet and check routes answer 404 to anyone without the `admin` permission,
and feedback on it is refused for everyone. Running the author job again does not release it. No
email is sent; the worker logs a warning.

Loop console actions for a held week. Both need its `plan_id` and answer 409 when that week is not
held:

| Action | Effect | Allowed |
|---|---|---|
| `release` | packet `ready`, plan `ready` | any held week |
| `dismiss` | plan `expired`; the packet stays `held` and hidden | only when the child has a newer week |

`AUTHOR_MAX_RUN_USD` keeps 40% for the audit: planning, writing and repairs stop at 60% of it
unless `AUTHOR_AUDIT=off`.
