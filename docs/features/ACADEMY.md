# PASO Academy

Structured courses with lessons, knowledge-base links and drills. PASO grades the drills it can measure from your own videos (pose analysis plus the song's beat grid). Everything else is a self-check, recorded and shown as "self-reported", never as a measured pass.

## Use
1. Go to `/academy`, open a course and press **Enrol**. Any action also enrols you automatically.
2. Open a lesson. The first lesson is always open. Each later lesson unlocks when the previous lesson's required drills are done.
3. For each drill:
   - Practise with the rhythm trainer (`PasoAudio.Metronome`, bachata rhythm or click, at the drill's BPM).
   - Film yourself and upload the video.
   - Run **Analyze** in Studio (pose) and, for timing criteria, analyse the song in Musicality.
   - Pick the video and dancer, then **Submit video**.
4. The result lists each criterion with its measured value against the target. Missing analyses link to `/studio?open=<id>` and `/musicality?video=<id>`.
5. **Complete lesson** succeeds only when all required drills are done. Otherwise it returns the missing drills.

## Content
The content lives in `core/academy/data/*.json`. One file is one course.
- `bachata-foundations`: 5 modules and 14 lessons. Rhythm and the basic; Weight and body; Turns; Musicality; Partnering.
- `musicality-intensive`: 3 lessons.

Each lesson has objectives, an explanation, key points, mistakes (`error.*` KB keys), knowledge links and 1–2 drills. `catalog.validate(base.get)` checks every KB key; the test suite fails if any key is unknown.

### Criteria
A criterion has the form `{id, label, source, metric, op (>=, <=, between), target, unit}`.

| source | metrics | needs |
|---|---|---|
| `music` | `bpm` | song analysis |
| `timing` | `on_beat_ratio`, `steps`, `taps`, `tap_on_4_8_ratio`, `spread_ms`, `abs_median_offset_ms`, `breaks_marked`, `breaks_marked_ratio`, `score` | pose + song (`core.musicality.timing.timing_report`) |
| `turn_timing` | `turn_exit_ratio`: the share of turns whose end falls within ±150 ms of a beat | pose + song |
| `movement` | `turns`, `hip_isolation` (`summary.isolation_range.hip_x_bu`) | pose |
| `profile` | `skill.<name>`, from `core.insights.profile.skill_profile` | pose (some skills need the song) |
| `self` | none | the dancer confirms it |

Criterion statuses: `pass`, `fail`, `needs_pose`, `needs_music`, `unavailable`, `self_check`.

Attempt statuses:
- `passed`: every measurable criterion passed.
- `not_passed`: at least one measurable criterion failed.
- `incomplete`: some data is missing and nothing failed.
- A drill with only self criteria cannot be submitted as a video.

## API (owner-only; login required)
| Method | Path | Notes |
|---|---|---|
| GET | `/academy` | page |
| GET | `/api/academy/courses` | catalog plus my enrolment and % |
| GET | `/api/academy/courses/<course>` | outline plus my progress (lessons, unlock state, drill states) |
| GET | `/api/academy/courses/<course>/lessons/<lesson>` | full lesson content; 403 if locked |
| POST | `/api/academy/courses/<course>/enroll` | idempotent |
| POST | `/api/academy/lessons/<course>/<lesson>/complete` | 400 `{missing_drills}`; 403 if locked |
| POST | `/api/academy/drills/<course>/<lesson>/<drill>/attempt` | `{video_id, dancer?}`. The video must belong to the caller (admins too), otherwise 404 |
| POST | `/api/academy/drills/<course>/<lesson>/<drill>/selfcheck` | `{note?}`; recorded as `self_reported` |
| GET | `/api/academy/progress` | my enrolled courses |

## Tables (`migrations/029_create_academy.sql`; held back by the migration gate)
- `bachata.academy_enrollments`: `(user_id → users ON DELETE CASCADE, course_key)` is unique. Columns: `started_at`, `completed_at` (set when every lesson is completed), `created_at`, `updated_at`.
- `bachata.academy_progress`: an append-only log. Columns: `user_id → users` (CASCADE), `course_key`, `lesson_key`, `drill_key` (NULL for lesson rows), `status`, `video_id → videos` (ON DELETE SET NULL), `attempt_result` JSONB (the full graded result), `created_at`, `updated_at`.
  - Status values: `started`, `completed`, `passed`, `not_passed`, `incomplete`, `self_reported`.

Courses, lessons and drills are referenced by stable string keys from the JSON content, not by foreign keys. Renaming a key would orphan progress, so add new keys and don't rename. Progress is derived from the log:
- A drill is done when it has a `passed` attempt or a `self_reported` row.
- A lesson is completed when it has a `completed` row.
- Completion % is completed lessons divided by total lessons.

## Code
- `core/academy/catalog.py`: loads, indexes and validates the content.
- `core/academy/grading.py`: pure grading.
- `core/academy/progress.py`: pure drill, lesson and unlock state.
- `core/academy/service.py`: persistence.
- `backend/routers/academy.py`: the routes.
- `frontend/src/pages/Academy/`: the page.
- `tests/test_academy.py`: the tests.

## Limitations
- The measurements are estimates from 2D pose and automatic beat tracking. The thresholds are starting values chosen by hand, not calibrated on real dancers. Calibrate them with founder clips.
- The 4/8 tap criteria depend on Musicality's count phase. If the "1" is wrong, correct it in Musicality ("This beat is 1") before submitting.
- Partnering criteria need both dancers in frame, and `skill.partnering` needs two tracked dancers.
- Self-checks are honour-based. They unlock lessons but are shown distinctly ("self-reported").
- Each attempt re-runs the movement analysis for the video. Results are served from the movement cache when available.
- There is no instructor review, certificates or video lessons yet (planned).
