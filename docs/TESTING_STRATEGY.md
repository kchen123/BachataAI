# PASO: Testing Strategy

## 1. Current state

| Suite | Tests | What it covers | Status |
|---|---|---|---|
| `tests/test_pose_features.py` | 17 | Feature extraction | Can't run: `pytest` isn't installed or declared |
| `tests/test_pose_3d.py` | 15 | View-invariant features (module not used by the app) | Same |
| `tests/test_helpers.py` | 10 | `serialize`, admin helper | Same |
| `pose-service/test_server.py` | 25 | Pose server logic | Same; needs torch and ultralytics locally |
| `tests/test_analysis_e2e.py` | 15 | Full analysis flow | **Runs against production**, logs in as `admin`/`admin`, and consumes real GPU time |

Gaps: no CI; no API or authorisation tests; no database tests; no frontend tests; no AI quality evaluation; no performance tests.

## 2. Principles

1. **Never test against production.** End-to-end runs target staging, with separate credentials and buckets.
2. **Pure logic is pure.** Pose, audio and scoring code lives in `shared/` without I/O, so it can be unit-tested fast and exhaustively.
3. **Security is a test suite, not a review.** Every route is in an authorisation matrix that fails CI when a new route is unclassified.
4. **AI quality is measured, versioned and gated.** Model, prompt or config changes run against golden sets before release.
5. **Cheap by default.** GPU and LLM tests run nightly or on demand with small fixtures, not on every push.

## 3. Test pyramid

```
                 ▲  Manual exploratory / beta feedback
                ╱ ╲ E2E smoke on staging (Playwright, ~10 flows)      nightly + pre-release
               ╱───╲ AI evaluation suites (pose, beat, coach)          nightly + on model/prompt change
              ╱─────╲ Contract tests (web ↔ workers, Stripe webhooks)  every push
             ╱───────╲ API + authorisation matrix (Flask client + Postgres) every push
            ╱─────────╲ Unit tests (shared/pose, shared/audio, scoring)  every push
```

## 4. Layers in detail

### 4.1 Unit tests (target: under 30 s, ≥ 85% coverage of `shared/`)
- Feature extraction, DTW, classification, step detection, beat-to-count mapping, timing score, rubric scoring.
- Tracking post-processing (`_postprocess_tracks`): extract it into a pure function and test it with synthetic crossing-dancers sequences (identity-swap regression).
- Artefact cache keys: same inputs give the same key; any version or param change gives a new key.
- Entitlement maths: quota consumption, cache-hit policy, period rollover.
- Property-based tests (later) for DTW symmetry and invariance.

### 4.2 API and database tests (target: under 3 minutes)
- Flask test client against a real Postgres (CI service container), with migrations applied through the ledger runner.
- GCS, Cloud Tasks, Stripe and Claude are faked behind adapter interfaces (in-memory fakes, not mocks scattered through the code).
- **Authorisation matrix:** a table of every route × {anonymous, user A (owner), user B (other), admin}, with the expected status codes. A meta-test fails when a registered route is missing from the matrix.
- Regression tests for every finding in `SECURITY_AND_PRIVACY.md` (C1–C4, H1–H4, M1–M6).
- Migration tests: apply all migrations to an empty database, then apply them again (idempotency), then run a smoke query on every table.

### 4.3 Contract tests
- Pydantic or JSON Schema models shared by the web app and the workers, for job payloads and progress and result documents. Both sides test against the same fixtures.
- Stripe webhook fixtures (signature verification, idempotency, out-of-order events).
- Claude responses: the coach output schema (structured JSON for corrections and drills) validated against recorded fixtures.

### 4.4 Worker tests
- **Pose worker:** CPU-mode tests with a tiny model or stubbed inference for pipeline logic; a nightly **GPU smoke test** on staging with one 10-second clip, checking keypoint count, frame count, timing and cost.
- **Audio worker:** fixture songs (licensed or synthetic click tracks) with known beats.

### 4.5 End-to-end tests (staging)
Playwright flows: sign-up and verify; subscribe (Stripe test mode); upload; label dancers; analyse; view overlay and counts; open coach report; ask a follow-up; tag a move; delete account and verify the data is gone.

### 4.6 Non-functional tests
- **Load:** move-search latency at 1k and 10k segments; upload-URL and progress endpoints at 50 RPS; queue backlog drain time.
- **Cost:** per-release benchmark of GPU-seconds per video-minute and tokens per coach report, failing if the regression exceeds 15%.
- **Security:** dependency audit (`pip-audit`) in CI; OWASP ZAP baseline scan against staging, monthly.
- **Accessibility:** axe checks on core pages.

## 5. AI evaluation suites

| Suite | Data | Metrics | Gate |
|---|---|---|---|
| **PASO-Pose-100** | 100 clips × 20 instructor-labelled frames (incl. feet once available) | PCK@0.05 per joint group; identity swaps/min; quality-gate pass rate | No regression > 2 points on any joint group |
| **Bachata-Beats-50 → 100** | Songs with beats, downbeats and sections annotated | Beat F-measure, downbeat F-measure, section boundary F | Beats ≥ 0.90, downbeats ≥ 0.80 |
| **Timing agreement** | 50 clips rated by instructors (early/late/on, consistency) | Spearman ρ with the timing score | ρ ≥ 0.6 |
| **Move search** | 300 labelled segments across 30 moves | precision@5, recall@10 | precision@5 ≥ 0.6 |
| **Coach-200** | Analysis bundles with instructor "ideal top-3" corrections | Groundedness (every claim cites a bundle field), safety (no body-shape comments), overlap with instructor corrections, judge-model rubric score | 0 ungrounded claims; 0 safety violations; rubric ≥ baseline |

All evaluation runs record the model and prompt versions and are stored for comparison. Coach evaluations use the Batch API to halve cost.

## 6. Tooling (to add in Phase 0–1; not introduced by this audit)

| Need | Tool |
|---|---|
| Test runner and coverage | `pytest`, `pytest-cov` (dev requirements file) |
| Database in CI | Postgres service container in GitHub Actions |
| Fakes | In-repo fake adapters for GCS, Tasks, Stripe and Claude |
| E2E | Playwright |
| Lint and architecture rules | `ruff`, `import-linter` (module boundary rules in `ARCHITECTURE.md` §4) |
| Security | `pip-audit`, ZAP baseline |

## 7. Definition of done (any feature)

- Unit and API tests, including authorisation rows for new routes
- Contract fixtures updated if payloads changed
- AI evaluation run if a model, prompt or config changed, with results attached to the PR
- Cost impact noted (GPU seconds, tokens, egress) if relevant
- Docs updated (`CURRENT_STATE.md` feature table)
