# PASO: AI Strategy

**Thesis:** PASO's advantage isn't any single model. It's a **dance-specific stack**: perception (pose) → music (beats and phrasing) → understanding (steps, moves, timing) → language (coaching). Each layer is grounded in the one below, and expensive layers are cached aggressively.

---

## 1. Layered AI stack

```
L4  Language & reasoning   Coach · Arena judge · Academy feedback        Claude (API)
L3  Dance understanding    steps · moves · timing score · style metrics   own models + rules
L2  Music understanding    beats · downbeats · 8-count phrases · sections audio models
L1  Perception             2D pose (+feet) · tracking · lead/follow       GPU pose model
L0  Media                  decode · proxy · audio extract · fingerprint   ffmpeg / CPU
```

**Rule:** a higher layer never looks at raw pixels or audio when a lower layer's structured output will do. This keeps the coach factual (it cites metrics), cheap (text tokens instead of video) and testable.

---

## 2. Layer 1: Perception

### Current state
YOLO26x-Pose: COCO-17 keypoints, batch size 1, hand-written greedy tracker, EMA smoothing. Good accuracy, but there's no foot detail, the AGPL licence carries risk, and tracking swaps identities during turns.

### Recommendations
| # | Action | Why | Phase |
|---|---|---|---|
| P1 | **Resolve licensing.** Either an Ultralytics Enterprise licence, or benchmark an Apache-2.0 alternative (the RTMPose/RTMO/RTMW family from OpenMMLab's MMPose; confirm the licence of each checkpoint) | Commercial blocker (`SECURITY_AND_PRIVACY.md` L2) | 0–1 |
| P2 | **Batch inference** and a decode thread | 2–4× throughput; directly lowers cost per minute | 1 |
| P3 | **Foot keypoints** (heel, big toe, small toe) through a whole-body or Halpe-26-style model | The bachata tap, weight transfer and footwork are central to the dance; COCO-17 stops at the ankle | 2 |
| P4 | **Better tracking:** Hungarian assignment plus appearance cues (clothing colour histogram) and lead/follow role continuity | Partner turns cause identity swaps that corrupt every downstream metric | 2 |
| P5 | **Quality gate:** per-video confidence (visible-keypoint ratio, occlusion rate, camera angle). Below a threshold, tell the user how to re-film instead of giving bad feedback | Honest AI (product principle 3) | 1 |
| P6 | **Smoothing without lag:** replace the one-way EMA with a zero-phase filter (forward-backward) or a One-Euro filter, since processing is offline anyway | EMA delays joint positions, which biases timing-to-beat scores late | 2 |
| P7 | **3D lifting** (wire up the existing `pose_3d.py` first; consider learned 2D-to-3D lifting later) | View-invariant comparison between users who film from different angles | 3 |

### Evaluation
- Build a **PASO-Pose-100** golden set: 100 short clips covering lighting, camera angles, turns, dips and close embrace. Instructors label 20 frames per clip, including feet.
- Metrics: PCK@0.05 per joint group; identity-swap rate per minute; % of frames passing the quality gate.
- Every model or config change is benchmarked against this set before release.

---

## 3. Layer 2: Music (new; the biggest differentiator)

### Capabilities
| Capability | Output | Use |
|---|---|---|
| Audio extraction and **fingerprint** | Chromaprint-style ID | Song identification and **cache key** for all audio work |
| **Beat and downbeat tracking** | Beat timestamps with confidence; BPM curve | Count overlay, timing score |
| **Bachata count mapping** | Each beat labelled 1–8, with the tap/accent beats (4 and 8) | Feedback in counts: "you're early on 4" |
| **Phrase and section detection** | Intro, verse, chorus, *derecho*, *majao*, *mambo*, breaks | Musicality coaching: "you didn't mark the break at 1:42" |
| (Later) **Source separation** | Bongo, güira, bass, requinto, vocal stems | Instrument-aware musicality: "match the bongo accents in the *mambo*" |

### Candidate tools (to benchmark; check each licence for commercial use)
- Beat and downbeat: modern neural beat trackers (for example *Beat This!*), BeatNet, madmom. **Note:** some popular beat-tracking model weights are licensed for non-commercial use only. Check every one.
- Source separation: Demucs-family models (GPU; about 10–30 s per song on an L4).
- Fingerprinting: Chromaprint/AcoustID (check service terms for commercial volume) or a self-hosted fingerprint index.

### Bachata-specific modelling
General beat trackers are trained mostly on pop and electronic music. Bachata has syncopated güira patterns and tempo changes between sections. Plan for:
1. A **bachata evaluation set** of 50–100 songs annotated with beats, downbeats and section changes by dancers and instructors.
2. **Fine-tuning or post-processing** of the beat tracker on that set if its F-measure falls short (target ≥ 0.9 on beats and ≥ 0.8 on downbeats).
3. Using the dance itself as a weak label: the steps of good dancers align to beats. Aggregate pose-derived step times across many videos of the same song to refine its beat grid.

### Linking dance to music
- **Step detection** from ankle and foot keypoints (vertical velocity minima, weight-transfer events).
- **Timing score** = distribution of step-to-beat offsets (mean bias, plus spread for consistency) per section. Report it in milliseconds *and* musical language ("slightly late, consistent").
- **Tap and accent detection** on beats 4 and 8 (hip or foot accent), the bachata signature.

---

## 4. Layer 3: Dance understanding

| Capability | Approach | Phase |
|---|---|---|
| Body-movement metrics (isolation, body waves, hip motion, frame, posture) | Rules over keypoints; already partly implemented in the browser. Move them server-side into `shared/pose` so Coach can use them | 1–2 |
| Partner metrics (distance, frame stability, connection, mirroring/sync between lead and follow) | Two-person keypoint relationships; role-aware | 2–3 |
| **Move segmentation and recognition** | Stage 1: the existing DTW search, restricted to the user and a reference library. Stage 2: a learned **segment embedding** (a small temporal encoder over pose features, trained contrastively on instructor-labelled segments plus user tags) stored in pgvector | 2–3 |
| Move taxonomy | A curated bachata vocabulary (about 150 moves to start) with aliases, maintained with instructor partners | 2 |
| Style classification (sensual / dominican / moderna) | Classifier on embeddings plus music features | 3 |
| Scoring rubrics | Transparent, versioned rubrics (timing, posture, footwork, body movement, connection, musicality) built from L1–L3 metrics. **No black-box single score.** | 2 |

**Data flywheel.** User tags in Repertoire ("this is a *hammerlock turn*"), coach-correction acceptance, and instructor reviews become labelled training data, **only with explicit training consent**.

---

## 5. Layer 4: Language and reasoning (Coach, Arena, Academy)

### Design
- **Grounded generation.** The coach receives a structured *analysis bundle* (JSON): metrics, timing scores per section, detected moves, quality-gate flags, the user's level and goals, and recent history. It may cite only what is in the bundle.
- **Tools, not raw dumps.** For follow-up questions the coach gets read-only tools (`get_metric(section, joint)`, `get_moves(range)`, `get_beat_alignment(range)`, `get_reference_clip(move)`) scoped to the requesting user's own data.
- **Multimodal on demand.** Send 4–8 keyframes (at moments the metrics flagged) only for "deep review" requests or when a metric is ambiguous. Never send full videos by default.
- **Safety and tone.** The system prompt enforces technique-only feedback (no body-shape comments), encouragement, uncertainty when the quality gate is low, and an instructor-friendly vocabulary.

### Model routing (Claude)
| Task | Model | Rationale |
|---|---|---|
| Classifying user intent, short follow-ups, labelling help, Pulse summarisation | **Claude Haiku 5.5** (`claude-haiku-5-5`) | High volume, latency-sensitive, very cheap |
| Standard coach report and conversation | **Claude Sonnet 5.5** (`claude-sonnet-5-5`) | Best balance of quality and cost for reasoning over structured metrics and keyframes |
| Pro "deep review", Arena judge-style evaluation, curriculum design | **Claude Opus 5.5** (`claude-opus-5-5`) | Hardest reasoning; low volume, high value |
| Batch, non-interactive generation (weekly progress digests, Pulse) | Any of the above through the **Batch API** (50% discount) | Not time-sensitive |

Pricing assumptions used in `UNIT_ECONOMICS.md` come from Anthropic's published pricing (checked 7 December 2026): Haiku 5.5 $0.10/$0.50, Sonnet 5.5 $2/$10, Opus 5.5 $4/$20 per million input/output tokens. Cache reads cost 0.05× the input price on Sonnet and Opus 5.5 and 0.1× on Haiku 5.5.

### Evaluation
- A **Coach eval set:** 200 analysis bundles with instructor-written "ideal top-3 corrections".
- Automated checks: every claim maps to a metric in the bundle (no hallucinated observations); no prohibited content; reading level; correct use of bachata vocabulary.
- An LLM-as-judge rubric (using a model one tier up), calibrated against instructor ratings on a 50-item subset.
- Online: correction-helpfulness thumbs, drill completion rate, and the next-video improvement on the targeted metric. **Improvement on the targeted metric is the metric that matters.**

---

## 6. Inference caching and reuse

| Layer | Cache key | Expected hit rate | Notes |
|---|---|---|---|
| Pose | video sha256 + model/config version | Low to medium (re-uploads, shared clips, re-runs, instructor demo videos used by many students) | Also lets re-runs with different *display* settings skip the GPU entirely |
| Features and metrics | pose key + code version | High | Recomputed only on code changes |
| **Beat grid, sections, stems** | **audio fingerprint** + model version | **High.** The bachata repertoire people practise to is concentrated in a few hundred popular songs | The biggest cache win. Pre-warm with the top 500 songs |
| Reference library embeddings | segment + encoder version | ~100% after the first computation | Reference content is static |
| Coach system prompt, rubric, bachata glossary, few-shot examples | Prompt caching (stable prefix of about 6–10k tokens) | ~100% across a user's session | Cache reads are 5–10% of the base input price |
| Coach report per analysis | metrics key + prompt version + model | ~100% on re-open | Regenerate only when versions change |
| Weekly digests and Pulse | n/a | n/a | Use the Batch API |

**Policy:** cache hits are still recorded in `usage_events` for analytics, but **quota consumption on a hit is a product decision**. Recommendation: charge pose minutes only for unique videos per user, so re-runs and settings changes are free. This removes a common support complaint.

---

## 7. Build vs buy

| Capability | Decision |
|---|---|
| 2D pose model | **Buy/adopt** (licensed or Apache-2.0 open model); fine-tune later |
| Tracking, step detection, metrics, rubrics | **Build.** This is the core IP |
| Beat tracking | **Adopt** an open model; **build** the bachata adaptation and evaluation set |
| Source separation | **Adopt** |
| Move embeddings and taxonomy | **Build.** Core IP; a data moat |
| LLM | **Buy** (Claude API). Build prompts, tools, the evaluation set and guardrails |
| Video transcode | Adopt (ffmpeg in a CPU job) |

---

## 8. AI risks

| Risk | Mitigation |
|---|---|
| Wrong feedback damages trust | Quality gate; confidence shown in the UI; metrics-grounded coach; instructor-labelled evaluation sets |
| Model licence violations | Licence register per model and checkpoint, reviewed before production use |
| Cost blow-up (LLM loops, long videos) | Per-user daily LLM budget; maximum video duration by tier; queue caps; caching |
| Bias (body types, skin tones, clothing, lighting) | Diverse golden set; per-segment accuracy reporting |
| Privacy (sending faces to third-party APIs) | Keyframes only on deep review, with disclosure; check provider data-retention terms; optional face blur on keyframes |
| Distribution shift (new styles, salsa) | Versioned artefacts; per-style evaluation sets before expanding |
