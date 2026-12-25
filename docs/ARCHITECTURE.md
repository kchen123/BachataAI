# PASO: Architecture

**Status:** proposed target architecture. It supersedes `core/docs/ARCHITECTURE.md`, which describes a domain layer and SQL loader that were never built.
**Design goals:** keep everything that works today; let modules be developed independently; avoid infrastructure the team can't operate.

---

## 1. Current architecture (as built)

```
 Browser (Jinja pages + inline JS, Three.js)
   │  session cookie
   ▼
 Cloud Run: bachataai (Flask, 2 gunicorn workers)
   ├── auth / videos / analysis / admin / poc blueprints
   ├── adapters → Cloud SQL (Postgres, schema "bachata")
   ├── storage  → GCS bucket "bachataai-videos" (public URLs)
   └── thread ──HTTP (OIDC)──▶ Cloud Run: bachataai-pose (FastAPI, YOLO26x, 1×L4, max 1 instance)
                                   ├── reads video from GCS
                                   ├── writes progress/{id}.json, poses/{id}.json
                                   └── checks cancel/{id}
 Browser ◀─ polls /progress (Flask reads GCS) ─▶ /pose-data (Flask streams JSON from GCS)
```

**What's right about it:** browser-to-GCS uploads; a stateless GPU worker; GCS as the source of truth for job state; a simple adapter layer.
**What needs to change:** security boundaries, job dispatch, GPU concurrency, artefact formats, module boundaries, and the absence of environments and CI. `CURRENT_STATE.md` has the details.

---

## 2. Architectural decision: a modular monolith plus specialised workers

| Option | Verdict |
|---|---|
| Microservice per module (Studio, Coach, Arena…) | ❌ Too much operational overhead for a small team, with no scaling benefit, because the modules share users, media and entitlements |
| **Modular monolith** (one Flask app with strict internal module boundaries) **plus separate workers only where hardware or runtime differs** | ✅ **Chosen.** One deploy, one database, independent development through package boundaries, and workers scaled separately |
| Full rewrite (Next.js, FastAPI, etc.) | ❌ Destroys working functionality; no dancer value |

**Workers** exist only where the compute profile differs from the web app:
- `pose-worker` (GPU): the existing `pose-service`, extended.
- `audio-worker` (CPU, optionally GPU later): beat tracking and song analysis.
- The LLM is an external API, called from the monolith through an AI gateway module. It needs no worker.

**Infrastructure deliberately not adopted:** Kubernetes, Kafka or Pub/Sub event buses, a separate vector database, Redis (until proven necessary), GraphQL, or a SPA framework rewrite. Every new piece of infrastructure must remove more operational risk than it adds.

---

## 3. Target topology

```
                       ┌───────────────────────────────────────────────┐
 Browser / PWA  ──────▶│ Cloud Run: paso-web (Flask modular monolith)  │
   │ signed URLs       │  platform/  identity · billing · entitlements │
   │                   │             media · jobs · ai_gateway · audit │
   │                   │  modules/   studio · musicality · coach ·     │
   │                   │             repertoire · academy · arena ·    │
   │                   │             pulse · discover · connect        │
   │                   └───┬───────────────┬───────────────┬───────────┘
   │                       │ SQL           │ enqueue       │ HTTPS
   │                ┌──────▼─────┐   ┌─────▼──────┐   ┌────▼──────────┐
   │                │ Cloud SQL  │   │Cloud Tasks │   │ Anthropic API │
   │                │ Postgres   │   │ queues:    │   │ (Claude)      │
   │                │ (+pgvector │   │ pose-gpu,  │   └───────────────┘
   │                │  later)    │   │ audio-cpu, │
   │                └──────▲─────┘   │ maintenance│   ┌───────────────┐
   │                       │         └──┬──────┬──┘   │ Stripe        │
   │                       │ callback   │      │      │ (webhooks →   │
   │                       │            ▼      ▼      │  paso-web)    │
   │                       │   ┌──────────┐ ┌───────────┐└──────────────┘
   │                       └───┤pose-     │ │audio-     │
   │                           │worker    │ │worker     │
   │                           │(GPU L4)  │ │(CPU)      │
   │                           └────┬─────┘ └─────┬─────┘
   │                                ▼             ▼
   └────── signed GET ────▶  GCS: media-private · artifacts-private · public-assets
```

