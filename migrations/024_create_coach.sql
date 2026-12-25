-- PASO AI Coach: conversations, cached per-video reports, and an LLM usage/cost ledger.
CREATE TABLE IF NOT EXISTS bachata.coach_threads (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  video_id INT REFERENCES bachata.videos(id) ON DELETE SET NULL,
  title TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_coach_threads_user ON bachata.coach_threads(user_id);

CREATE TABLE IF NOT EXISTS bachata.coach_messages (
  id SERIAL PRIMARY KEY,
  thread_id INT NOT NULL REFERENCES bachata.coach_threads(id) ON DELETE CASCADE,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  provider TEXT,
  model TEXT,
  tokens_in INT,
  tokens_out INT,
  cost_usd NUMERIC(12, 6),
  grounding JSONB,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_coach_messages_thread ON bachata.coach_messages(thread_id);

CREATE TABLE IF NOT EXISTS bachata.coach_reports (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  video_id INT NOT NULL REFERENCES bachata.videos(id) ON DELETE CASCADE,
  cache_key TEXT NOT NULL,
  provider TEXT,
  model TEXT,
  report JSONB NOT NULL,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_coach_reports_video ON bachata.coach_reports(user_id, video_id);

-- One row per LLM call, any feature (coach, pulse digest, arena...). Offline engine calls cost 0.
CREATE TABLE IF NOT EXISTS bachata.llm_usage (
  id SERIAL PRIMARY KEY,
  user_id INT REFERENCES bachata.users(id) ON DELETE SET NULL,
  feature TEXT NOT NULL,
  provider TEXT NOT NULL,
  model TEXT,
  tokens_in INT DEFAULT 0,
  tokens_out INT DEFAULT 0,
  cached_tokens INT DEFAULT 0,
  cost_usd NUMERIC(12, 6) DEFAULT 0,
  latency_ms INT,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_llm_usage_user ON bachata.llm_usage(user_id, created_at);
