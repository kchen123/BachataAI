# Step 0.1: Immediate Production Containment Plan

> **Superseded (7 Dec 2026)** by `MINIMUM_SAFEGUARDS_RUNBOOK.md`, after the scope was narrowed to a private two-founder prototype. The findings below remain valid. The enterprise-grade items are tracked in `docs/PRE_LAUNCH_CHECKLIST.md`.

**Status:** proposed. **Nothing in this plan has been run against production.** Each action needs explicit approval (§6).
**Prepared:** 7 December 2026
**Handling:** this document deliberately contains no passwords, tokens or secret values. Commands that create or rotate secrets generate them in memory or prompt for them, and never echo them.

---

## 1. What was verified (read-only, 7 Dec 2026)

| Check | Method | Result |
|---|---|---|
| Web app reachable without auth | `curl` HTTP status on `/login` | **200: public** |
| GPU pose service reachable without auth (both URLs) | `curl` HTTP status on `/health` | **403: protected by IAM ✅** |
| Bucket `bachataai-videos` **listable** anonymously | `curl` HTTP status on the XML and JSON list APIs (bodies discarded unread) | **200: anyone can enumerate and download every object** (videos, thumbnails, pose JSON, features, configs, model weights, anime outputs) |
| DB credentials in git history | `git log` / `git show` on `core/adapters/db.json` (key names only) | **Committed** in `cb2f041` (9 Sep 2026) and again in `fa4a12d` and `3b7d15e`; untracked in `5cdafba`. Still in history. Contains `host`, `port`, `dbname`, `user`, `password` |
| Committed DB host | Classified only | **Public IP address** |
| Committed DB user | Classified only | **`postgres` (superuser)** |
| DB password rotated since commit? | Local file compared with committed version (boolean only) | **Not rotated locally.** Production uses Secret Manager `db-password`; whether that value matches is unknown |
| Repo visibility (`github.com/kchen123/BachataAI`) | `gh` not installed | **Unknown: needs your confirmation** |
| Cloud Run, Cloud SQL and IAM configuration | `gcloud` not installed on this machine | **Not inspected.** See §3 for the read-only commands to run |

### New findings from this step
| ID | Severity | Finding |
|---|---|---|
| **C5** | Critical | The production DB superuser password (`postgres`) sits in git history, unrotated, for a Cloud SQL instance with a **public IP**. Whether it's reachable depends on the instance's authorised networks (a connection attempt from this machine timed out, which suggests it is restricted; not yet confirmed) |
| **C6** | Critical | The bucket is **publicly listable**, not just publicly readable. Unguessable UUID object names give no protection |

### Compromise assumptions (as instructed)
Treat these as **compromised**: the Flask session key (`bachata-dev-key`), the `admin` password, every plaintext password in `users.password_plain`, the `postgres` DB password, and every object in the bucket (treat it as already copied).

---

## 2. Containment strategy

**Order of operations:** preserve evidence → cut public access → rotate credentials → verify → hand over to Steps 0.3/0.4 for permanent code fixes.

The key idea: **a single ingress lockdown (A2) neutralises the application-level vulnerabilities at once** (C1–C4, H1, H2, H4, session forgery), because nobody outside can reach the app any more. Code fixes follow in Step 0.3 without time pressure. The bucket (C6) and the database (C5) are reachable *without* going through the app, so they need their own actions.

---

## 3. Phase A0: read-only assessment (run first; changes nothing)

`gcloud` isn't installed here. Either install the Google Cloud CLI on this machine and authenticate (`! gcloud auth login`), or run these in **Cloud Shell**. All of these are read-only.

```bash
P=leumeah; R=us-central1

# Who can invoke the services?
gcloud run services get-iam-policy bachataai       --region $R --project $P
gcloud run services get-iam-policy bachataai-pose  --region $R --project $P
gcloud run services describe bachataai --region $R --project $P \
  --format="yaml(spec.template.spec.serviceAccountName,spec.template.spec.containers[0].env,metadata.annotations)"

# Who can read the bucket? Is uniform access / public access prevention on?
gcloud storage buckets describe gs://bachataai-videos \
  --format="yaml(iamConfiguration,versioning,retentionPolicy,softDeletePolicy)"
gcloud storage buckets get-iam-policy gs://bachataai-videos

# Cloud SQL network exposure (look for 0.0.0.0/0 in authorizedNetworks)
gcloud sql instances describe leumeah --project $P \
  --format="yaml(ipAddresses,settings.ipConfiguration,settings.backupConfiguration,databaseVersion)"
gcloud sql users list --instance leumeah --project $P

# Service account privileges (the default compute SA is used by both services)
gcloud projects get-iam-policy $P \
  --flatten="bindings[].members" \
  --filter="bindings.members:1001979371056-compute@developer.gserviceaccount.com" \
  --format="table(bindings.role)"

# Which audit logs exist (GCS data-access logs are OFF by default)
gcloud projects get-iam-policy $P --format="yaml(auditConfigs)"
gcloud logging buckets list --project $P
```

