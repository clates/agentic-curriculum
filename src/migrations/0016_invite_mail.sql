-- 0016 invite mail: the emails about invite requests, kept until the mail server has taken them, so
-- a restart or a failure loses none. One row per request and kind: 'notice' tells the operator a
-- request came in, 'invite' sends the family a code. A row holds no email, note or code: the email
-- and grades are read from invite_request when it is sent, and a fresh code is made for each try.
-- next_at: when to try next or, while 'sending', when a sender that died is given up on.
-- claim: the try that owns the row, so a late answer from an older try changes nothing.
-- problem: the kind of the last failure (mailer.MailError.kind), never its text.
-- Times are unix seconds (REAL), like invite_request. Adds a table only: older code runs unchanged,
-- and its deletes from invite_request take these rows with them.
CREATE TABLE invite_mail (
    request_id TEXT NOT NULL REFERENCES invite_request(request_id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('notice', 'invite')),
    state TEXT NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued', 'sending', 'sent', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_at REAL NOT NULL,
    claim TEXT,
    problem TEXT,
    signup_url TEXT,
    created_by TEXT REFERENCES app_user(id) ON DELETE SET NULL,
    PRIMARY KEY (request_id, kind)
);
