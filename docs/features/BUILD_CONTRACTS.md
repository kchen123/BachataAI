# Feature build contracts (founder-testing build, Dec 2026)

Shared rules for the feature modules built on top of M0/M1. Read with `CLAUDE.md`.

## Layout per feature
| What | Where |
|---|---|
| Pure logic (unit-tested, no FastAPI/DB/GCS) | `core/<feature>/` |
| Repository access (generic `repo.add/get/select/update/delete` only) | `core/<feature>/service.py` |
| FastAPI router `router` (included from the feature loop in `backend/main.py`) | `backend/routers/<feature>.py` |
| Page (route in `frontend/src/main.tsx`, sidebar entry in `frontend/src/layout/AppShell.tsx`) | `frontend/src/pages/<Feature>/index.tsx` (+ `api.ts`, `<feature>.css` using the design tokens) |
| Migration (one file, already numbered) | `migrations/0NN_create_<feature>.sql` |
| Tests (offline, fakes only) | `tests/test_<feature>*.py` using the `test_security` fixtures |
| Doc | `docs/features/<FEATURE>.md` |

## UI (no redesign)
Compose the shared UI kit (`frontend/src/ui`: `Button`, `Card`, `Tabs`, `Segmented`, `Stat`, `Badge`, `Modal`, `ConfirmDialog`, `toast`, ...) and the design tokens in `frontend/src/styles`; page tabs go in the top bar with `<TopbarSlot>`. Shared feature-page styles live in `frontend/src/pages/Pulse/feature.css`. Label every estimate with a `Badge` reading "estimate".

## Shared services (call these; don't reimplement)
- `backend.routers.movement.movement_for_video(video, aspect=None) -> (result | None, served_from_cache)`: movement analysis from stored pose, never the GPU.
- `core.musicality.service.music_for_video(repo, video) -> compact beat grid | None`
- `core.musicality.timing.timing_report(result, music)`: per-dancer step-to-beat timing.
- `core.insights.profile.skill_profile(result, dancer, timing_entry | None)`: 10 skill indicators (estimates with formulas).
- `core.insights.findings.findings(profile, timing_entry)` / `strengths(profile)`: evidence-backed improvement areas with knowledge-base drills.
- `core.knowledge.base`: `search`, `get`, `moves`, `for_skill`, `related`, `all_entries` (original PASO content, `core/knowledge/data/*.json`).
- `core.llm.gateway.get_gateway(db_usage_sink(repo))`: provider-agnostic; **offline by default** (`.available` is False), so every LLM feature must have a grounded deterministic path.
- `GET /api/studio/library`: the user's videos for pickers. Deep link into the player: `/studio?open=<video_id>&t=<sec>[&a=<sec>&b=<sec>]`.
- Browser: `Metronome` (click or procedural bachata rhythm with breaks), `analyseVideo` / `analyseFile` from `frontend/src/lib/pasoAudio.ts`.

## Data rules
- Ownership: personal rows carry `user_id`; use `backend.ownership.owned_or_404` (404, not 403). For videos use `backend.ownership.owned_video_or_404` (admins may *view*; only the owner writes). Get the user with the `backend.ownership.current_user` dependency.
- JSON columns: write with `core.shared.db.to_jsonb`, read with `decode_row(row, json_cols)`.
- `select` filters are equality-only in fakes; sort in Python.
- No storage URLs to the browser; no audio or video stored by these features; no fabricated content or metrics.
- New migrations are **held back** on boot until a release approves them (`APPROVED_MIGRATIONS_THROUGH` in `core/startup.py`, currently 29).