**What to send back:** the outputs, *excluding any env var values* (the `describe` above shows env var names; review before pasting). I'll use them to finalise the exact commands in Phase A.

---

## 4. Phase A: containment actions (each needs approval)

### A1. Preserve evidence (non-destructive; do before anything else)

| Step | Command (sketch) | Notes |
|---|---|---|
| A1.1 Create a locked evidence bucket | `gcloud storage buckets create gs://paso-ir-evidence-20261207 --location=$R --uniform-bucket-level-access --public-access-prevention` then set a **retention policy** of e.g. 365 days | Retention lock prevents deletion, even by mistake |
| A1.2 Export Cloud Run request logs (both services, all available retention) | `gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name=("bachataai" OR "bachataai-pose")' --freshness=400d --format=json > …` then upload to the evidence bucket | Default `_Default` log retention is **30 days**, so export **today** before it ages out |
| A1.3 Export Cloud SQL logs and Admin Activity audit logs | Same, with `resource.type="cloudsql_database"` and `logName:"cloudaudit.googleapis.com%2Factivity"` | Admin Activity logs are kept 400 days |
| A1.4 Log sink for ongoing preservation | `gcloud logging sinks create paso-ir-sink storage.googleapis.com/paso-ir-evidence-20261207 --log-filter='resource.type=("cloud_run_revision" OR "cloudsql_database" OR "gcs_bucket")'` | Future logs are kept beyond 30 days |
| A1.5 On-demand Cloud SQL backup | `gcloud sql backups create --instance leumeah --description "IR pre-containment 2026-12-07"` | **Contains plaintext passwords.** Restrict access; plan its deletion once the investigation closes (needs your approval later) |
| A1.6 Snapshot DB tables relevant to investigation | Read-only SQL: `users` (id, username, role, created_at, updated_at, **excluding password columns**), `user_tiers`, counts per user from `videos`/`analyses` | Exported as CSV to the evidence bucket |
| A1.7 Bucket inventory (names, sizes, created/updated times) | `gcloud storage ls -l -r gs://bachataai-videos/** > inventory.txt` → evidence bucket | Lets us detect later deletions or tampering |
| A1.8 Enable bucket protection against deletion during response | `gcloud storage buckets update gs://bachataai-videos --soft-delete-duration=30d` (and/or `--versioning`) | Non-destructive; small storage cost |

**Investigation queries to run on the exported logs** (results go in a short incident note, not in this repo):
- `PATCH /api/account` requests at any time (privilege-escalation attempts, C1)
- Any `/api/admin/*` or `/control` request from a session that isn't the known admin
- `DELETE /api/videos/*` and `/api/folders/*` (H1 tampering)
- `POST /login`: volume per IP, failures (brute force), and successful `admin` logins from unfamiliar IPs or user agents
- `/api/videos/*/pose-data` and `/find-similar` for video IDs not owned by the caller
- DB snapshot: any user with `role='admin'` other than the intended admin(s); `users.updated_at` close to a `PATCH /api/account` request

**Limitation:** GCS **data-access** logs are off by default, so **anonymous downloads and bucket listings before today almost certainly were not logged.** Assume exposure; you can't rule it out.

### A2. Cut public access to the web app (neutralises C1–C4, H1, H2, H4, session forgery)

| Option | Command | Effect | Recommendation |
|---|---|---|---|
| **A2-a Full lockdown** | `gcloud run services remove-iam-policy-binding bachataai --region $R --member=allUsers --role=roles/run.invoker` | Public gets 403. You reach the app with `gcloud run services proxy bachataai --region $R` (it then serves on `localhost:8080`), authenticated as your Google account | **Recommended now**, if there are no external users who need access this week |
| A2-b Identity-Aware Proxy | Enable IAP on the Cloud Run service; allow-list named Google accounts | Browser access with Google login for named testers | A good follow-up for beta testers; slightly more setup |
| A2-c Ingress restriction | `--ingress=internal-and-cloud-load-balancing` | Needs a load balancer | Not recommended (cost and complexity) |

- **Rollback:** `gcloud run services add-iam-policy-binding bachataai --region $R --member=allUsers --role=roles/run.invoker`
- **Risk:** any real external users lose access until Step 0.3 ships. The landing page also goes offline.

### A3. Close the bucket (C6, H3)

