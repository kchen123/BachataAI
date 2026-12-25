# PASO: Pre-Launch Checklist

PASO is a private prototype used by the two founders. These items are **deliberately deferred** until we approach onboarding external users or taking payment. Nothing here may be skipped at launch. Details for most items are in `SECURITY_AND_PRIVACY.md`, `ARCHITECTURE.md` and `TESTING_STRATEGY.md`.

**Trigger:** start this checklist **before the first person other than the founders gets an account** (including friends, instructors or beta testers), and finish it before taking any payment.

## A. Security (deferred from the Dec 2026 audit)
- [ ] **Ownership checks on every resource route** (folders, video rename/move/delete, thumbnail, detect, analyze, cancel, progress, pose-data, role-labels, compute-features). Today only `/media/*` enforces ownership; the founders are trusted. *Audit finding H1*
- [ ] **Move search scoped to the user's own videos** plus a licensed reference library (it currently searches every video). *H4*
- [ ] CSRF tokens on state-changing requests (SameSite=Lax is the interim protection). *M1*
- [ ] Safe `?next=` redirect on login (open redirect). *M2*
- [ ] Login rate limiting and lockout. *M3*
- [ ] Remove wildcard CORS on `/api/*`. *M4*
- [ ] Generic error responses (no exception text to clients). *M5*
- [ ] Account deletion that also removes GCS objects; data export. *M6*
- [ ] Audit log for admin actions. *M7*
- [ ] Remove the `shell=True` gcloud fallback in `pose_auth_headers`. *M8*
- [ ] Server-side upload validation (size, duration, codec) and per-tier limits. *M10*
- [ ] Self-host CDN scripts or add SRI hashes. *M11*
- [ ] Drop the `users.password_plain` column (values are already cleared by migration 020).
- [ ] Least-privilege service accounts (separate SAs for web and pose; no project Editor); a dedicated `paso_app` DB role instead of `postgres`.
- [ ] Cloud SQL: no broad authorised networks; Auth Proxy only.
- [ ] Decide on purging `core/adapters/db.json` from git history (the password was rotated in the minimum-safeguards step).
- [ ] MFA for admin accounts.
- [ ] Penetration test or ZAP baseline against staging.

## B. Identity and accounts
- [ ] Migrate to **Google Identity Platform** (or an equivalent managed identity provider): sign-up, email verification, password reset, optional Google/Apple sign-in.
- [ ] Age gate (minimum age decision; 16 is the EU-safe default).
- [ ] Session revocation (server-side session store or token versioning).

## C. Infrastructure and operations
- [ ] **Separate staging environment** (Cloud Run, DB, buckets); E2E tests target staging only.
- [ ] CI (GitHub Actions): unit, security and API tests on every PR.
- [ ] **Pin all runtime dependencies** (`requirements.txt`, `pose-service/requirements.txt`); base images by digest.
- [ ] Migration ledger (`schema_migrations`); migrations run as a deploy step, not on every boot; failures stop the deploy.
- [ ] Job queue (Cloud Tasks) to replace thread dispatch; GPU `max-instances` sized to load.
- [ ] Structured logging, Error Reporting, uptime check, budget alerts.
- [ ] Backups verified (Cloud SQL PITR, bucket soft delete or versioning); restore tested.
- [ ] Log retention and incident-response runbook.
- [ ] Fix the `pose-service/test_server.py` import-time model load so its tests can run in CI.

## D. Privacy and legal
- [ ] Privacy notice, terms of service, sub-processor list (Google, LLM provider, payment provider, email).
- [ ] **Explicit, recorded consent** before any user video or derived data is used for model training or evaluation; withdrawal honoured.
- [ ] Retention policy (originals, derived artefacts, inactive accounts) and automated enforcement.
- [ ] Data processing agreements with processors.
- [ ] Policy for third parties filmed in videos (partners, bystanders).
- [ ] **Instagram / scraped content:** legal review complete; production reference library built only from licensed content. *Currently quarantined: don't delete without approval.*
- [ ] **Pose model licence:** Ultralytics Enterprise licence **or** a permissively licensed replacement in production.
- [ ] Licence register for all models, checkpoints and datasets.
- [ ] Breach assessment of the pre-Dec-2026 public bucket exposure documented (with an adviser, if external people's data was ever stored).

## E. Product integrity
- [ ] Landing page and tier text list only shipped features; experimental features labelled.
- [ ] **Pitch tab:** remove or label the hard-coded traction figures (users, subscribers, MRR, ARR, conversion, churn, gross margin, GPU cost per video) as illustrative; reconcile pitch pricing with the configured tiers.
- [ ] Accuracy and quality claims backed by evaluation results.

## F. Commercial
- [ ] Final pricing; entitlements configurable (tier → features and quotas).
- [ ] Usage metering (analysed minutes, coach usage).
- [ ] Payment provider integration (e.g. Stripe Checkout, Customer Portal, webhooks), test mode first.
- [ ] Per-user cost dashboard (GPU seconds, LLM tokens, egress) and spend caps.
- [ ] Support channel and status page.
