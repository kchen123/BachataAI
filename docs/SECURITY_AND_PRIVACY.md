# PASO: Security and Privacy

**Status:** audit findings plus target controls. Audited 7 December 2026 against commit `5cdafba`.
**Principle:** a dancer's video shows their face, body and often their home or studio. Treat every video and every artefact derived from it as sensitive personal data by default.

> This document is an engineering assessment, not legal advice. The items marked **Legal** need review by a qualified adviser in your target markets (UK GDPR, EU GDPR, CCPA/CPRA at minimum) before public launch.

---

## 1. Findings

### Critical: fix before anyone outside the team has an account

#### C1. Self-service privilege escalation
- **Where:** `core/api/videos.py:286`. `PATCH /api/account` allows `{"username", "display_name", "email", "role"}`.
- **Impact:** any logged-in user sends `{"role": "admin"}` and becomes an administrator, with full access to every user, password and video.
- **Fix:** remove `role` (and `username`, unless renames are intended) from the self-service allow-list. Change roles only through admin endpoints. Add a regression test.

#### C2. Hard-coded session-signing key
- **Where:** `core/app.py:53`. `app.secret_key = "bachata-dev-key"`.
- **Impact:** Flask sessions are signed cookies. Anyone who knows the key can forge `{"logged_in": true, "user_id": 1}` and become the seeded admin without a password. The key is in the git history, and the repository has a GitHub remote. If that repository has ever been public, or shared, assume the key is known.
- **Fix:** load `SECRET_KEY` from Secret Manager, the same way `DB_PASS` is loaded. Refuse to start in production without it. Rotating it invalidates all current sessions, which is the desired outcome.

#### C3. Plaintext password storage and exposure
- **Where:** `migrations/016_add_password_plain.sql`, `core/adapters/users.py:531`, `core/api/admin.py:436`. The control page removes `password_hash` but not `password_plain` (`admin.py:343-346`), so every user's plaintext password is embedded in the HTML of `/control`. `GET /api/admin/users` returns both columns.
- **Impact:** total credential compromise for every user, including on any other site where they reuse the password.
- **Fix:** add a migration that drops `password_plain`. Remove every write to it. Strip sensitive fields with an explicit public-fields serialiser instead of `pop()`. Force a password reset for all existing accounts.

#### C4. Default credentials in production
- **Where:** `core/app.py:40` seeds `admin`/`admin`; `migrations/016` sets `password_plain='admin'`; `tests/test_analysis_e2e.py:24` logs into **production** with `admin`/`admin`.
- **Impact:** that the end-to-end test passes against production confirms the production admin password is `admin`.
- **Fix:** change the production admin password today. Seed admins only from environment or secret values, and only outside production. Point the end-to-end tests at a staging environment that uses separate credentials.

### High

#### H1. Missing ownership checks (insecure direct object references)
Any logged-in user can act on any other user's objects by ID:

| Endpoint | File |
|---|---|
| `PATCH/DELETE /api/folders/<id>`, `PATCH /api/folders/<id>/move` | `videos.py:113-139` |
| `PATCH/DELETE /api/videos/<id>`, `PATCH /api/videos/<id>/move` (DELETE also deletes the GCS files) | `videos.py:203-249` |
| `POST /api/videos/<id>/thumbnail` | `videos.py:254` |
| `POST /api/videos/<id>/detect`, `POST/DELETE /api/videos/<id>/analyze` | `analysis.py:99-211` |
| `GET /api/videos/<id>/progress`, `/pose-data`, `/role-labels` | `analysis.py:214-294` |
| `POST /api/videos/<id>/compute-features`, `/find-similar` | `analysis.py:368-452` |
| `POST /api/folders` and `/api/videos` accept any `parent_id`/`folder_id`, including another user's folder | `videos.py:105,144` |

**Fix:** add one helper, `get_owned_video(video_id)` (and a folder equivalent), that returns 404 when the object doesn't belong to the session user, and use it on every endpoint. Add an authorisation-matrix test that covers every route × {anonymous, owner, other user, admin}.

#### H2. Admin endpoints without admin checks
`GET /api/admin/jobs`, `DELETE /api/admin/jobs/<id>`, `POST /api/admin/jobs/cleanup` and `POST /api/admin/compute-all-features` (`analysis.py:300-485`) only require a login.
**Fix:** use a `@admin_required` decorator on every `/api/admin/*` route. Better still, register a `before_request` guard on an admin blueprint so new routes are protected by default.

