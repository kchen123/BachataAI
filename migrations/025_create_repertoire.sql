-- My Repertoire: a personal move library (moves from the knowledge base, or custom),
-- tagged moments in the user's own videos, and spaced-repetition review history.
CREATE TABLE IF NOT EXISTS bachata.repertoire_moves (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  move_key TEXT NOT NULL,
  name TEXT NOT NULL,
  style TEXT,
  status TEXT NOT NULL DEFAULT 'learning',
  notes TEXT,
  practice_count INT NOT NULL DEFAULT 0,
  last_practiced_at TIMESTAMPTZ,
  next_review_at TIMESTAMPTZ,
  interval_days REAL NOT NULL DEFAULT 1,
  ease REAL NOT NULL DEFAULT 2.5,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_repertoire_moves_user_key ON bachata.repertoire_moves(user_id, move_key);

CREATE TABLE IF NOT EXISTS bachata.move_instances (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  repertoire_move_id INT NOT NULL REFERENCES bachata.repertoire_moves(id) ON DELETE CASCADE,
  video_id INT NOT NULL REFERENCES bachata.videos(id) ON DELETE CASCADE,
  start_sec DOUBLE PRECISION NOT NULL,
  end_sec DOUBLE PRECISION,
  source TEXT NOT NULL DEFAULT 'manual',
  confidence REAL,
  note TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_move_instances_move ON bachata.move_instances(repertoire_move_id);
CREATE INDEX IF NOT EXISTS idx_move_instances_video ON bachata.move_instances(video_id);

CREATE TABLE IF NOT EXISTS bachata.repertoire_reviews (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  repertoire_move_id INT NOT NULL REFERENCES bachata.repertoire_moves(id) ON DELETE CASCADE,
  rating INT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_repertoire_reviews_move ON bachata.repertoire_reviews(repertoire_move_id);
