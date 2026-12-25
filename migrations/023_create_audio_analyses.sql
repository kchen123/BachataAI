-- Musicality: beat grid, 8-count, sections and phrasing for a song.
-- video_id is NULL when the song was analysed from a local file (audio never uploaded;
-- only the decoded, downsampled signal's analysis result is stored).
-- audio_hash lets the same audio reuse its result (cache), per user.
CREATE TABLE IF NOT EXISTS bachata.audio_analyses (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  video_id INT REFERENCES bachata.videos(id) ON DELETE CASCADE,
  source TEXT NOT NULL DEFAULT 'video',
  title TEXT,
  audio_hash TEXT NOT NULL,
  algo_version TEXT NOT NULL,
  duration_sec DOUBLE PRECISION,
  bpm DOUBLE PRECISION,
  count_offset INT NOT NULL DEFAULT 0,
  result JSONB,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audio_analyses_user_video ON bachata.audio_analyses(user_id, video_id);
CREATE INDEX IF NOT EXISTS idx_audio_analyses_hash ON bachata.audio_analyses(user_id, audio_hash);