#### H3. Publicly readable media
`upload_blob`, `generate_thumbnail` and the anime output all return `blob.public_url`, and the upload flow stores `https://storage.googleapis.com/bachataai-videos/<file>` as `gcs_url`. The browser plays these URLs directly, so the bucket (or those objects) must be publicly readable. Pose JSON, features and configs live in the same bucket.
**Impact:** anyone who obtains a URL can watch a user's private practice video. Object names are random UUIDs, which reduces guessing but not leakage through logs, browser history or shared links.
**Fix:** make the bucket private with uniform bucket-level access and Public Access Prevention enforced. Serve media through short-lived **V4 signed URLs** issued after an ownership check. Split buckets by data class: `media-private`, `artifacts-private`, `public-assets`.

#### H4. Cross-tenant move search
`find-similar` (`analysis.py:427`) selects `has_features=True` across **all users** and returns each match's `title`, `thumbnail_url` and `gcs_url`.
**Fix:** restrict candidates to the user's own videos plus an explicit, licensed **reference library**. Any cross-user search needs an opt-in sharing setting.

### Medium

| ID | Finding | Fix |
|---|---|---|
| M1 | No CSRF protection on cookie-authenticated, state-changing JSON endpoints or the login form | Set `SESSION_COOKIE_SAMESITE=Lax` (or `Strict`) and require a CSRF token or custom header on non-GET requests |
| M2 | Open redirect: `redirect(request.args.get("next"))` in `auth.py:21` | Only allow relative paths that start with `/` and not `//` |
| M3 | No login rate limit or lockout, so brute force is possible | Throttle per IP and per account; back off progressively |
| M4 | `CORS(app, resources={r"/api/*": {"origins": "*"}})` | Remove it (same-origin app) or allow-list exact origins |
| M5 | Exception text returned to clients (`str(e)` in several handlers) | Log details server-side and return a generic error with a correlation ID |
| M6 | User deletion cascades through the database, but videos, poses and features stay in GCS | Delete through a single service function that removes database rows **and** storage objects, and verify the deletion |
| M7 | No audit log for admin actions (role changes, deletions, password resets) | Append-only `audit_events` table |
| M8 | `pose_auth_headers` falls back to `subprocess(..., shell=True)` running `gcloud` | Restrict to local development (behind an environment check) and drop `shell=True` |
| M9 | Session cookie flags not set explicitly | `SESSION_COOKIE_SECURE=True`, `HTTPONLY=True`, a sensible `PERMANENT_SESSION_LIFETIME` |
| M10 | No upload size or type validation on the server; 2 GB `MAX_CONTENT_LENGTH` | Enforce size and duration limits by tier; validate with `ffprobe` on ingest |
| M11 | CDN scripts loaded without SRI hashes | Self-host or add `integrity` attributes |
| M12 | Unpinned dependencies and `:latest` base image | Pin versions with hashes; tag images by digest |

### Legal and licensing

| ID | Item | Recommendation |
|---|---|---|
| L1 | `core/one_off/ig_*` scrape and download Instagram reels; `bulk_import.py` imports them. Folder names suggest named creators' content | Instagram's terms prohibit automated collection. Republishing or analysing creators' videos in a commercial product without permission creates copyright and personality-rights exposure. **Don't use scraped content in the production reference library.** Build the reference library from licensed instructor partnerships. Move these scripts out of the product repository |
| L2 | Ultralytics YOLO is AGPL-3.0 | AGPL obligations can apply to network use. Either buy an Ultralytics Enterprise licence or move to a permissively licensed model (for example the Apache-2.0 RTMPose/RTMO family; see `AI_STRATEGY.md`). **Decide before launch** |
| L3 | Pitch tab shows hard-coded traction figures | Label them clearly as illustrative, or derive them from real data, before sharing with investors |
| L4 | Landing page and tier descriptions advertise unbuilt features | Align marketing copy with what's shipped before taking payment (consumer-protection rules) |

---

## 2. Data inventory

| Data | Where | Sensitivity | Notes |
|---|---|---|---|
| Account (username, email, display name, role) | Cloud SQL `users` | Personal | |
| Password hash | Cloud SQL `users.password_hash` | Secret | Werkzeug PBKDF2. Acceptable; consider argon2 later |
| **Plaintext password** | `users.password_plain` | **Secret** | **Delete (C3)** |
| Uploaded videos | GCS root of `bachataai-videos` | **Sensitive personal**: face, body, location, other people in frame | Currently public (H3) |
| Thumbnails | GCS `thumbs/` | Sensitive personal | Public |
| Pose keypoints | GCS `poses/{video_id}.json` | Personal (body movement); a potential biometric if used for identification | Not used for identification today. Keep it that way, and document it |
| Feature vectors | GCS `features/{video_id}.npz` | Derived personal | |
| Role labels (lead/follow) | Cloud SQL `videos.role_labels` | Personal | |
| Anime outputs | GCS `anime/` | Derived personal | Public |
| Future: audio, chat transcripts, coach feedback, partner and community data, location (Discover/Connect) | n/a | Up to **high** | Needs privacy-by-design review per module |

