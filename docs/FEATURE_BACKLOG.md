# PASO: Feature Backlog

> **Note (7 Dec 2026):** PASO is now a private founder prototype. **Milestone order is set by `DEVELOPMENT_ROADMAP.md`** (pose intelligence first; billing and launch foundations deferred to `PRE_LAUNCH_CHECKLIST.md`). The scores below remain a reference for weighing individual features.

**How this is prioritised.** Every product feature is scored 1–5 on five criteria and combined with these weights:

| Criterion | Weight | 5 means… |
|---|---|---|
| Dancer value (V) | 30% | Directly makes the dancer better or answers their main question |
| Subscription retention (R) | 25% | Creates a reason to come back weekly or monthly |
| Technical feasibility (F) | 15% | Buildable with today's stack and skills, with low risk |
| Implementation and run cost (C) | 10% | Cheap to build *and* to operate (5 = cheapest) |
| Competitive differentiation (D) | 20% | Hard for generic pose or fitness apps to copy |

`Score = 0.30V + 0.25R + 0.15F + 0.10C + 0.20D` (maximum 5.0)

**Foundations (section 1) are not scored.** They are prerequisites for charging money, and they are done first regardless of score.

Effort sizes: **S** ≤ 1 week, **M** 1–3 weeks, **L** 3–6 weeks, **XL** > 6 weeks (one engineer, with AI assistance).

---

## 1. Foundations (mandatory, Phase 0–1)

| ID | Item | Why | Effort | Phase |
|---|---|---|---|---|
| F-01 | Fix security findings C1–C4, H1–H4 (see `SECURITY_AND_PRIVACY.md` §4) | A privilege-escalation hole, a known session key, plaintext passwords and leaky storage | M | 0 |
| F-02 | Staging environment, CI (tests and lint), pinned dependencies | Tests currently run against production; builds aren't reproducible | M | 0 |
| F-03 | Migration ledger; add the missing `has_pose` migration; stop running migrations on every boot | A fresh database is broken; failures are silent | S | 0 |
| F-04 | Honest marketing: align landing page, tier text and pitch figures with shipped features | Consumer-protection and trust risk | S | 0 |
| F-05 | Sign-up, email verification, password reset (Identity Platform recommended) | Nobody can join without an admin | M | 1 |
| F-06 | Stripe Checkout, Customer Portal and webhooks; `subscriptions` table | No way to charge | M | 1 |
| F-07 | Entitlements and usage ledger (analysis minutes, coach messages); 402 upgrade prompts | Tiers are decorative today | M | 1 |
| F-08 | Cloud Tasks job queue; GPU `max-instances` 2–3; completion callbacks | Fixes the one-at-a-time bottleneck and silent dispatch failures | M | 1 |
| F-09 | Private buckets, signed URLs, complete deletion, data export | Privacy, and a prerequisite for GDPR compliance | M | 1 |
| F-10 | Content-addressed artefacts and compact pose format | The basis of every caching saving | M | 1 |
| F-11 | Observability: structured logs, Error Reporting, cost dashboards, budget alerts | Can't run a paid service blind | S | 1 |
| F-12 | Pose-model licence decision (Enterprise licence or Apache-2.0 swap) | AGPL exposure | S–L | 0–1 |
| F-13 | Extract inline JS into modules; self-host CDN libraries | Maintainability; prerequisite for independent module work | M | 1 |

---

## 2. Scored product backlog

