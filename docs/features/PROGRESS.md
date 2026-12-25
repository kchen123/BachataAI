# My Progress

Skill trends over time from the user's own analysed videos, plus a practice log and goals. All scores are **estimates** from 2D video with stated formulas (`core/insights/profile.py`, version `paso.skills.v1`). They are meant for comparing yourself over time, not as absolute grades.

## Code
| File | Role |
|---|---|
| `core/progress/trends.py` | Pure maths: `series`, `trend` (first, latest, best, change, least-squares slope per 30 days, direction), `practice_stats` (12-week heatmap aligned to Monday, streak, 8 weekly totals), `goal_progress` |
| `core/progress/service.py` | Snapshots (`capture_for_video`, `sync_user`, `points`, `set_dancer`), practice and goal validation and queries |
| `backend/routers/progress.py` | Blueprint `progress_bp` (owner-only) |
| `frontend/src/pages/Progress/` | Tabs: Overview (tiles, latest profile bars with formula tooltips, canvas trend chart, skills table), Practice log (heatmap, form, history), Goals, Videos (choose which dancer is you) |

## Snapshots
`capture_for_video(repo, video)`:
- runs `core.api.movement.movement_for_video` (cached pose analysis), then `core.musicality.service.music_for_video`;
- when a song analysis exists, also runs `timing_report`;
- stores `skill_profile` for every dancer.

Snapshots are upserted by (user, video, source=`skill_profile`, version). A snapshot is recomputed only when it is missing, when the profile version changes, or when a song analysis has appeared since the last capture, which adds the timing score.

`POST /api/progress/sync` captures snapshots for the user's `has_pose` videos only:
- at most 30 per call; `remaining` reports how many are still pending;
- videos that are already up to date are skipped;
- one failing video doesn't stop the batch (`failed: [{video_id, error}]`).

**Which dancer is you**:
- an explicit choice per video, stored as `metrics.dancer` and `metrics.dancer_set` (`PATCH /api/progress/videos/<id>`); it survives recaptures;
- without a choice, the `?role=lead|follow` preference (kept in browser localStorage) picks the dancer with that detected role;
- otherwise dancer 1.

No user-table columns are added.

## API (all owner-only; other users' rows return 404)
| Method | Path |
|---|---|
| GET | `/progress` |
| POST | `/api/progress/sync` |
| GET | `/api/progress/overview?role=` |
| GET | `/api/progress/skills/<skill>?role=` |
| GET | `/api/progress/videos?role=` |
| PATCH | `/api/progress/videos/<video_id>` with body `{dancer}` |
| GET/POST | `/api/progress/practice`. POST body: `{practiced_on?, minutes 1–600, focus?, notes?, video_id?}`. The video must be the user's own |
| DELETE | `/api/progress/practice/<id>` |
| GET/POST | `/api/progress/goals`. POST body: `{skill_key, target 1–100, deadline?, note?}`, max 50 goals |
| PATCH/DELETE | `/api/progress/goals/<id>`. PATCH may change target, deadline, status (active, achieved, dropped) and note; the skill is fixed |

**Goal progress** is `(latest − baseline) / (target − baseline)`, where the baseline is the last score on or before the goal was created (or the first score). It is 100% once the target is reached. The computed status is `achieved` when the latest score reaches the target and `overdue` when the deadline has passed.

## Data (migration 028, held back by the migration gate)
- `bachata.progress_snapshots`:
  - user_id → users (CASCADE), video_id → videos (CASCADE)
  - source, version, captured_at, metrics (JSONB)
  - unique index on (user_id, video_id, source, version)
- `bachata.practice_sessions`:
  - user_id → users (CASCADE)
  - practiced_on, minutes, focus, notes
  - video_id → videos (SET NULL)
- `bachata.user_goals`:
  - user_id → users (CASCADE)
  - skill_key, target, deadline, status, note

Every table has created_at and updated_at.

## Limitations
- Trends need 2 or more videos on different dates, so a slope is shown from the second analysed day.
- The time axis uses the video's upload date (`created_at`), not the day it was filmed.
- Sync runs synchronously: up to 30 pose analyses per request, each possibly several seconds when the movement cache is cold.
- Snapshots from older profile versions stay in the table but are not shown; re-sync to recompute.
