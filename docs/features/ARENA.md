# PASO Arena: Jack & Jill practice and competition prep

Status: built locally (founder-testing build, December 2026). Not deployed. Its table migration (`026`) is held back on boot until it is approved.

## What it does
- **J&J practice sessions** (`kind = 'jnj_practice'`). Each round is drawn at random from a seed:
  - **Music**: one of the user's songs analysed in Musicality. Songs whose source video can be played back are preferred, and songs already used in the session are avoided. If there are none, or the session uses rhythm mode, PASO uses its own procedural rhythm instead: a random tempo between 105 and 155 BPM with surprise breaks, played in the browser through `PasoAudio.Metronome` (mode `rhythm`). The break beat indexes are stored in the round.
  - **Role**: the session's preference, or a random draw.
  - **Spotlight challenge**: only challenges the music supports. For example, "hit every break" needs breaks and "footwork in the mambo" needs a mambo section. Challenges not yet used in the session are preferred.
  - **Time limit**: 1:30 for prelims (rounds 1–2) and 2:00 for finals (round 3 onward).
- **Run flow** (`/arena`):
  1. A 5-second countdown, then the music plays with a live count display and a clock.
     - Rhythm mode plays through the metronome.
     - Song mode plays the source video's soundtrack through `/media/video/<id>` in a hidden `<video>`, and the counts come from the analysis's beat grid. If the song has no playable video, the user plays it themselves.
  2. The user uploads the filmed run in Studio and links it to the round. The video must be their own.
  3. The user sets self-assessment sliders, then scores the run.
- **Practice rubric** (`core/arena/rubric.py`): five criteria, each scored 0–10. Every criterion is labelled with its source: measured, self, mixed, or partial.

  | Criterion | Weight | Formula |
  |---|---|---|
  | Timing | 25% | `10 × (0.7 × on_beat_ratio + 0.3 × clip(1 − spread_ms/120))`. Without a beat grid: consistency / 10 (labelled partial) |
  | Musicality | 25% | `timing_report.score / 10`. Without a beat grid: self-assessment |
  | Technique | 20% | Mean of the posture, smoothness, footwork and body-movement indicators / 10 |
  | Connection | 15% | Partnering indicator / 10. Without both dancers in frame: self-assessment |
  | Variety & showmanship | 15% | 0.7 × measured variety / 10 + 0.3 × self-assessed showmanship |

  - **Total**: the weighted mean of the criteria that have a score, × 10, giving 0–100.
  - **Confidence**:
    - high: at least 4 criteria measured, a beat grid, and no pose-quality flags.
    - medium: at least 2 criteria measured.
    - low: otherwise.
  - **Challenge checks**:
    - Turns and pauses are counted from detected events.
    - Steps inside the mambo use events plus the music sections.
    - Breaks marked uses `timing_report` breaks, and on-beat share uses `on_beat_ratio`.
    - Everything else is a self-check.
- **Consistency**: the mean and standard deviation per criterion and for the total across the scored rounds in a session. The page shows the steadiest and most variable criterion, plus a line chart of totals by round.
- **Competition prep** (`kind = 'competition'`): name, date, level and role. `core/arena/plan.py` builds the week-by-week plan to the date (16 weeks at most):
  - Focus themes rotate through the user's three weakest skills (`core.insights.profile.weakest`) on their most recent analysed video. Without one, the focus is timing, musicality and variety.
  - The second-to-last week is unknown music and random songs.
  - The final week is a taper, and runs to the competition day.
  - Each week has two drills from the knowledge base (`core.knowledge.base.for_skill`), 1 or 2 scheduled mock J&J rounds, and practice minutes by level.
  - Weeks can be marked done.
  - The "Mock J&J round" button draws a round in the competition session itself.

Everything is labelled a **practice estimate**, not official judging.

## Data model (`migrations/026_create_arena.sql`)
- `bachata.arena_sessions`: one row per practice session or competition.
  - Columns: id, user_id → users (cascade), kind, title, level, role, competition_name, competition_date, settings JSONB, status, created_at and updated_at.
  - `settings` holds `{mode, focus_skills, plan_done}`.
- `bachata.arena_runs`: one row per drawn round.
  - Columns: id, session_id → arena_sessions (cascade), user_id → users (cascade), round_no, video_id → videos (SET NULL), song JSONB, challenge JSONB, self_scores JSONB, rubric JSONB, total_score, notes, created_at and updated_at.
  - `challenge` also holds the role, time limit, stage, seed and draw version, so a draw can be reproduced.

Both tables are additive only. Nothing existing changes.

## API (owner only: other users and admins get 404)
| Method | Path | Notes |
|---|---|---|
| GET | `/arena` | page |
| GET/POST | `/api/arena/sessions` | create `{kind, title?, level?, role?, settings{mode}, competition_name?, competition_date?}` |
| GET/PATCH/DELETE | `/api/arena/sessions/<id>` | PATCH `{title?, status?, plan_done?[], refresh_focus?}`. DELETE removes the session's rounds as well |
| POST | `/api/arena/sessions/<id>/rounds` | draws the next round `{mode?, seed?}` (50 rounds at most) |
| PATCH | `/api/arena/runs/<id>` | `{video_id?, self_scores?, notes?}`. The video must be the caller's own |
| POST | `/api/arena/runs/<id>/score` | needs a pose analysis of the linked video. Music is optional |
| GET | `/api/arena/sessions/<id>/summary` | consistency across scored rounds |
| GET | `/api/arena/sessions/<id>/plan` | competition sessions only |

## Limitations
- Scores come from 2D pose and a single camera. Connection needs both dancers in frame, and dancer choice uses the detected role, else dancer 0.
- Song mode can only play songs analysed from one of the user's videos. Songs analysed from an uploaded file must be played by the user.
- "Closed position for a phrase", "majao body movement" and "styling accents" can't be measured yet and are self-checked.
- Plan focus uses the most recent of the user's last three videos that has a pose analysis. It does not yet use a trend across videos (see Progress).

## Tests
`tests/test_arena.py` covers:
- Draw determinism and constraints.
- Rubric formulas on synthetic movement and beat grids.
- Challenge checks, including detected turns on synthetic data.
- Plan dates.
- The full API flow, ownership 404s (for another user and for an admin), video-link ownership and validation.

The tests make no network calls.
