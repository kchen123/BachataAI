-- Security: plaintext passwords must never be stored. Clears any legacy values.
-- The column itself is kept for now (backward compatibility); drop it in a later migration.
UPDATE bachata.users SET password_plain = NULL WHERE password_plain IS NOT NULL;
