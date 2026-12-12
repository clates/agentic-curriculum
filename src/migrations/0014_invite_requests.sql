-- 0014 invite requests: families who asked for an invite on the landing page.
-- Only an email and the grades they teach (optional, "K,1,2"). No child's name or other detail.
-- A row is deleted when its email confirms an account, or when an admin removes it.
-- Times are unix seconds (REAL), like invite.
CREATE TABLE invite_request (
    request_id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    grades TEXT NOT NULL DEFAULT '',
    requested_at REAL NOT NULL,
    last_requested_at REAL NOT NULL,
    times_asked INTEGER NOT NULL DEFAULT 1,
    invited_at REAL
);
