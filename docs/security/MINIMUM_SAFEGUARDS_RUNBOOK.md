# Minimum Safeguards: Production Runbook

**Status:** code changes done and tested on branch `security/minimum-safeguards`. **None of the production steps below has been run.** Each needs approval.
**Supersedes** the broader `STEP_0_1_CONTAINMENT_PLAN.md`. PASO is a private two-founder prototype, so enterprise containment (IAP, evidence buckets, log sinks, staging) is deferred to `docs/PRE_LAUNCH_CHECKLIST.md`.
**Rule:** no command here prints a secret. Secrets are generated in memory and piped straight into Secret Manager.

Run in **Cloud Shell** (it has `gcloud` and your credentials), from a checkout of this branch. Set once:

```bash
P=leumeah; R=us-central1; SA=1001979371056-compute@developer.gserviceaccount.com
gcloud config set project $P
```

---

## What the code changes do (already done and tested)

| Risk | Fix | Files |
|---|---|---|
| Hard-coded session key (forgeable admin sessions) | Key read from `SECRET_KEY`; the app **refuses to start on Cloud Run without it**. Rotating it logs everyone out | `core/app.py` |
| Default `admin`/`admin` | No default seeding. An admin is created only from `PASO_BOOTSTRAP_ADMIN_PASSWORD` on an empty DB. Migration 016 no longer re-writes `admin` into `password_plain` on every boot | `core/app.py`, `migrations/016` |
| Plaintext passwords | Never stored (`set_password` hashes only). Migration **020 clears all existing `password_plain` values**. Credential fields are stripped from every API and page | `core/adapters/users.py`, `core/api/admin.py`, `core/api/_helpers.py`, `migrations/020` |
| Privilege escalation through `/api/account` | `role` is no longer accepted (self-service). Admin API only accepts the roles `admin`/`user` | `core/api/videos.py`, `core/api/admin.py` |
| Admin job and backfill endpoints open to any user | `require_admin()` added | `core/api/analysis.py` |
| Public video, thumbnail and anime URLs | The browser now gets `/media/video/<id>`, `/media/thumb/<id>` and `/media/anime/<job>`. These check login plus **ownership or admin**, then 302-redirect to a **4-hour V4 signed URL**. DB values are unchanged (backward compatible) | `core/api/media.py`, `core/adapters/storage.py`, `videos.py`, `admin.py`, `analysis.py`, `poc.py` |
| Cookie flags | `HttpOnly`, `SameSite=Lax`, `Secure` on Cloud Run | `core/app.py` |
| Tests logging into production as `admin`/`admin` | E2E is opt-in through `PASO_E2E_*` env vars; no URL or credentials in code | `tests/test_analysis_e2e.py` |
| (Bug) `/admin` and user deletion crashed (missing imports) | Fixed | `core/api/admin.py` |
| Missing `has_pose` migration | `021` (no-op on production) | `migrations/021` |

**Playback compatibility:** templates and JS are untouched. They receive same-origin URLs, and `<video>`/`<img>` follow the redirect. If signing ever fails, the app falls back to the stored URL, which only works while the bucket is public; after step S6 that fails closed.

---

## Production steps (in order)

### S1. Create the session signing secret
```bash
python3 -c "import secrets,sys;sys.stdout.write(secrets.token_urlsafe(64))" \
  | gcloud secrets create flask-secret-key --data-file=- --replication-policy=automatic
```
- The runtime service account already has project-level `secretmanager.secretAccessor` (granted by `deploy.bat`), so no extra binding is needed. Confirm with: `gcloud secrets get-iam-policy flask-secret-key` plus the project policy.
- **Rollback:** `gcloud secrets delete flask-secret-key` (only before S4).
- **Cost:** about $0.06/month.

### S2. Allow the app to sign media URLs (keyless, through the IAM signBlob API)
```bash
gcloud services enable iamcredentials.googleapis.com
gcloud iam service-accounts add-iam-policy-binding $SA \
  --member=serviceAccount:$SA --role=roles/iam.serviceAccountTokenCreator
# Optional, so playback also works from your local dev server (dev.bat sets SIGNING_SERVICE_ACCOUNT):
gcloud iam service-accounts add-iam-policy-binding $SA \
  --member=user:<YOUR_GOOGLE_ACCOUNT> --role=roles/iam.serviceAccountTokenCreator
```
- **Risk:** low. This lets the service account create tokens and signatures for itself only.
- **Rollback:** `remove-iam-policy-binding` with the same arguments.
- **Cost:** $0.