| Rank | ID | Module | Feature | V | R | F | C | D | **Score** | Effort | Phase |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | MU-02 | Musicality | **Step-to-beat timing score** (early/late/consistency per section, in counts) | 5 | 5 | 3 | 4 | 5 | **4.60** | L | 2 |
| 2 | MU-01 | Musicality | **Beat and downbeat grid with 1–8 count overlay** on playback | 5 | 4 | 4 | 4 | 5 | **4.50** | M | 2 |
| 3 | CO-01 | Coach | **Coach v1:** metrics-grounded top-3 corrections plus drills per video; follow-up chat | 5 | 5 | 4 | 3 | 4 | **4.45** | M | 2 |
| 4 | AC-01 | Academy | Bachata Foundations curriculum with Studio-scored drills (with instructor partners) | 5 | 5 | 2 | 3 | 4 | **4.15** | L | 3 |
| 5 | ST-05 | Studio | **Progress history:** scores over time per skill | 4 | 5 | 5 | 5 | 2 | **4.10** | S | 2 |
| 6 | RE-01 | Repertoire | Tag moves in your videos; personal move library; search your own library (existing DTW) | 4 | 4 | 4 | 5 | 4 | **4.10** | M | 2 |
| 7 | IN-01 | Platform | **Instructor tier:** student roster, assignments, review queue | 4 | 5 | 3 | 4 | 4 | **4.10** | L | 3 |
| 8 | RE-02 | Repertoire | Spaced-repetition practice prompts ("haven't danced X in 3 weeks") | 3 | 5 | 4 | 5 | 4 | **4.05** | S | 3 |
| 9 | MU-03 | Musicality | Phrase and section detection (*derecho*, *majao*, *mambo*, breaks) plus musicality feedback | 4 | 4 | 3 | 4 | 5 | **4.05** | L | 2–3 |
| 10 | AR-01 | Arena | Jack & Jill simulator: random song, unseen-music performance, consistency across runs | 4 | 4 | 3 | 4 | 5 | **4.05** | M | 3 |
| 11 | ST-01 | Studio | Reliable analysis plus **quality gate** with filming guidance | 5 | 4 | 4 | 4 | 2 | **3.90** | M | 1 |
| 12 | ST-09 | Studio | Filming guide and pre-upload checks (angle, framing, lighting) | 4 | 4 | 5 | 5 | 2 | **3.85** | S | 1 |
| 13 | PL-02 | Platform | Weekly progress digest email (Batch API) | 3 | 5 | 5 | 5 | 2 | **3.80** | S | 2 |
| 14 | AR-02 | Arena | Judge-style rubric (timing, connection, musicality, styling, variety) | 4 | 3 | 3 | 3 | 5 | **3.70** | M | 3 |
| 15 | ST-07 | Studio | Side-by-side comparison (vs your past self or a reference clip), time-aligned by DTW | 4 | 3 | 4 | 5 | 3 | **3.65** | M | 2 |
| 16 | ST-10 | Studio | Partner metrics: distance, frame stability, lead/follow synchronisation | 4 | 3 | 2 | 4 | 5 | **3.65** | L | 3 |
| 17 | PL-03 | Platform | Mobile-first PWA capture and upload | 4 | 4 | 4 | 4 | 2 | **3.60** | M | 2 |
| 18 | CO-02 | Coach | Pro deep review (multimodal keyframes, Opus) | 4 | 3 | 4 | 2 | 4 | **3.55** | S | 3 |
| 19 | PL-04 | Platform | Onboarding: level, role (lead/follow/both), goals; personalises the coach | 3 | 4 | 5 | 5 | 2 | **3.55** | S | 2 |
| 20 | ST-11 | Studio | Foot keypoints (whole-body model): tap, heel/toe, weight transfer | 4 | 3 | 3 | 3 | 4 | **3.50** | L | 2–3 |
| 21 | PU-01 | Pulse | "Song of the week" with BPM, count map and sections | 3 | 4 | 4 | 4 | 3 | **3.50** | S | 3 |
| 22 | MU-04 | Musicality | Instrument stems (bongo, güira, bass) for instrument-aware musicality | 3 | 3 | 3 | 2 | 5 | **3.30** | L | 4 |
| 23 | EX-01 | Expansion | Salsa (on1/on2): counts, taxonomy, evaluation sets | 4 | 3 | 2 | 3 | 3 | **3.15** | XL | 4 |
| 24 | ST-06 | Studio | 720p playback proxies plus compact pose streaming (performance and cost) | 3 | 3 | 5 | 5 | 1 | **3.10** | S | 1 |
| 25 | ST-08 | Studio | Shareable clip export with overlay (watermarked on Free) | 3 | 2 | 4 | 4 | 2 | **2.80** | M | 3 |
| 26 | CN-01 | Connect | Practice-partner matching and groups | 3 | 4 | 2 | 2 | 2 | **2.80** | XL | 4+ |
| 27 | ST-12 | Studio | 3D viewer for users (productise the admin 3D tab) | 2 | 2 | 4 | 5 | 3 | **2.80** | S | 3 |
| 28 | DI-01 | Discover | Festivals, instructors and competitions directory | 3 | 2 | 4 | 4 | 1 | **2.60** | M | 4 |
| 29 | RE-03 | Repertoire | Style classification (sensual / dominican / moderna) | 2 | 2 | 3 | 4 | 3 | **2.55** | M | 4 |
| 30 | PU-02 | Pulse | News and trends feed | 2 | 3 | 3 | 3 | 1 | **2.30** | M | 4+ |
| 31 | LB-01 | Lab | AIGC anime stylisation | 1 | 1 | 4 | 2 | 2 | **1.75** | n/a | **Park.** Move off the GPU; keep admin-only |

