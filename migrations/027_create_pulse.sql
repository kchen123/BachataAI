-- PASO Pulse: founder-curated Latin dance news, events, songs and performances
-- (links and original summaries only; no rehosted media), plus per-user saves.
CREATE TABLE IF NOT EXISTS bachata.pulse_items (
  id SERIAL PRIMARY KEY,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  url TEXT,
  summary TEXT,
  tags JSONB,
  bpm DOUBLE PRECISION,
  event_date DATE,
  location TEXT,
  source_name TEXT,
  status TEXT NOT NULL DEFAULT 'published',
  created_by INT REFERENCES bachata.users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_pulse_items_kind ON bachata.pulse_items(kind, status);

CREATE TABLE IF NOT EXISTS bachata.pulse_saves (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  item_id INT NOT NULL REFERENCES bachata.pulse_items(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_pulse_saves_user_item ON bachata.pulse_saves(user_id, item_id);
