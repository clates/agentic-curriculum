-- 0015 invite request reason: the short note a family writes on why they'd like to try
-- homeschooling. Required on the form from now on; rows from before this migration keep ''.
-- Shown to admins only, never mailed. A counted repeat ask replaces it with the latest note.
ALTER TABLE invite_request ADD COLUMN reason TEXT NOT NULL DEFAULT '';
