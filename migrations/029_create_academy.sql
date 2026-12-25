-- PASO Academy: course content lives in code (versioned JSON); the database stores
-- each user's enrolment and lesson/drill progress. Drill attempts may link a video.
CREATE TABLE IF NOT EXISTS bachata.academy_enrollments (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  course_key TEXT NOT NULL,
  started_at TIMESTAMPTZ DEFAULT NOW(),
  completed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_academy_enrollments_user_course
  ON bachata.academy_enrollments(user_id, course_key);

CREATE TABLE IF NOT EXISTS bachata.academy_progress (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES bachata.users(id) ON DELETE CASCADE,
  course_key TEXT NOT NULL,
  lesson_key TEXT NOT NULL,
  drill_key TEXT,
  status TEXT NOT NULL,
  video_id INT REFERENCES bachata.videos(id) ON DELETE SET NULL,
  attempt_result JSONB,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_academy_progress_user ON bachata.academy_progress(user_id, course_key);
