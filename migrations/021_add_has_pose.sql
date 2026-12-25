-- has_pose is used throughout the app but was never created by a migration.
-- No-op on databases that already have it.
ALTER TABLE bachata.videos ADD COLUMN IF NOT EXISTS has_pose BOOLEAN DEFAULT FALSE;
