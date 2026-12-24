# Login reference

Code: `src/auth/`, the gate in `src/main.py`, `frontend/proxy.ts` and `/login`. Tasks:
[Turn on the login](../how-to/turn-on-login.md), [Manage accounts](../how-to/manage-accounts.md),
[Invite a family](../how-to/invite-a-family.md).
Background: [Why the login needs HTTPS and a proxy](../explanation/login-and-https.md).

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `AUTH_REQUIRED` | unset (off) | `1` requires a session for every route outside the public list |
| `COOKIE_SECURE` | unset | `1` marks the session cookie `Secure` |
| `AUTH_ALLOWED_HOSTS` | unset | comma-separated hosts. When set, a sign-in or any change request must come from one of them, and `X-Forwarded-Host` is ignored |
| `AUTH_MAX_CONCURRENT_HASHES` | 2 | password checks that may run at once |
| `AUTH_NEW_PASSWORD` | unset | the password for `create-user` or `set-password`, in place of the prompt |
| `AUTH_BACKOFF_SCALE` | 1 | multiplies every lockout duration and the resend wait. Tests use it to shorten them |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | none, 587 | the mail relay for sign-in codes. STARTTLS, or implicit TLS on port 465. With `SMTP_HOST` unset nothing is sent |
| `SMTP_FROM` | `SMTP_USER` | the sender address of sign-in codes |
| `SIGNUP_MODE` | `invite` | `open` lets `POST /auth/register` work without an invite code. Any other value, or unset, means `invite`. Read by the backend only |
| `ADMIN_NOTIFY_EMAIL` | unset (off) | comma-separated addresses mailed when a new [invite request](#invite-requests) is stored. Needs `SMTP_HOST`. With this, `SMTP_HOST` or a sender missing, the app logs a warning when it starts with the login on, and the admin panel names the setting. Separate from `ALERT_EMAIL_TO`, which gets the [dead-job email](worker-and-scheduler.md) |
| `MAILER_OUTBOX` | unset | a file path. Every message is appended to it as one JSON line (`to`, `subject`, `body`). For development and tests |

## Commands

`python -m auth <command>`, run inside the `app` container as `appuser`.

| Command | Effect |
|---|---|
| `create-user <username>` | makes an account, already verified. Does nothing if the name exists. `--family <id>` names any existing family; the default is `fam_local` |
| `invite [--days N]` | prints a new invite code, once. Valid 14 days unless `--days` says otherwise |
| `set-password <username>` | sets the password, signs the user out everywhere, clears their lockouts |
| `disable <username>` | locks the account and signs it out |
| `enable <username>` | unlocks the account and clears its lockouts |
| `unlock <username>` | clears that user's lockouts: sign-in, and the register and verify ones for that email |
| `unlock` | clears every lockout, address locks included |
| `grant <username> <permission>` | gives the user a permission. Known permissions: `admin` |
| `revoke <username> <permission>` | takes it away |
| `list-users` | one line per user: username, family id, `enabled` or `disabled`, comma-separated permissions (`-` for none). Never prints password hashes |
| `delete-family <username> [--yes <family_id>]` | erases the user's family; without the matching `--yes` only shows what would go ([details](deleting-data.md)) |

Passwords: at least 12 characters, never accepted as a command-line argument.

## Public routes

Everything needs a session except `/health`, `/version`, sign-in, sign-out, the three
registration routes and `POST /auth/request-invite` (`auth.web.PUBLIC_PATHS`). A route-inventory
test fails if a new route is left public.

The public pages are `/` (the front page), `/login`, `/signup`, `/privacy`, `/terms` and the files
under `/sample-week/` (`PUBLIC_PAGES` in `frontend/lib/auth.ts`). With a session, `/` goes to
`/week`. With the login off, `/` goes to `/week` for everyone.

## Older screens

With the login on, the frontend sends three older desktop screens to the parent screen that replaces
each one (`OLD_SCREENS` in `frontend/proxy.ts`). The path and anything under it match; the query
string is dropped.

| Old screen | Goes to |
|---|---|
| `/dashboard` | `/week` |
| `/plans` | `/week` |
| `/students` | `/children` |

`/progress` (the progress map) still opens, with the parent screens' navigation. With the login off
(a self-hosted server for one family) all four older screens open, with the older menu.

## Registration

On the sign-in page, "Create an account" asks for "Your name", an email, a password twice and an
invite code (`/signup` opens that step directly). The invite code is sent only when filled in, and
the backend decides whether it is needed. Then "Check your email" asks for the 6-digit code.
"Wrong email?" there says that a different email needs a new invite code, and links back to sign-in.

| Route | Body | Answer |
|---|---|---|
| `POST /auth/register` | `email`, `password`, `family_name`, `invite_code` (ignored, and may be left out, with `SIGNUP_MODE=open`) | 202 `{"status": "check_email"}`. 400 for a bad email, name or password, or `invalid_invite` |
| `POST /auth/verify` | `email`, `code`, `password` | the session cookie and `user` on success. 400 `invalid_code` otherwise |
| `POST /auth/resend` | `email` | 202 `{"status": "check_email"}`, unless the address is held (429) |
| `POST /auth/request-invite` | `email`, `reason` (why the family would like to try homeschooling; required), `grades` (optional list of `K` and `1` to `8`), `website` (must be empty) | 202 `{"status": "received"}`. 400 for a bad email or grade, or a `reason` that is blank or over 500 characters once trimmed. 422 for more than 9 grades or a `reason` over 2000 characters as sent |

429 `too_many_attempts` and 503 `busy` can answer any of them, with `retry_after` in seconds.
Sign-in to an unverified account with the right password answers 403 `email_not_verified` and
mails a fresh code if the last one is over a minute old. Registering again with a pending email
always issues a new code (and replaces that account's password and family name).

### Invite codes

| Property | Value |
|---|---|
| Length and characters | 10, from `ABCDEFGHJKMNPQRSTVWXYZ23456789` (no `0 O 1 I L U`) |
| Stored | as a hash. The plain code is shown once |
| Valid for | 14 days by default |
| Uses | one |
| Made by | `python -m auth invite`, or the "Invite a family" card in the admin panel |

Every accepted registration uses up its invite, including one for an email that already has an
account (nothing is created and no mail is sent). With `SIGNUP_MODE=open` no invite is needed or
used, and every registration counts against the address's sign-in limit, like a resend.

### Invite requests

Stored in the `invite_request` table (migrations 0014 and 0015).

| Property | Value |
|---|---|
| Kept | the email, the grades, the reason, when it was first and last asked, how many times, when an invite was sent |
| Reason | required. Control characters and runs of whitespace become one space, and the ends are trimmed; then 1 to 500 characters. Requests stored before migration 0015 have an empty reason |
| Answer | the same body and status whether the email is new, asked before or has an account. The answer is sent before the email is looked at; the request is stored afterwards |
| Email with an account | nothing is stored |
| Asked again | counts again, replaces the reason with the new one, and replaces the grades if any are given, only when the last counted ask is over an hour old. Otherwise nothing changes |
| Per address | every request counts against the address's sign-in limit (20 in 10 minutes holds it for 10 minutes), whatever the email |
| `website` filled in | answered 202 and dropped |
| Waiting cap | past 5000 requests not yet sent an invite, new ones are dropped. The answer is the same, and the drop is logged |
| Mail to the family | none until an admin sends the invite |
| Mail to the operator | one to `ADMIN_NOTIFY_EMAIL` for each request stored for the first time, with the grades, never the email or the reason. At most 10 accepted by the mail server in any 24 hours; the tenth says it is the last, and later ones are dropped. A notice that isn't sent uses none of the 10. With a setting missing, none are queued |
| Waiting requests | listed in the admin panel's "Invite requests" card |
| Sending | queues an email with a 14-day invite code and a link to `/signup`. The code is never in an answer. See [Invite emails](#invite-emails) |
| Removed | when its email verifies an account, or when an admin removes it |

### Invite emails

The notice to the operator and the invite to the family are rows in the `invite_mail` table
(migration 0016), one per request and kind, sent by a thread in the app (`src/auth/invite_mail.py`).
The worker is not involved.

| Property | Value |
|---|---|
| Kept in the row | the request id, the kind, the state, the number of tries, when to try next, the kind of the last failure, the sign-up link and the admin's user id. Never an email, a note or a code |
| Restart | a queued email is sent when the app is back. One that was being sent is tried again 3 minutes after that try began, so a family can get two emails; the invite says to use the newest code |
| Tries | 4, with waits of 1, 5 and 30 minutes. With a mail setting missing, 1 |
| Code | made fresh for each try, and stored as a hash only once the mail server has accepted the email. A code from a failed try never works |
| Sent again | a full set of tries. Codes from earlier invites that were sent keep working until they expire |
| Request removed | its emails are not sent. A code in an email being sent at that moment does not work |

A request's `mail` value:

| `mail` | Meaning | The card shows |
|---|---|---|
| `none` | no invite asked for | "Send an invite" |
| `sending` | queued, or being sent for the first time | "Sending…" |
| `retrying` | failed, and will be tried again | "Not sent yet", the reason and "Try again now" |
| `failed` | every try failed | "Not sent", the reason and "Send it again" |
| `sent` | the mail server accepted the email | "Invite sent" with the date |
| `unknown` | made before migration 0016, when sending was not recorded | "Invite made" with the date, and that there is no record of the email |

`problem` is the reason, or null: `setting`, `connect`, `login`, `sender`, `recipient` or `other`.
An accepted email can still bounce later; the app does not see that.

### Sign-in codes

| Property | Value |
|---|---|
| Format | 6 digits, mailed from `SMTP_FROM` |
| Valid for | 15 minutes |
| Tries | 5 per code. A new code replaces the old one. A try with the wrong password uses none (the lockout still counts it) |
| To verify | the email, the code and the account's password |
| Resend | at most once a minute per email, for an account that is still unverified |
| Codes per account | at most 10 in any 24 hours, from register, resend and sign-in together. Past that the answer is the same and nothing is sent |
| Resend per address | every resend counts against the address's sign-in limit (20 in 10 minutes holds it for 10 minutes), whatever the email |
| Lockouts | wrong registers and verifies count per email and per address, like sign-in tries |
| Email | lower-cased and trimmed, at most 64 characters, letters, digits and `. _ % + -` before the `@`, and dot-separated letters, digits and `-` after it. It is the username |
| Name (`family_name`) | 1 to 80 characters. The form labels it "Your name"; it is stored as the family's name |

Register and resend answer the same whether or not the email has an account. Accounts made with
`create-user` are verified when they are made.

### Limits

- Someone who sends many wrong codes for a pending email can lock out its verification, as with
  sign-in usernames.
- A sign-in code still being mailed when the server stops is lost without a message. The user can ask for a new code.
- There is no password reset. The operator runs `set-password`.
- Accounts that never verify are not cleaned up.

## Sessions

- Lifetime: 30 days, sliding from the last visit.
- Cookie: `HttpOnly`, `SameSite=Lax`, and `Secure` over HTTPS.
- Storage: a hash of the cookie value only.
- Passwords: scrypt.

## Lockouts

- After 3 wrong tries from one address for one username, each further wrong try locks that
  address-and-username pair for 15 s, then 30 s, 60 s and so on, doubling up to 1 hour.
- Wrong tries from one address never hold back a different address.
- Guessing from many addresses can make other visitors wait a few minutes at most.
- An address that signed in successfully in the last 30 days is exempt from the
  many-usernames-from-one-address limit and the many-addresses limit.
- Someone on the same public address can still lock that one pair by guessing.
- The address used is the rightmost `X-Forwarded-For` entry: the one your proxy wrote.

## Load limits

At most 2 password checks run at once. An extra sign-in waits up to 3 seconds, and at most 4 may
wait. After that, the reply is "Busy right now" and no wrong try is counted.

## Families

- Every account belongs to one family and sees only that family's children, packets, weeks, plans
  and jobs. The exception is an admin in the loop console, which shows every family's children,
  plans and jobs (see [The loop console and the audit log](#the-loop-console-and-the-audit-log)).
- Another family's record answers 404 with the same body as a missing record, never 403.
- With login off, every request acts for `fam_local`.
- With login on, new child ids are server-generated: `stu_` plus 10 characters. The add-child form
  has no ID field.

## Permissions

Stored in the `user_permission` table. The only permission is `admin`.

| Where | Behaviour |
|---|---|
| Check | read on every request, so a revoke applies on the next request |
| Login off | the operator counts as admin |
| `GET /auth/me` | returns `permissions`, a sorted list |
| `/admin` | page with a "Loop console" card linking to `/loop`. Non-admins are sent home |
| `/loop` | admin only. Non-admins are sent home |
| `/loop-admin/*` | admin only. Everyone else gets 404 |
| `/admin-api/invites` | admin only. `POST` makes an invite and returns `code` and `expires_at` |
| `/admin-api/invite-requests` | admin only. `GET` returns `mode` (the sign-up mode) and `requests`, waiting ones first; each has `id`, `email`, `grades`, `reason`, `requested_at`, `last_requested_at`, `times_asked`, `invited_at` (when the last invite was accepted by the mail server), `mail` and `problem` ([Invite emails](#invite-emails)). `notices` has `missing` (settings to add before notices are sent) and `unsent` (notices that failed, for families not yet sent an invite); `mail_missing` lists the settings to add before invites are sent. `POST …/{id}/invite` queues the email and returns `email`, or 409 `has_account` (nothing made or mailed) when the email already has an account. `DELETE …/{id}` removes the request. 404 for an unknown id |
| `/admin-api/test-email` | admin only. `POST` mails `ADMIN_NOTIFY_EMAIL` at once and returns `accepted`, `problem` and `to`. 409 `notices_off` with a setting missing. 429 `too_many` past 5 in 10 minutes, all admins together |
| Header | the "Admin" link shows only for admins |

## The loop console and the audit log

The console lists every family, the admin's own first. For another family's data:

- Each request that shows or changes another family's child, plan or job writes one `audit_log`
  row: the family id, the admin's user id, the action (`console.view`, `console.retry` or another
  `console.<action>`) and the child or job id. Once the child or job is found, the row is
  written whatever the answer, including a 404 for a week or a 409 for an action the week's state
  doesn't allow. An unknown action name writes none.
- Loading the overview writes a `console.overview` row with the number of other families, at most
  once per admin per 10 minutes.
- Rows hold ids and the action only, never names or content. The `console.overview` row also
  holds `{"families": N}`.
- A job's error shows only its exception type.

The invite-request routes write `audit_log` rows with no family id: `invite_requests.list` with
`{"requests": N}` (at most once per admin per 10 minutes, and only when there are requests),
`invite_requests.invite` and `invite_requests.remove` with the request id, and
`invite_requests.test_email`. Never the email. Each notice the mail server accepts writes an
`invite_requests.notify` row with the time only.

Looks at the admin's own family are not logged. The demo child is always the admin's own.
