# PASO: Current State Audit

**Audit date:** 7 December 2026
**Commit audited:** `5cdafba` on `master`, plus uncommitted work (Lab tab scaffold and `/testing` page)
**Scope:** repository, backend, frontend, database, authentication, pose service, cloud infrastructure, dependencies, AI models, APIs
**Method:** full read of all tracked source (about 13,500 lines). No production code was changed and nothing was deployed.

---

## 1. Summary

PASO is a working **single-tenant prototype** of a pose-analysis tool for bachata videos. Its core loop works end to end: upload, GPU pose detection, skeleton overlay, metrics, and search for similar moves. That loop is a real technical foundation.

It is **not ready to take money from the public.** Five problems block commercial launch:

1. **Security.** Any logged-in user can make themselves an administrator. The session-signing key is hard-coded in source. Plaintext passwords are stored and sent to the admin page. Most endpoints never check who owns the data. Section 6 lists every finding.
2. **No commercial plumbing.** There is no sign-up, password reset, billing, payment or usage metering. Subscription tiers are rows in a table that nothing enforces.
3. **Privacy.** Users' dance videos sit in what appears to be a publicly readable bucket. Move search returns other users' videos. Deleting a user leaves their files in storage.
4. **One GPU, one job.** The pose service is limited to one instance handling one request, so the whole platform processes one video at a time. Jobs are dispatched by a background thread that Cloud Run may throttle.
5. **Claims ahead of the product.** The landing page and tier descriptions advertise features that don't exist (beat analysis, scorecards, exports, progress tracking). The investor pitch tab hard-codes traction figures (1,247 users, 312 paid subscribers, $6.8K MRR) that no system in the codebase could produce.

Most of this is fixable in about two weeks of focused work (see `DEVELOPMENT_ROADMAP.md`, Phase 0).

---

## 2. System inventory

| Component | Technology | Location | Hosting |
|---|---|---|---|
| Web app and API | Flask (Python 3.11), Jinja2, Gunicorn (2 workers) | `core/` | Cloud Run `bachataai`: 2 vCPU, 2 GiB, public |
| GPU pose service | FastAPI, Ultralytics YOLO26x-Pose, PyTorch, CUDA 12.6 | `pose-service/` | Cloud Run `bachataai-pose`: 1× L4, 8 vCPU, 32 GiB, **max 1 instance, concurrency 1**, IAM-protected |
| Database | PostgreSQL, schema `bachata` | `migrations/` | Cloud SQL `leumeah:us-central1:leumeah` |
| Object storage | Google Cloud Storage | bucket `bachataai-videos` | Holds videos, thumbnails, pose JSON, features, progress files, configs, model weights and anime outputs, all in one bucket |
| Frontend | Server-rendered Jinja, vanilla JS inline in templates, Three.js r128 from CDN | `core/templates/`, `core/static/css/` | Served by Flask |
| Ops scripts | Windows `.bat` files calling `gcloud run deploy --source .` | repo root, `pose-service/` | Manual deploys only |
| One-off tools | Instagram scraping and download (Selenium, gallery-dl), bulk import | `core/one_off/` | Run locally |

**Environments:** only one, production. No staging. The end-to-end tests run against the production URL using the `admin`/`admin` login.

**CI/CD:** none. Infrastructure-as-code: none. Container base images use `:latest`, and no Python dependency is pinned.

---

## 3. Feature status

Status meanings:
- ✅ **Functional:** works end to end for the intended user.
- 🟡 **Partial:** exists but incomplete, admin-only, or not wired in.
- ❌ **Missing:** referenced or advertised but absent.
- ⚠️ **Unreliable:** works under ideal conditions but fails, or leaks, under realistic ones.

### 3.1 Studio (user-facing)

