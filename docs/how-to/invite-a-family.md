# Invite a family

This guide shows you how to let a new family create an account. Sign-up needs an invite code, and
the family must be able to receive email. The server needs `SMTP_HOST` and the other mail settings
set, or no sign-in code is sent; see the [login reference](../reference/login.md#settings).

## Answer a request from the front page

To get a mail when a new request comes in, set `ADMIN_NOTIFY_EMAIL` to your address in the server's
`.env`, then run this from `/srv/curriculum`:

```bash
docker compose --env-file .deploy.env up -d --force-recreate   # a restart does not re-read .env
```

Then open "Admin" and press "Send me a test email" on the "Invite requests" card. The card says
whether the mail server accepted it. If the card names a setting instead, add that setting the same
way.

1. Sign in as an admin. Open "Admin" in the header. "Invite requests" shows how many families are
   waiting, and each family's note on why they'd like to try homeschooling, in quotes. The mail to
   `ADMIN_NOTIFY_EMAIL` never has the note; read it here.
2. Press "Send an invite" next to the email. The code goes to them by email, with a link to the
   sign-up page. You don't see the code. If the card says the email already has an account,
   nothing was sent.
3. Wait for "Invite sent" and the date. If the card says "Not sent", fix what it names and press
   "Send it again". If it says there's no record of whether the email was sent, press "Send a new
   invite".
4. Press "Remove" for a request you won't answer.

The request disappears once that family has created its account.

## Make a code in the admin panel

1. Sign in as an admin. Open "Admin" in the header.
2. In "Invite a family", press "Make an invite code".
3. Copy the code. It is shown once, and so is its expiry date.

## Or make one on the server

From `/srv/curriculum`:

```bash
docker compose --env-file .deploy.env exec -u appuser app python -m auth invite
```

For a different lifetime, add `--days 3`.

## Send it to the family

Give them the code and the sign-in page. They choose "Create an account" and enter their name,
their email, a password twice and the code. A 6-digit code arrives by email; they enter it on the
"Check your email" step and are signed in.

## If something goes wrong

- **The email doesn't come.** Ask them to check spam, then press "Send a new code". It can be sent
  once a minute.
- **The code is rejected.** It may be used, expired or mistyped. Make a new one. Each code works
  once, even when the sign-up then stalls.
- **They closed the page before confirming.** They sign in with the email and password. That goes
  to the same code step.
- **They forgot the password.** Set a new one with
  `python -m auth set-password <email>`. See [Manage accounts](manage-accounts.md).

Code lifetimes, limits and routes: [Login reference](../reference/login.md#registration). Why it
works this way: [Why the login needs HTTPS and a proxy](../explanation/login-and-https.md).
