# Feature build contracts (founder-testing build, Dec 2026)

Shared rules for the feature modules built on top of M0/M1. Read with `CLAUDE.md`.

## Layout per feature
| What | Where |
|---|---|
| Pure logic (unit-tested, no Flask/DB/GCS) | `core/<feature>/` |
| Repository access (generic `repo.add/get/select/update/delete` only) | `core/<feature>/service.py` |
| Flask blueprint `<feature>_bp` (registered from `FEATURE_BLUEPRINTS` in `core/app.py`) | `core/api/<feature>.py` |
| Page | `core/templates/<feature>.html` (extends `base.html`) |
| Page JS / extra CSS (only if needed) | `core/static/js/<feature>.js`, `core/static/css/<feature>.css` via `{% block head %}` |
| Migration (one file, already numbered) | `migrations/0NN_create_<feature>.sql` |
| Tests (offline, fakes only) | `tests/test_<feature>*.py` using the `test_security` fixtures |
| Doc | `docs/features/<FEATURE>.md` |

## UI (no redesign)
Reuse existing classes: `control-wrapper`, `control-tabs`/`control-tab`, `control-panel`, `admin-section(-header)`, `admin-stat-card`, `app-table`, `btn btn-sm (btn-accent)`, `admin-field`, plus the shared `px-*` and `sp-*` classes in `core/static/css/features.css`. Label every estimate with `<span class="px-estimate">estimate</span>`.

## Shared services (call these; don't reimplement)
- `core.api.movement.movement_for_video(video, aspect=None) -> (result | None, served_from_cache)`: movement analysis from stored pose, never the GPU.
- `core.musicality.service.music_for_video(repo, video) -> compact beat grid | None`
- `core.musicality.timing.timing_report(result, music)`: per-dancer step-to-beat timing.
- `core.insights.profile.skill_profile(result, dancer, timing_entry | None)`: 10 skill indicators (estimates with formulas).
- `core.insights.findings.findings(profile, timing_entry)` / `strengths(profile)`: evidence-backed improvement areas with knowledge-base drills.
- `core.knowledge.base`: `search`, `get`, `moves`, `for_skill`, `related`, `all_entries` (original PASO content, `core/knowledge/data/*.json`).
- `core.llm.gateway.get_gateway(db_usage_sink(repo))`: provider-agnostic; **offline by default** (`.available` is False), so every LLM feature must have a grounded deterministic path.
- `GET /api/studio/library`: the user's videos for pickers. Deep link into the player: `/studio?open=<video_id>&t=<sec>[&a=<sec>&b=<sec>]`.
- Browser: `PasoAudio.Metronome` (click or procedural bachata rhythm with breaks), `PasoAudio.analyseVideo/analyseFile` (`static/js/paso_audio.js`).

## Data rules
- Ownership: personal rows carry `user_id`; use `core.shared.web.owned_or_404` (404, not 403). For videos use `core.api.media._owned_video_or_404` (admins may *view*; only the owner writes).
- JSON columns: write with `core.shared.db.to_jsonb`, read with `decode_row(row, json_cols)`.
- `select` filters are equality-only in fakes; sort in Python.
- No storage URLs to the browser; no audio or video stored by these features; no fabricated content or metrics.
- Migrations 022–029 are **held back** on boot (`APPROVED_MIGRATIONS_THROUGH = 21` in `core/app.py`) until the release is approved.