> ST-06 scores low on dancer value but sits in Phase 1 because it is the largest single **cost** lever (streaming egress; see `UNIT_ECONOMICS.md`). Treat it as a foundation item.

---

## 3. Module launch definitions

### Studio v2 (Phase 1–2)
- **In:** secure library, queue-backed analysis, quality gate, proxies, compact pose, progress history, comparison.
- **Done when:** p95 analysis time is under 2× the video duration for clips up to 3 minutes; zero cross-tenant access in the authorisation tests; 80% of analyses pass the quality gate.

### Musicality v1 (Phase 2)
- **In:** audio extraction, fingerprint cache, beat and downbeat grid, count overlay, step detection, timing score.
- **Done when:** beat F-measure ≥ 0.90 on the bachata evaluation set; timing-score agreement with instructor ratings (Spearman ρ ≥ 0.6) on 50 clips.

### Coach v1 (Phase 2)
- **In:** analysis bundle, Sonnet coach report, 3 corrections plus drills, follow-up chat with read-only tools, prompt caching, per-user budget.
- **Done when:** zero ungrounded claims on the 200-item evaluation set; ≥ 70% "helpful" ratings in beta; median cost per report ≤ $0.03.

### Repertoire v1 (Phase 2–3)
- **In:** move taxonomy (about 150 moves), tagging UI, personal library, own-library search, practice prompts.
- **Done when:** search precision@5 ≥ 0.6 on the labelled set; 30% of active users tag at least 3 moves.

### Academy v1 (Phase 3)
- **In:** one curriculum (Foundations 1) co-authored with partner instructors; drills auto-scored by Studio and Musicality.
- **Dependency:** instructor content agreements (revenue share).

### Arena v1 (Phase 3)
- **In:** J&J simulator, rubric scoring, a "competition in N weeks" plan.

### Pulse / Discover / Connect (Phase 4+)
Start Pulse as a *single* "song of the week" card fed by Musicality. Start Discover as a curated listing, ideally a partnership with an existing directory. Defer Connect until trust and safety tooling (reporting, blocking, moderation, age verification) is in place.

---

## 4. Explicitly deferred or rejected

| Item | Reason |
|---|---|
| Native iOS/Android apps | Prove retention on the PWA first |
| Real-time live feedback | Hard technically, low incremental value over recorded practice |
| Public social feed | Moderation burden; off-mission |
| Cross-user move search by default | Privacy; only through an opt-in or licensed reference library |
| Training on user data without consent | Prohibited by the privacy design |
