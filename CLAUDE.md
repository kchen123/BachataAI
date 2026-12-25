# PASO (BachataAI): Engineering Instructions

PASO is a private, pre-commercial prototype of a Latin dance intelligence platform, used only by the two founders. The priority is fast, differentiated product development **without breaking what works or exposing data**. Strategy and roadmap: `docs/DEVELOPMENT_ROADMAP.md`. Deferred launch work: `docs/PRE_LAUNCH_CHECKLIST.md`.

## Working style
- **Incremental.** Small, reviewable changes on a dedicated branch (`feature/...`, `fix/...`, `security/...`). Never commit to `master` directly; commit or push only when asked.
- **Preserve existing functionality.** Before changing a route, template or data format, find its callers. Keep URLs, DB columns and JSON shapes backward compatible; add, don't rename. Removing anything needs approval.
- **Never discard uncommitted work** (no `git checkout -- .`, `reset --hard`, `stash drop`, `clean`) unless explicitly asked.
- **No UI redesign** unless specifically requested. New features reuse existing styles and components.
- **No unnecessary architecture.** Stay on FastAPI (`backend/`) + React (`frontend/`) + Cloud Run + Cloud SQL + GCS + the GPU pose service. New services, dependencies or recurring costs need approval.
- New feature code goes in its own module (`core/<feature>.py` or `core/<feature>/`) with pure logic separated from FastAPI, DB and GCS I/O, so it can be unit-tested. HTTP routes go in `backend/routers/<feature>.py`; pages go in `frontend/src/pages/<Feature>/` and reuse the shared UI kit in `frontend/src/ui`.

## Testing
- Run `venv/Scripts/python -m pytest tests -q` before reporting work as done. Report real results, including failures.
- Every bug fix or security fix gets a regression test. New pure logic gets unit tests.
- Tests must never touch production: no production URLs or credentials in tests. Use fakes (see `tests/test_security.py`). E2E tests are opt-in through `PASO_E2E_*` env vars.
- Dev-only dependencies go in `requirements-dev.txt`, pinned.

## Data protection (non-negotiable)
- **Secrets** come only from environment or Secret Manager. Never print, log, commit or paste passwords, tokens, signed URLs or keys, including in terminal output and docs. `core/adapters/db.json` is local-only and git-ignored.
- **No plaintext passwords.** Store hashes only (`UsersAdapter.set_password`). Never return `password_hash`/`password_plain`; use `public_user()` (`backend/helpers.py`).
- **Roles change only through admin endpoints.** Every `/api/admin/*` route depends on `require_admin` (`backend/deps.py`); admin pages sit behind `<RequireAdmin>`.
- **Ownership.** Any route that reads or changes a user's video, folder or analysis must check `video["user_id"] == session user` (or admin) and return 404 otherwise. Use the helpers in `backend/ownership.py`.
- **Media is private.** Never send `storage.googleapis.com/...` URLs to the browser. Use `media_view()` (`backend/ownership.py`) / `/media/...`, which check ownership and redirect to short-lived signed URLs.
- **User videos are personal data.** Never use them to train or fine-tune models without explicit, recorded consent. Scraped third-party content (`core/one_off/ig_*`, imported creator videos) is quarantined pending legal review: don't use it in new features, and never delete it without approval.
- **Don't delete user data** (DB rows or GCS objects) outside user-initiated actions without approval.

## Database
- Schema changes are new numbered files in `migrations/` (`NNN_description.sql`). They must be **idempotent** (`IF NOT EXISTS`, guarded updates), because all migrations currently re-run on every boot. Never edit a migration's effect retroactively except to remove something unsafe.

## Production
- **No production deployments, IAM, bucket, Cloud SQL or secret changes without explicit approval.** Before asking, state: the exact commands, risks, rollback and cost.
- Production runbook: `docs/security/MINIMUM_SAFEGUARDS_RUNBOOK.md`.

## AI and cost
- Keep LLM integration **provider-agnostic** (one small client interface; model IDs in config).
- Track inference cost: log GPU seconds per video-minute and LLM tokens and cost per call. Prefer caching (content hash and config version) over recomputation; avoid always-on GPU instances.
- **Model and dataset licences** must be checked before use and recorded (Ultralytics YOLO is AGPL-3.0; permissive alternatives are being evaluated).

## Integrity
- **Never fabricate** analysis results, accuracy figures, user numbers, revenue or performance metrics. Label estimates as estimates and planned features as planned.