### Why Cloud Tasks for jobs
- Fully managed. It replaces the fragile daemon thread with **durable, retried, rate-limited** HTTP dispatch using OIDC authentication, which the pose service already uses.
- **Queue-level concurrency limits** (`max_concurrent_dispatches`) match GPU capacity, so excess jobs wait in the queue instead of failing.
- HTTP-target dispatch deadlines go up to 30 minutes, which fits the pose service's existing 1800-second timeout. Videos needing longer must be chunked (§6.3), which is desirable anyway.
- No new runtime dependency in the web app beyond the `google-cloud-tasks` client (to be added in Phase 1, not during this audit).

*Alternative considered:* Cloud Run **Jobs** for GPU work, billed only while running. This is worth adopting once volume is steady; see `UNIT_ECONOMICS.md` §3.

---

## 4. Module structure

```
core/
  app.py                    # factory: config, platform, module registration
  platform/
    identity/               # users, sessions/IdP, roles, owner-scoped access helpers
    billing/                # Stripe customers, subscriptions, webhooks
    entitlements/           # tier → features & quotas; usage ledger
    media/                  # uploads, signed URLs, proxies, thumbnails, deletion
    jobs/                   # job table, enqueue, callbacks, status
    ai_gateway/             # LLM client, prompt registry, caching, cost metering
    artifacts/              # content-addressed artefact store (see §6)
    audit/
    db/                     # repository, migrations runner (with ledger)
  modules/
    studio/        api.py  service.py  adapters.py  templates/  static/  migrations/
    musicality/    …
    coach/         …
    repertoire/    …
    academy/ arena/ pulse/ discover/ connect/   (created when started, not before)
  shared/
    pose/          # features, DTW, classification, pose_3d (pure functions, no I/O)
    audio/         # beat-grid utilities (pure)
workers/
  pose/            # current pose-service, moved
  audio/
```

### Dependency rules (enforced by an import-linter test)

1. `modules/*` may import `platform/*` and `shared/*`, **never another module's internals**. Cross-module calls go through that module's `service.py` public functions.
2. `platform/*` never imports `modules/*`.
3. `shared/*` is pure: no Flask, no database, no GCS.
4. Only `service.py` calls adapters. `api.py` handles HTTP only.
5. Every module owns its own tables (prefix, for example `coach_*`) and its own migrations.
6. Every request touching user data goes through `platform.identity.current_user()` and owner-scoped adapter methods.

### Migrating to this structure without breaking anything

| Today | Moves to | When |
|---|---|---|
| `core/api/auth.py` | `platform/identity` | Phase 0 |
| `core/api/videos.py` (library) | `modules/studio` + `platform/media` | Phase 1 |
| `core/api/analysis.py` | `modules/studio` + `platform/jobs` | Phase 1 |
| `core/api/admin.py` | `platform/admin` (blueprint-level guard) | Phase 0 |
| `core/pose_*.py`, `classification.py` | `shared/pose` | Phase 1 |
| `core/api/poc.py`, AIGC | `modules/lab` (admin-only experiments) | Phase 1 |
| `pose-service/` | `workers/pose` | Phase 1 |

Keep URLs stable (`/studio`, `/control`, `/api/videos/...`). New APIs are versioned under `/api/v1/<module>/...`.

---

## 5. Data model