| Feature | Status | Evidence / notes |
|---|---|---|
| Login and logout (session cookie) | ⚠️ | `core/api/auth.py`. Works, but see the security findings: forgeable session key, no rate limiting, open redirect through `?next=` |
| Folder library (create, rename, move, delete, nested, breadcrumbs) | ⚠️ | `core/api/videos.py:105-139`. Works, but there are **no ownership checks** on change or delete |
| Video upload (resumable, browser straight to GCS) | ✅ | `core/api/videos.py:152`. The database row is created before the upload finishes, so abandoned uploads leave orphan rows |
| Thumbnails | ✅ | Generated on demand with OpenCV in the web container (`core/adapters/storage.py`) |
| Grid and list view, search, pagination, drag-and-drop | ✅ | `core/templates/videos.html` |
| First-frame dancer picker (label lead/follow) | ✅ | `/detect-first-frame` on the GPU. Each call loads the GPU, so it needs a warm GPU or a cold start |
| Pose analysis (YOLO26x, 17 COCO keypoints, multiple people) | ⚠️ | Works. Throughput is **one video at a time platform-wide**. Dispatch uses a daemon thread (`core/api/analysis.py:178`), which Cloud Run can CPU-throttle after the response is sent. Failures are swallowed silently and only surface after a 30-minute timeout |
| Progress polling and cancel | ✅ | Progress files in GCS plus a cancel flag. Reasonably robust |
| Person tracking (IoU plus distance, ghost frames, EMA smoothing) | ✅ | `pose-service/server.py:202-391`. Greedy matching, so it can swap identities when dancers cross, which is common in bachata turns |
| Skeleton overlay on playback | ✅ | Client-side canvas |
| Weight-shift arrow, speed graph, joint angles | ✅ | Computed **client-side** in `videos.html` (`computeMetrics`) |
| Body-focus classification (upper/lower/full) | ✅ | `core/classification.py`. A simple heuristic on person 0 only |
| Move search ("find similar") | ⚠️ | `core/pose_matching.py`. DTW written in pure Python (O(n·m) loops) running inside the request. Downloads every candidate's features from GCS. Per-process cache with no limit. **Searches every user's videos and returns their titles and URLs.** Only matches person 0 |
| Beat, music or timing analysis | ❌ | No audio code anywhere. Advertised on the landing page ("where your weight sits on every beat") |
| Scores or scorecards | ❌ | Tables were created (`006`) then dropped (`017`). Still advertised in tiers ("Full scoring", "Custom scorecards") and on the pitch tab |
| Exports (clean or watermarked) | ❌ | Advertised in tiers. Not implemented |
| Progress tracking over time | ❌ | Advertised in the Pro tier. Not implemented |
| Account self-edit | ⚠️ | `PATCH /api/account` **accepts `role`**, which is a privilege-escalation path (finding C1) |
| Sign-up, email verification, password reset | ❌ | Accounts can only be created by an admin |

### 3.2 Control panel (admin-only)

| Tab | Status | Notes |
|---|---|---|
| Admin: users and tiers CRUD, stats | ✅ | Builds counts with O(users × videos × analyses) nested loops (`core/api/admin.py:327-333`). **Sends `password_plain` for every user into the page** |
| Config: global configs in the database | 🟡 | `pose_config` syncs to GCS and hot-reloads on the GPU ✅. `app_config` saves to the database, but Studio reads `config/app_config.json` from **GCS** (`core/api/videos.py:275`), so Studio never sees edits. `default_app_config.json` is never loaded by any code |
| Analysis: jobs panel, cleanup, feature backfill | ⚠️ | The underlying endpoints (`/api/admin/jobs*`, `/api/admin/compute-all-features`) **have no admin check** (finding H2) |
| AIGC (video to anime) | 🟡 | Proof of concept: OpenCV filters running on the expensive GPU instance. Blocks the only GPU slot while it runs |
| Pitch deck with PDF export | 🟡 | **Traction metrics are hard-coded** (`_control_pitch.html`). Pitch pricing ($14.99, 30 free minutes) disagrees with the database tiers ($19.99, 10 free minutes) |
| 3D mannequin viewer | 🟡 | Three.js. Lifts 2D poses to a heuristic depth. Admin only |
| Lab | 🟡 | Uncommitted scaffold; the "Run" button is a TODO |
| `/testing` page | 🟡 | Uncommitted placeholder page |

### 3.3 Platform

