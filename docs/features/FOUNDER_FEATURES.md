# Founder-testing build: features, data model and release approvals (Dec 2026)

Status: built and tested locally on branch `feature/m1-movement-intelligence`. **Not committed, not deployed; no migration has run against any real database.**
Tests: `venv/Scripts/python -m pytest tests -q` gives 366 passed, 15 skipped (the skipped tests are opt-in E2E).

## Features
| # | Feature | Page | Doc |
|---|---|---|---|
| 1 | Studio Pro player (frame step, speeds, A–B loop, mirror, count overlay, metronome, markers, Tag move, Ask Coach, Compare with ghost overlay and beat alignment) | `/studio`, `/studio/compare` | this file |
| 2 | Musicality (in-browser audio decode → tempo, beats, 8-count, breaks, sections; dancer timing report; rhythm trainer) | `/musicality` | this file |
| 3 | AI Coach and knowledge base (88 original entries; grounded offline coach; optional LLM) | `/coach` | `COACH.md` |
| 4 | My Repertoire (library, spaced repetition, tagging, suggestions, find variations) | `/repertoire` | `REPERTOIRE.md` |
| 5 | Arena (Jack & Jill rounds, practice rubric, competition plan) | `/arena` | `ARENA.md` |
| 6 | Pulse (founder-curated feed, saves, "your scene", digest) | `/pulse` | `PULSE.md` |
| 7 | My Progress (skill snapshots, trends, practice log, goals) | `/progress` | `PROGRESS.md` |
| 8 | Academy (Bachata Foundations + Musicality Intensive, graded drills) | `/academy` | `ACADEMY.md` |

Shared layers: `core/knowledge` (knowledge base and search), `core/insights` (skill profile and findings), `core/llm` (provider-agnostic gateway, offline by default, logs cost), `core/musicality/service.music_for_video`, `core/api/movement.movement_for_video`. Contracts: `BUILD_CONTRACTS.md`.

All scores are **estimates** from 2D video with stated formulas. They have not been calibrated against instructor ratings, and every page labels them as estimates.

## Data model (migrations 022–029, all new tables, additive only)
Every table has `id`, `created_at` and `updated_at`. Existing tables and columns are untouched.

```
users ─┬─< studio_markers >── videos                      (022)
       ├─< audio_analyses >──(video, nullable)             (023)  result JSON only, never audio
       ├─< coach_threads ─< coach_messages                 (024)
       ├─< coach_reports >── videos      llm_usage >── users (SET NULL)
       ├─< repertoire_moves ─< move_instances >── videos   (025)
       │                    └─< repertoire_reviews
       ├─< arena_sessions ─< arena_runs >── videos (SET NULL)  (026)
       ├─< pulse_saves >── pulse_items (created_by → users)    (027)
       ├─< progress_snapshots >── videos; practice_sessions; user_goals (028)
       └─< academy_enrollments; academy_progress >── videos (SET NULL) (029)
```

Deleting a video cascades to its markers, audio analyses, reports, move instances and snapshots. Runs, practice entries and academy attempts keep the row and set `video_id` to null.

**Migration gate:** `core/app.py` sets `APPROVED_MIGRATIONS_THROUGH = 21`, so 022–029 are held back on every boot, printed as "held back". The override is env `PASO_APPLY_MIGRATIONS_THROUGH=29`. Reason: local `core/adapters/db.json` points at the **production** Cloud SQL instance, so an ungated `dev.bat` would migrate production.

## Try it without the cloud
`venv/Scripts/python scripts/offline_lab.py` serves http://127.0.0.1:5057 (local-only, in-memory DB, synthetic couple video ×2 and a synthetic 130 BPM song). Every page and the main API flows were smoke-tested there on 2026-12-08.

## Approvals needed before release
1. **Production migrations 022–029** (Cloud SQL): raise `APPROVED_MIGRATIONS_THROUGH` to 29 or set the env var for the deploy. All are `IF NOT EXISTS` and additive. Rollback: set it back to 21 and redeploy; the tables can stay because they are unused. Cost: negligible.
2. **Deploy** (Cloud Run) after the M0 GCP permissions are complete.
3. **Optional: Claude for Coach and the Pulse digest.** This is a new paid service and a new dependency (`anthropic`, to be pinned). It is enabled with `PASO_LLM_PROVIDER=anthropic` plus `ANTHROPIC_API_KEY` from Secret Manager. Without it, everything runs on the grounded offline engine. Token use and cost per call are logged to `llm_usage`.

## Separate security fix (commit separately)
`find-similar` and `compute-features` lacked ownership checks, so a user could search other users' videos. They are now owner-scoped, admins keep cross-library search, and `tests/test_find_similar_scope.py` covers it.

## Known limitations (summary)
- Thresholds and weights are hand-set starting values; tune them on founder clips.
- Audio analysis runs in the browser; songs analysed from a local file can't be played back by Arena.
- Taps-on-4/8 and phrase-based checks depend on the detected "1"; correct it in Musicality if it is wrong.
- Partnering metrics need both dancers in frame.
- The JS UIs were checked for page load and API flows, but not clicked through end to end in a browser (no Node or headless browser in this environment).
