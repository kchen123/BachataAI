ALTER TABLE bachata.users ADD COLUMN IF NOT EXISTS password_plain TEXT;
-- (Removed 2026-12-07: a statement here re-wrote a default plaintext admin password on every boot.)
