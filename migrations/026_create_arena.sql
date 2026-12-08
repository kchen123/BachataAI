-- PASO Arena: Jack & Jill practice sessions and competition preparation.
-- A run may link one of the user's videos; deleting the video keeps the run (video_id → NULL).
CREATE TABLE IF NOT EXISTS bachata.arena_sessions (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL DEFAULT 'jnj_practice',
  title TEXT NOT NULL,
  level TEXT,
  role TEXT,
  competition_name TEXT,
  competition_date DATE,
  settings JSONB,
  status TEXT NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_arena_sessions_user ON bachata.arena_sessions(user_id);

CREATE TABLE IF NOT EXISTS bachata.arena_runs (
  id SERIAL PRIMARY KEY,
  session_id INT NOT NULL REFERENCES bachata.arena_sessions(id) ON DELETE CASCADE,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  round_no INT NOT NULL DEFAULT 1,
  video_id INT REFERENCES bachata.videos(id) ON DELETE SET NULL,
  song JSONB,
  challenge JSONB,
  self_scores JSONB,
  rubric JSONB,
  total_score REAL,
  notes TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_arena_runs_session ON bachata.arena_runs(session_id);
