-- Studio: timeline markers and notes on a moment (or range) of a video.
-- Owned by the video's owner; removed with the video.
CREATE TABLE IF NOT EXISTS bachata.studio_markers (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  video_id INT NOT NULL REFERENCES bachata.videos(id) ON DELETE CASCADE,
  t_sec DOUBLE PRECISION NOT NULL,
  t_end_sec DOUBLE PRECISION,
  kind TEXT NOT NULL DEFAULT 'note',
  label TEXT,
  note TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_studio_markers_video ON bachata.studio_markers(video_id, user_id);