| Step | Command | Effect |
|---|---|---|
| A3.1 | Remove the public grants found in A0 (typically `gcloud storage buckets remove-iam-policy-binding gs://bachataai-videos --member=allUsers --role=roles/storage.objectViewer`, plus any `allUsers`/`allAuthenticatedUsers` bindings or legacy ACLs) | Public listing and downloads stop |
| A3.2 | `gcloud storage buckets update gs://bachataai-videos --public-access-prevention` | Prevents re-publication by mistake |
| A3.3 | (If not already) `--uniform-bucket-level-access` | Disables per-object ACLs |

- **Impact on functionality:** the app stores and plays **public URLs** (`storage.googleapis.com/...`). After A3, **video playback, thumbnails and anime outputs stop loading in the browser** until Step 0.4 (signed URLs). Upload, analysis, the GPU service and pose data are **unaffected**: they use service-account credentials, and pose data is streamed through Flask.
- **Mitigation if playback is needed sooner:** a small Step 0.4 hotfix that issues signed URLs from an owner-checked endpoint, deployed after approval.
- **Rollback:** re-add the binding. Not recommended.
- **No data is deleted.**

### A4. Rotate the session signing secret (C2)
- The key is hard-coded, so **rotating it requires a code change.** Containment comes from A2. The permanent fix ships in Step 0.3:
  1. Create the secret without displaying it: `python -c "import secrets,sys;sys.stdout.write(secrets.token_urlsafe(64))" | gcloud secrets create flask-secret-key --data-file=- --replication-policy=automatic`
  2. Grant the runtime service account `roles/secretmanager.secretAccessor` on that secret only.
  3. The code reads `SECRET_KEY` from the environment and refuses to start in production without it. Deploy with `--set-secrets SECRET_KEY=flask-secret-key:latest`.
- Effect: every existing session, including any forged one, becomes invalid at deploy.

### A5. Administrator and user credentials (C3, C4)
| Step | Action | Notes |
|---|---|---|
| A5.1 | **Reset the `admin` password** with a script **you run** (Cloud Shell or Cloud SQL Auth Proxy). It prompts with `getpass`, hashes with Werkzeug, updates `password_hash`, and sets `password_plain = NULL` for that user. Nothing is printed | I'll provide the script; nothing is echoed or stored |
| A5.2 | **Null all `password_plain` values:** `UPDATE bachata.users SET password_plain = NULL;` | Removes plaintext credentials from the live DB. The column is dropped by a versioned migration in Step 0.3. *This is credential material, not user content*, but it's irreversible outside the A1.5 backup, so **it needs your explicit approval** |
| A5.3 | **Invalidate other users' passwords** (set an unusable hash) and reissue through a reset flow after Step 0.3 | Depends on how many real users exist. **Your decision** |
| A5.4 | Notify affected users that their PASO password may have been exposed and should be changed anywhere it was reused | Recommended if any accounts belong to people other than you; also consider legal notification duties (§5) |
| A5.5 | Stop seeding `admin`/`admin` on startup | Code change in Step 0.3. Until then, keep the `admin` user present (deleting it would trigger re-seeding with `admin`/`admin` on the next boot) |

### A6. Database (C5)
| Step | Action | Risk / rollback |
|---|---|---|
| A6.1 | Check authorised networks (A0). If `0.0.0.0/0` or any broad range exists, **remove it**: `gcloud sql instances patch leumeah --clear-authorized-networks` (or set only your current IP /32 temporarily) | Local development that connects directly to the public IP stops working. Use the **Cloud SQL Auth Proxy** instead. Rollback: re-add the range (not recommended) |
| A6.2 | Rotate the `postgres` password **without downtime**: (1) add a new Secret Manager version of `db-password` generated in memory and piped to `gcloud secrets versions add db-password --data-file=-`; (2) set the same value on the DB user with `gcloud sql users set-password postgres --instance leumeah --prompt-for-password` (or a script reading from Secret Manager); (3) deploy a **new revision** of `bachataai` immediately so `:latest` is re-resolved | Brief window (~1–2 min) where running instances hold the old password: in-flight requests may fail. Old secret versions are **disabled, not destroyed** (evidence) |
| A6.3 | Update your local `core/adapters/db.json` with the new value yourself | The file is git-ignored. Don't paste the value into chat |
| A6.4 (Step 0.3/0.5) | Create a least-privilege `paso_app` DB role for the app; reserve `postgres` for migrations and admin | Reduces the blast radius |
| A6.5 (decision) | **Purge `db.json` from git history** (`git filter-repo`) and force-push | Rewrites history for all clones. Less urgent once rotated. **Needs approval**; if the repo was ever public, assume the value is already copied |
| A6.6 | Verify the instance has automated backups and point-in-time recovery enabled (A0 output) | |