| Capability | Status | Notes |
|---|---|---|
| Subscription tiers | 🟡 | `tiers` and `user_tiers` tables exist, with prices and minute limits in `metadata`. **Nothing enforces limits**; minutes are only displayed |
| Billing and payments | ❌ | No payment provider integration |
| Usage metering | ❌ | Minutes analysed are not recorded per user |
| Database migrations | ⚠️ | Every `.sql` file re-runs on **every boot** (`core/app.py:18`), with errors only printed. There's no record of which migrations have run, and destructive ones (`015`, `017`) re-run too. **`videos.has_pose` is used everywhere but no migration creates it**, so a fresh database breaks |
| Observability | ❌ | `print()` only. No structured logs, error reporting, metrics or alerts |
| Background jobs | ⚠️ | Thread-based. No queue, retries or dead-letter handling |
| Multi-tenancy and data isolation | ⚠️ | Listing queries filter by `user_id`; nearly all reads and changes by ID do not |
| Mobile | ❌ | `.gitignore` mentions `mobile/` but no mobile code exists |
| Internationalisation | ❌ | English only |

### 3.4 Dead or inconsistent code

- `core/templates/admin.html` (433 lines) and `core/templates/poc.html` (230 lines) are never rendered. They are superseded by `control.html`.
- `core/pose_3d.py` (view-invariant features) is tested but **not used** by the app.
- `default_app_config.json` is never read.
- `core/docs/ARCHITECTURE.md` describes a domain layer and `.sql` file loader that don't exist. It is aspirational and should be superseded by `docs/ARCHITECTURE.md`.
- The `bachata.joint_frames` table (migration `005`) is unused. Pose data lives in GCS.
- `/admin` calls `redirect` without importing it (`core/api/admin.py`), so the route raises an error.
- The `README` points developers to the `admin`/`admin` default login.

---

## 4. AI and models

| Model / algorithm | Where | Assessment |
|---|---|---|
| **YOLO26x-Pose** (Ultralytics), 17 COCO keypoints | GPU service | Strong general-purpose 2D pose model. **Licence risk:** Ultralytics models and code are AGPL-3.0. Offering them in a paid SaaS normally requires either AGPL compliance (publishing source) or an Ultralytics Enterprise licence. **Gets legal review before launch.** COCO-17 has **no foot keypoints** (heel, toe), which limits bachata footwork analysis (taps, weight transfer onto the ball of the foot) |
| Tracking | GPU service, `_postprocess_tracks` | Hand-written greedy IoU matching. Fragile when dancers cross or occlude each other, which happens all the time in partner work |
| EMA smoothing | GPU service | Reasonable. Introduces lag that matters for timing analysis against the beat |
| 14-dimension features (6 joint angles plus 4 limb directions) | `core/pose_features.py` | Simple and interpretable. Only person 0. Missing keypoints are encoded as 0, which DTW treats as a real value |
| DTW move matching | `core/pose_matching.py` | Correct idea. The implementation is pure-Python O(n·m), scans every user's video, and its similarity score (`1 - dist/2`) isn't calibrated |
| Body-focus classifier | `core/classification.py` | Heuristic based on speed ratios |
| View-invariant 3D features | `core/pose_3d.py` | Tested, not deployed |
| Anime stylisation | GPU service | OpenCV filters; no ML involved. Wastes GPU time |
| LLMs / multimodal AI | none | Not present |
| Audio models | none | Not present |

**Inference cost profile:** inference is frame by frame with batch size 1. Video is decoded on the CPU with OpenCV. Output is verbose JSON: about 2 KB per frame for two people, roughly 5 MB for a 3-minute clip. That file is served back to the browser in full on every view.

**Inference reuse:** none. Re-running an analysis deletes and recomputes everything. The same video uploaded twice is analysed twice.

---

## 5. Dependencies

| File | Issue |
|---|---|
| `requirements.txt` | 8 packages, **all unpinned**. `pytest` and `gunicorn` are missing (gunicorn is installed in the Dockerfile) |
| `pose-service/requirements.txt` | Unpinned `torch`, `ultralytics` and others, so a rebuild can silently change model behaviour |
| `Dockerfile.base` | `nvidia/cuda:12.6.3-runtime`, published as `bachataai-pose-base:latest` (a mutable tag) |
| Frontend CDN | Three.js r128 (2021) and its deprecated `examples/js` OrbitControls; html2canvas 1.4.1; jsPDF 2.5.1. No subresource-integrity (SRI) hashes |
| One-off scripts | `selenium` and `gallery-dl` are used but not declared |

**Tests could not be run during this audit:** `pytest` isn't installed in the project venv or the system Python, and installing it was outside this audit's scope.

