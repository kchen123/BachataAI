-- My Progress: per-video skill snapshots (from movement + musicality analysis),
-- a practice log, and personal goals.
CREATE TABLE IF NOT EXISTS bachata.progress_snapshots (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  video_id INT NOT NULL REFERENCES bachata.videos(id) ON DELETE CASCADE,
  source TEXT NOT NULL DEFAULT 'skill_profile',
  version TEXT NOT NULL,
  captured_at TIMESTAMPTZ DEFAULT NOW(),
  metrics JSONB NOT NULL,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_progress_snapshots_key
  ON bachata.progress_snapshots(user_id, video_id, source, version);

CREATE TABLE IF NOT EXISTS bachata.practice_sessions (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  practiced_on DATE NOT NULL,
  minutes INT NOT NULL DEFAULT 0,
  focus TEXT,
  notes TEXT,
  video_id INT REFERENCES bachata.videos(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_practice_sessions_user ON bachata.practice_sessions(user_id, practiced_on);

CREATE TABLE IF NOT EXISTS bachata.user_goals (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  skill_key TEXT NOT NULL,
  target REAL NOT NULL,
  deadline DATE,
  status TEXT NOT NULL DEFAULT 'active',
  note TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_user_goals_user ON bachata.user_goals(user_id);