### S3. Rotate the database password (it's in git history)
Do S3 and S4 together, back to back.
```bash
# 1) new value straight into Secret Manager (never displayed)
python3 -c "import secrets,sys;sys.stdout.write(secrets.token_urlsafe(32))" \
  | gcloud secrets versions add db-password --data-file=-
# 2) apply the same value to the DB user (substitution: the value is not echoed)
gcloud sql users set-password postgres --instance=leumeah \
  --password="$(gcloud secrets versions access latest --secret=db-password)"
```
- **Risk:** the running revision keeps working through its open pooled connections. New connections fail until S4 deploys, which is minutes.
- **Rollback:** `gcloud secrets versions enable <old-version>` and set the old password back (not recommended; it's compromised).
- **Afterwards:** disable, don't destroy, the old version: `gcloud secrets versions list db-password`, then `gcloud secrets versions disable <old>`.
- **Local dev:** update `core/adapters/db.json` without displaying the value:
  `python -c "import json,subprocess as s;p='core/adapters/db.json';d=json.load(open(p));d['db']['password']=s.check_output(['gcloud','secrets','versions','access','latest','--secret=db-password'],text=True,shell=True);json.dump(d,open(p,'w'),indent=2)"`
- **Cost:** $0.

### S4. Deploy the safeguards
```bash
redeploy.bat        # now passes --set-secrets DB_PASS=db-password:latest,SECRET_KEY=flask-secret-key:latest
```
(Or the equivalent `gcloud run deploy bachataai --source . ...` line from `redeploy.bat` in Cloud Shell.)
- On boot, **migration 020 clears all `password_plain` values** (approved data change: credentials only, no user content) and 021 is a no-op.
- **Everyone is logged out** (new session key).
- ⚠️ **The deploy uses the working tree**, including your **uncommitted Lab tab and `/testing` page** (both admin-only). Decide in D3 whether to include them.
- **Rollback:** `gcloud run services update-traffic bachataai --to-revisions=<previous>=100`. The previous revision still has the old hard-coded key and the old DB password, so a rollback after S3 needs the old password re-enabled. Avoid it.
- **Cost:** none beyond the normal build.

### S5. Reset credentials (in the app, minutes after S4)
1. Log in as `admin` (old password: last time it'll work) → **Control → Admin → edit `admin` → set a new strong password**. It's now stored hash-only.
2. Create or reset **Kevin's** account the same way (role `admin` or `user`, your choice). Share his password out-of-band, for example over a password manager, not chat or email.
3. Optional: rename the `admin` username to a non-obvious one.
- Alternative without the UI: `python -m scripts.set_password <username> [--create-admin]` through the Cloud SQL Auth Proxy (prompts; prints nothing).

### S6. Verify playback, then close the bucket
1. In the app: open a video, a thumbnail and the pose overlay. In the browser's Network tab, `/media/video/<id>` should return **302** to a URL containing `X-Goog-Signature`.
2. Then:
```bash
gcloud storage buckets get-iam-policy gs://bachataai-videos      # note any allUsers / allAuthenticatedUsers
gcloud storage buckets remove-iam-policy-binding gs://bachataai-videos \
  --member=allUsers --role=roles/storage.objectViewer             # adjust to what the policy shows
gcloud storage buckets update gs://bachataai-videos --public-access-prevention
```
3. Verify: an anonymous `curl -s -o /dev/null -w "%{http_code}" "https://storage.googleapis.com/bachataai-videos?max-keys=1"` returns **401/403**. Playback, thumbnails, pose overlay, analysis and move search still work in the app.
- **Unaffected:** the GPU service and all server-side access use service-account credentials.
- **Rollback (if playback breaks):** `gcloud storage buckets update gs://bachataai-videos --no-public-access-prevention`, then re-add the removed binding.
- **Cost:** $0.

### S7. (Recommended, $0) Check database network exposure, read-only
```bash
gcloud sql instances describe leumeah --format="yaml(settings.ipConfiguration.authorizedNetworks,settings.ipConfiguration.ipv4Enabled)"
```
If it lists `0.0.0.0/0` or any range you don't recognise, **ask before changing**. Removing it breaks direct local connections (the Cloud SQL Auth Proxy replaces them).

### S8. (Optional, $0) One-off look at the last 30 days of requests
```bash
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="bachataai" AND (httpRequest.requestUrl:"/api/account" OR httpRequest.requestUrl:"/api/admin" OR httpRequest.requestUrl:"/control")' \
  --freshness=30d --format="table(timestamp,httpRequest.requestMethod,httpRequest.requestUrl,httpRequest.remoteIp,httpRequest.status)" > ~/paso_access_review.txt
```
Check for IP addresses that aren't yours or Kevin's. (The anonymous bucket listing isn't logged by default, so assume the old bucket contents may have been copied.)

---

## Decisions needed

| # | Decision |
|---|---|
| D1 | Approve S1–S6 (S7/S8 are read-only) |
| D2 | Run them yourself in Cloud Shell, or install the Google Cloud CLI on this machine so I can run them while you watch |
| D3 | S4 deploys the working tree: **include** your uncommitted Lab tab and `/testing` page, or should I deploy from a clean checkout of only the security changes? |
| D4 | Kevin's role: `admin` or `user` |
| D5 | Is `github.com/kchen123/BachataAI` public, or has it ever been? (After S3 the leaked DB password is useless; history purge can stay deferred.) |

## Acceptance checks
- [ ] App starts on Cloud Run with `SECRET_KEY` from Secret Manager; old sessions invalid
- [ ] `admin` and Kevin log in with new passwords; `password_plain` is NULL for all rows
- [ ] A user without admin rights gets 403 on `/api/admin/*` and cannot change their own role
- [ ] Playback, thumbnails and pose overlay work through `/media/...`; the bucket returns 401/403 anonymously
- [ ] GPU service still returns 403 anonymously; analysis works from the app
- [ ] Old DB password rejected; old secret version disabled