---

## 6. Security findings (summary)

Full details and fixes are in `SECURITY_AND_PRIVACY.md`.

| ID | Severity | Finding | Location |
|---|---|---|---|
| C1 | Critical | Any user can set their own `role` to `admin` | `core/api/videos.py:286` |
| C2 | Critical | Hard-coded Flask `secret_key`, so admin sessions can be forged | `core/app.py:53` |
| C3 | Critical | Plaintext passwords stored (`password_plain`), returned by `/api/admin/users`, and embedded in the control page | `migrations/016`, `core/adapters/users.py:531`, `core/api/admin.py:343-346` |
| C4 | Critical | Seeded `admin`/`admin` account, used by the production end-to-end tests | `core/app.py:40`, `tests/test_analysis_e2e.py:24` |
| H1 | High | No ownership checks on about 15 endpoints (any user can rename or delete anyone's videos and folders and read their pose data) | `core/api/videos.py`, `core/api/analysis.py` |
| H2 | High | Admin job and backfill endpoints have no admin check | `core/api/analysis.py:300-485` |
| H3 | High | Videos, thumbnails and outputs are served through public GCS URLs | `core/adapters/storage.py:434`, `videos.py:163` |
| H4 | High | Move search crosses tenants and returns other users' video URLs | `core/api/analysis.py:427` |
| M1–M8 | Medium | No CSRF protection; open redirect on login; no login rate limit; wildcard CORS; error messages leak exceptions; no audit log; user deletion leaves files in GCS; `shell=True` `gcloud` fallback | various |
| L1 | Legal | Instagram scraping tools and bulk-imported third-party creator videos | `core/one_off/` |
| L2 | Legal | Ultralytics AGPL-3.0 licence in a commercial SaaS | `pose-service/` |

---

## 7. Performance and reliability risks

1. **Single GPU slot** (`--max-instances 1 --concurrency 1`). A second user's analysis is rejected or queued behind a request that can last up to 30 minutes. AIGC jobs compete for the same slot.
2. **Thread dispatch** (`analysis.py:188`). Gunicorn worker threads on Cloud Run aren't guaranteed CPU after the response is sent. If the POST to the GPU never goes out, the UI shows "Waiting for GPU…" for 30 minutes.
3. **DTW inside the request.** With 200 candidates of about 100 frames each, that's about 2M Python-level operations per request. Search latency will grow with the library and block a Gunicorn worker. The 300-second timeout will eventually be hit.
4. **The control page** loads every user, video and analysis and loops over them in nested fashion: O(n³) in the worst case.
5. **Migrations on every boot**, plus admin seeding, add database round trips to every cold start, and failures are hidden.
6. **Large pose JSON** loaded fully into memory on both the GPU side and when computing features.
7. **No idempotency.** Re-analysis deletes the old results before the new ones succeed, so a failed re-run loses good data.

---

## 8. Strengths to preserve

- Uploading straight from the browser to GCS with resumable uploads is the right design.
- The GPU service is **stateless**, with GCS as the source of truth for progress. This maps cleanly onto a queue.
- The adapter/repository data layer is simple, consistent and easy to extend.
- Pose overlay, weight-shift and speed metrics already give dancers something they can't see in a mirror.
- Labelling lead and follow on the first frame is a genuinely bachata-specific step that generic pose tools lack.
- DTW-based move search is the seed of Repertoire.
- Configuration is externalised and hot-reloadable on the GPU.
- Unit tests exist for features, 3D, helpers and the pose server (82 test functions). They just aren't run anywhere.

---

## 9. Status at a glance

| Area | Functional | Partial | Missing | Unreliable |
|---|:-:|:-:|:-:|:-:|
| Library and upload | ● | | | |
| Pose analysis | | | | ● (concurrency, dispatch) |
| Visual metrics | ● | | | |
| Move search | | | | ● (performance, tenancy) |
| Music and rhythm | | | ● | |
| Scoring and feedback | | | ● | |
| AI coach | | | ● | |
| Accounts and auth | | | | ● (security) |
| Billing and entitlements | | ● (tiers table only) | | |
| Admin tooling | ● | | | |
| Infrastructure and ops | | ● | | |
| Testing and CI | | ● (tests exist, never run) | | |