### A7. GPU inference service
- Already returns **403 to unauthenticated callers** ✅. Recommended hardening (Step 0.4):
  1. A dedicated service account for the web app, the only principal with `roles/run.invoker` on `bachataai-pose`.
  2. A dedicated service account for the pose service with bucket-scoped storage roles. Both currently run as the **default compute service account**, which often has project **Editor**; A0 confirms this.
  3. Validate `gcs_bucket` in the pose request body against an allow-list.

### A8. Repository visibility
- **Please confirm** whether `github.com/kchen123/BachataAI` is, or has ever been, public. If it's public now, consider making it private immediately (GitHub settings). The session key and DB password must be treated as published either way.

---

## 5. Legal and notification considerations (for your adviser, not engineering decisions)

Possible personal-data exposure (publicly listable videos of identifiable people; plaintext passwords) may trigger breach-assessment duties. Under UK/EU GDPR, a notifiable breach must be reported to the regulator **within 72 hours of becoming aware**, and users notified if the risk to them is high. Record the time of awareness (this assessment: 7 Dec 2026), the facts above, and the decisions taken. Whether notification is required depends on who the data subjects are (team and test users only, or real members of the public). Please get advice.

---

## 6. Decisions requiring your approval

| # | Decision | Options | Recommendation |
|---|---|---|---|
| D1 | Run Phase A0 read-only assessment | You run it in Cloud Shell, or install the gcloud CLI here and I run it | Either; Cloud Shell is quickest |
| D2 | Evidence preservation A1.1–A1.8 | Approve all / subset | **Approve all, today** (30-day log retention) |
| D3 | Web app ingress | A2-a lockdown / A2-b IAP / keep public | **A2-a now**, IAP later for testers |
| D4 | Close the bucket (A3), accepting a **playback outage** until Step 0.4 | Close now / close with the signed-URL hotfix / keep open | **Close now** |
| D5 | Reset `admin` password (A5.1) | | **Approve** |
| D6 | Null all `password_plain` values (A5.2) after the A1.5 backup | | **Approve** |
| D7 | Other users' passwords (A5.3) and notification (A5.4) | Depends on real user count: **how many accounts belong to people other than you?** | |
| D8 | DB authorised networks and password rotation (A6.1–A6.2) | | **Approve** |
| D9 | Git history purge (A6.5) | Purge / leave (after rotation) | Decide after A8 |
| D10 | Repo visibility (A8) | Confirm public/private | |

---

## 7. Risks of the plan itself

| Risk | Mitigation |
|---|---|
| Lockdown blocks a real user mid-use | Confirm user base (D7); announce maintenance |
| Bucket closure breaks playback | Accepted temporary outage, or the hotfix option in D4 |
| DB password rotation causes errors | Add the secret version first, then rotate, then deploy immediately; out-of-hours |
| Local dev loses DB access | Cloud SQL Auth Proxy (documented in Step 0.5) |
| Evidence backup contains plaintext passwords | Restricted IAM on backups and the evidence bucket; scheduled deletion after the investigation, with approval |
| Destroying evidence by mistake | Evidence first (A1); no deletes in this plan; soft-delete enabled on the bucket |

## 8. Backup and rollback summary

- **Before:** Cloud SQL on-demand backup; bucket inventory; log export; soft delete on the bucket.
- **Every access change has a one-line rollback** (re-add an IAM binding, re-add authorised networks).
- **Secrets:** new versions are added; old versions are **disabled, not destroyed**, until the investigation closes.
- **No user data** (videos, poses, DB rows) is deleted by any step. The only irreversible step is A5.2 (nulling plaintext passwords), which the A1.5 backup covers.

## 9. Estimated cloud cost impact

| Item | Estimate |
|---|---|
| Evidence bucket and log exports | Cents to a few dollars a month (GB scale; retention-locked for 1 year) |
| Log sink (ongoing) | Proportional to log volume; likely < $5/month at current traffic |
| On-demand Cloud SQL backup | About the size of the DB; typically < $1/month |
| Bucket soft delete (30 days) | Pays for deleted objects for 30 days; negligible unless large deletions |
| Ingress lockdown, IAM changes, secret rotation | $0 (Secret Manager: cents) |
| GPU | **Likely lower**: no external traffic can trigger analyses |

## 10. After containment: acceptance checks

- [ ] Anonymous `GET /login` returns 403 (or the IAP login page)
- [ ] Anonymous bucket list and object GET return 401/403
- [ ] GPU `/health` still 403 anonymously; analysis still works through the proxy for the admin
- [ ] Old DB password rejected; app healthy on the new revision
- [ ] `admin` can log in with the new password; `password_plain` is NULL for all rows
- [ ] Evidence bucket populated and retention-locked; sink active
- [ ] Incident note written (timeline, findings, decisions)