**Other people in frame.** Partner dancing almost always films a second person, and often bystanders. The terms of service must require uploaders to have permission from the people they film. Sharing features must never expose a partner who didn't consent.

**Minors.** Dance students include under-18s. Decide on a minimum age (16 is the safe default for EU GDPR consent) and enforce it at sign-up.

---

## 3. Target controls

### 3.1 Identity and access
- Accounts: sign-up with email verification, password reset by single-use token, optional Google or Apple sign-in. **Recommendation:** use Google Cloud **Identity Platform** (Firebase Auth) instead of building password handling in-house. Keep the local `users` table as the profile store, keyed by the provider's ID.
- Roles: `user`, `instructor` (later), `support` (read-only admin), `admin`. Roles are stored server-side, never accepted from user input, and changes are audited.
- Authorisation: deny by default. Every resource is fetched through an owner-scoped repository method (`VideosAdapter.get_owned(user_id, video_id)`). Raw `get(id)` stays internal.
- Admin: enforced at blueprint level; multi-factor authentication required for admin accounts.

### 3.2 Secrets and configuration
- All secrets (Flask key, database password, Stripe keys, Anthropic API key) come from Secret Manager, injected at deploy time. Nothing secret lives in the repo or `.bat` files.
- Separate service accounts for the web app and the pose service, each with least privilege. The web app gets object admin on the media buckets only; the pose service gets read on media and write on artefacts.

### 3.3 Media protection
- Private buckets, signed URLs (5–15 minute TTL) for playback, and signed resumable uploads scoped to a single object name.
- Validate on ingest (`ffprobe` for container, codec, duration, resolution) and enforce tier limits.
- Malware scanning isn't needed for video that is only transcoded or decoded, but untrusted files should still be decoded in isolated containers (the GPU service already provides this).

### 3.4 Application hardening
- CSRF tokens; `SameSite=Lax` and `Secure` cookies; strict CORS; Content Security Policy (start report-only).
- Rate limits: login, upload-URL issuance, analysis start (also a cost control), coach messages.
- Structured logging with request IDs. Never log tokens, passwords or signed URLs.

### 3.5 Privacy operations
| Requirement | Implementation |
|---|---|
| Lawful basis and consent | Contract for core processing. **Separate opt-in consent** for using a user's data to train or improve models |
| Transparency | Privacy notice listing sub-processors (Google Cloud, Stripe, Anthropic, email provider) |
| Right of access / portability | "Download my data": a ZIP of videos, pose JSON, metrics and coach history |
| Right to erasure | "Delete my account": one service that removes database rows, GCS objects, caches and derived artefacts, and logs completion. Target: done within 30 days; immediate removal from serving |
| Retention | Raw video: kept while the account is active, with an optional auto-delete after N days. Thumbnails, pose and features follow the video. Cancelled-subscription grace period: 90 days, then purge (configurable) |
| Data minimisation | Store pose at the resolution actually needed. Don't keep raw frames sent to LLMs. Strip EXIF and GPS metadata from uploads |
| Processor terms | Data processing agreements with Google and Anthropic; review each AI provider's data-retention and training terms before sending user content |
| Breach response | Runbook: detect, contain, assess, notify the regulator within 72 hours where required, notify affected users |

### 3.6 AI-specific safeguards
- **Coach (LLM):** send structured metrics and a few keyframes, not whole videos, unless the user explicitly asks for a full review. Treat user-supplied text as untrusted (prompt-injection protection: the coach's tools are read-only and scoped to the user's own data).
- **No identification:** pose and appearance embeddings must never be used to identify or re-identify people across accounts. Partner-discovery features (Connect) must be opt-in and rely on profile data, not movement or face matching.
- **Body-image sensitivity:** coaching feedback is about technique, never body shape or weight. Put this in the coach's system prompt and in the evaluation rubric.
- **Training data:** a ledger (`training_consents`) recording which assets may be used for training, which model version used them, and the means to honour withdrawal.

---

## 4. Phase 0 security checklist (blocks launch)

- [ ] C1: remove `role` from `/api/account`; add a regression test
- [ ] C2: `SECRET_KEY` from Secret Manager; rotate
- [ ] C3: drop `password_plain`; explicit user serialiser; force password resets
- [ ] C4: change the production admin password; no seeding in production; end-to-end tests target staging
- [ ] H1: owner-scoped lookups on every video and folder route; authorisation-matrix tests
- [ ] H2: admin guard at blueprint level
- [ ] H3: private bucket and signed URLs
- [ ] H4: tenant-scoped move search
- [ ] M1–M4, M9: CSRF, safe redirects, login throttling, CORS, cookie flags
- [ ] M6: complete account deletion, including storage
- [ ] L1/L2: decisions on scraped content and the YOLO licence