### 5.1 Fixes to the existing schema
- **Migration ledger:** a `schema_migrations(version, applied_at, checksum)` table. Each migration runs once, inside a transaction, and **startup fails if a migration fails** (today errors are only printed). Migrations run from a deploy step, not on every boot.
- Add the missing `videos.has_pose` migration (`ADD COLUMN IF NOT EXISTS`, so it's safe on production).
- Drop `users.password_plain` (security C3) and the unused `joint_frames` table.
- Add `ON DELETE` storage clean-up through the media service, not the database.

### 5.2 New platform tables (Phase 1)

```sql
-- identity
users(+ idp_uid, email_verified, birth_year, deleted_at)
-- billing & entitlements
subscriptions(id, user_id, stripe_customer_id, stripe_subscription_id, tier_id, status, current_period_end)
tier_features(tier_id, feature_key, quota)            -- e.g. ('analysis_minutes', 60), ('coach_deep_report', 4)
usage_events(id, user_id, feature_key, quantity, unit, source_id, created_at)   -- append-only ledger
-- media & jobs
media_assets(id, user_id, kind, gcs_path, sha256, bytes, duration_sec, width, height, fps, codec, created_at)
jobs(id, user_id, kind, status, input_ref, artifact_id, attempts, error, queued_at, started_at, finished_at, cost_gpu_sec)
-- content-addressed artefacts (see §6)
artifacts(id, kind, cache_key UNIQUE, gcs_path, producer, producer_version, params_hash, bytes, created_at, last_used_at)
-- privacy
consents(user_id, kind, granted, granted_at, withdrawn_at)
audit_events(id, actor_id, action, target_type, target_id, meta, created_at)
```

`videos` keeps its role as the user-facing library item, pointing at a `media_asset` and the latest `artifacts` per kind.

### 5.3 Module tables (created when each module starts)
- **musicality:** `songs(fingerprint, title, artist, bpm, beat_grid_artifact_id)`, `video_song_matches`
- **coach:** `coach_threads`, `coach_messages(tokens_in, tokens_out, cached_tokens, model, cost_usd)`, `coach_reports`
- **repertoire:** `moves` (taxonomy), `user_moves`, `move_instances(video_id, start, end, move_id, confidence, embedding vector)`, `review_schedule`
- **academy:** `courses`, `lessons`, `drills`, `enrollments`, `drill_attempts`
- **arena:** `arena_sessions`, `arena_runs`, `rubric_scores`

Vectors: **pgvector** on the existing Cloud SQL instance, once Repertoire needs fast nearest-neighbour search. It's a Postgres extension, not a new service.

---

## 6. Inference pipeline and artefact caching

### 6.1 Content-addressed artefacts
Every derived output is stored under a deterministic key:

```
cache_key = sha256( input_content_hash
                  + producer_name + producer_version
                  + canonical_json(params) )
```

| Artefact | Input hash | Producer and params | Reuse it enables |
|---|---|---|---|
| `pose.v2` | video sha256 | model, imgsz, sample_n, tracker version, roles | The same video uploaded twice (common with shared clips) is analysed once; re-runs with the same settings are free |
| `features.v1` | pose cache_key | feature version | Recomputed only when feature code changes |
| `beatgrid.v1` | **audio fingerprint** (not the video hash) | beat model version | **Every video danced to the same song reuses one beat analysis.** Bachata playlists are highly concentrated, so expect a high hit rate |
| `stems.v1` | audio fingerprint | separation model | The same reuse, for the costly source separation |
| `metrics.v1` | pose key + beatgrid key | metrics version | Cheap to recompute; cached for listing speed |
| `coach_report.v1` | metrics key + prompt version + model | | Re-opening a report costs nothing; regenerated only on new versions |
| `proxy_720p` | video sha256 | ffmpeg preset | Cuts streaming egress by about 3–5× |

The `artifacts` table maps `cache_key` to a GCS path. Jobs check the cache first; a hit completes the job immediately with zero GPU time.

### 6.2 Compact pose format
Replace the verbose JSON (about 2 KB per frame for two people) with:
- **Storage:** `.npz` holding `keypoints[float16, frames×persons×K×3]`, `timestamps[float32]`, `person_ids`, `bboxes[float16]`, plus a small JSON header. That's about 10–20× smaller.
- **Browser:** the same binary layout served as a typed-array buffer (`application/octet-stream`) with long-lived `Cache-Control` and an ETag of the `cache_key`, because artefacts are immutable.
- Keep a JSON endpoint for backwards compatibility during migration.

### 6.3 GPU worker changes (no model change needed)
1. **Batch inference:** feed frames in batches of 16–32 and decode on a separate thread. Expect a 2–4× throughput gain on an L4.
2. **Concurrency control in the queue, not in the instance:** keep `concurrency=1` per instance, raise `max-instances` to 2–3, and set queue `max_concurrent_dispatches` to match.
3. **Chunking for long videos:** split into 60–120 s segments, process them in parallel, and stitch tracks at the boundaries. This keeps each task well under the 30-minute dispatch deadline.
4. Move **AIGC** (OpenCV only) off the GPU instance to a CPU job.
5. Add **foot keypoints** later through a whole-body model (see `AI_STRATEGY.md`). The artefact versioning above makes this a clean `pose.v3`.

### 6.4 Job lifecycle

```
POST /api/v1/studio/videos/{id}/analyze
  → entitlements.check('analysis_minutes', duration)        (402 if exhausted)
  → artifacts.lookup(cache_key) ── hit ──▶ job done (0 cost), usage still recorded per policy
                                └─ miss ─▶ jobs.insert(queued) → cloudtasks.enqueue(pose-gpu)
pose-worker:
  → progress → GCS (unchanged) → result to artifacts-private → POST /internal/jobs/{id}/complete (OIDC)
paso-web on completion:
  → artifacts.insert, jobs.done, usage_events.insert(gpu_sec, minutes), enqueue follow-ups (features, metrics, beat link)
```

The browser continues to poll `/progress`. Server-sent events are optional later.

---

## 7. Frontend architecture

**Keep server-rendered Jinja and vanilla JS.** It works, it's fast, and a framework rewrite delivers nothing to dancers. Fix the maintainability problems instead:

1. Move inline scripts out of templates into ES modules: `static/js/studio/player.js`, `pose-renderer.js`, `metrics.js`, `upload.js`, and so on. `videos.html` (1,483 lines) and `control.html` (1,203 lines) become thin templates.
2. One `api.js` client that adds the CSRF header and handles 401 and 402 responses (402 shows an upgrade prompt).
3. Self-host Three.js, html2canvas and jsPDF with pinned versions, and upgrade Three.js from r128 to an ES-module build.
4. Make the app a responsive PWA so phone capture and upload work well. Mobile is where dancers film.
5. Each module gets its own template folder and JS entry, and a nav link driven by entitlements.

A native capture app (Expo/React Native, which `.gitignore` already anticipates) is a Phase 3+ decision based on usage data.

---

## 8. Environments, delivery and operations

| Concern | Target |
|---|---|
| Environments | `dev` (local, with the GPU service pointed at staging), **`staging`** (separate Cloud Run services, database and buckets), `prod` |
| CI | GitHub Actions: lint, unit tests, API tests against Postgres in a container, import-linter, dependency audit |
| CD | Merge to `main` deploys to staging; a tagged release deploys to production. Replace the `.bat` scripts with a `cloudbuild.yaml` or a GitHub Actions workflow |
| Config | Twelve-factor environment variables; secrets in Secret Manager; app configs stay in the `global_configs` table, with the GCS copy kept in sync for the worker |
| Infrastructure as code | Terraform for buckets, queues, service accounts, Cloud Run services and Cloud SQL. Introduce once staging is created, so both environments come from one definition |
| Observability | Structured JSON logging (Cloud Logging), Error Reporting, request IDs carried into jobs, and dashboards for queue depth, job latency, GPU seconds per video-minute, LLM cost per user, and error rate |
| Backups | Cloud SQL automated backups with point-in-time recovery; GCS object versioning on `media-private` with a lifecycle rule |
| Cost guardrails | Budget alerts; per-user rate limits; queue concurrency caps; LLM spend cap per user per day |

---

## 9. Architecture decision records to write

1. ADR-001 Modular monolith plus workers (this document §2)
2. ADR-002 Cloud Tasks for job dispatch
3. ADR-003 Content-addressed artefact store
4. ADR-004 Identity provider (Identity Platform vs in-house)
5. ADR-005 Pose model licensing (Ultralytics Enterprise vs Apache-2.0 alternative)
6. ADR-006 Payment provider (Stripe)
7. ADR-007 pgvector for move embeddings
