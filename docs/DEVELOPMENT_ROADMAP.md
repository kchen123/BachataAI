# PASO: Development Roadmap (Prototype Phase)

**Revised:** 7 December 2026. This replaces the earlier launch-oriented roadmap.
**Context:** a private, pre-commercial prototype used by the two founders. The goal is a **highly functional, differentiated prototype as fast as reasonably possible**, on the existing Flask + Cloud Run + Cloud SQL + GCS + GPU pose-service stack, with no UI redesign and no new recurring infrastructure unless approved.
**Deferred launch work** (managed authentication, staging, billing, compliance, enterprise security): `PRE_LAUNCH_CHECKLIST.md`.

Durations are rough estimates for one engineer with AI assistance. They are not commitments.

---

## M0: Minimum safeguards (in progress)

Code is complete and tested on branch `security/minimum-safeguards`. The production steps await approval (`security/MINIMUM_SAFEGUARDS_RUNBOOK.md`):
- Rotate the session signing key and the DB password
- Remove default admin credentials and plaintext passwords
- Block privilege escalation; admin-only endpoints guarded
- Private bucket with ownership-checked, short-lived signed URLs (playback preserved)
- Secure access for both founders

**Exit:** runbook acceptance checks pass.

---

## Product milestones (in priority order)

### M1: Advanced pose and movement intelligence (~3–4 weeks)
*Better raw signal makes every later feature better.*
- **Benchmark harness:** a small founder-recorded golden set (20–30 clips, with consent) covering turns, dips, close embrace, side and back angles. Metrics: keypoint confidence, identity swaps, jitter, quality-gate pass rate.
- **Pose model evaluation:** current YOLO26x against permissively licensed candidates (e.g. the RTMPose/RTMO/RTMW family; confirm each checkpoint's licence), including **whole-body models with foot keypoints**. No model replacement without approval.
- **Tracking:** optimal assignment (Hungarian) plus appearance cues (clothing colour) plus lead/follow continuity, so dancers don't swap identity during turns.
- **Zero-lag smoothing** (offline forward-backward or One-Euro) instead of the current EMA, which lags and would bias beat timing.
- **Server-side movement metrics module** (`core/movement/`): joint angles, velocities, weight-shift, posture, body isolation, ported from browser JS so later AI features can use them.
- **Quality gate:** per-video confidence plus filming tips when the data is poor.
- **Enablers (low cost, no new infrastructure):** batched GPU inference (faster, cheaper); pose results cached by video hash and config version, so experiments don't recompute; a compact pose file format.

### M2: Professional dance video playback and analysis (~2–3 weeks)
*Uses the existing player and styles; adds controls, no redesign.*
- Frame-accurate stepping, slow motion (0.25–1×), A–B loop, mirror mode, keyboard shortcuts
- Skeleton and metric overlays toggled per dancer (lead/follow), joint-angle readouts at the playhead
- Timeline markers and notes on moments
- 720p playback proxies (faster seeking, lower egress); compact pose streaming
- Side-by-side and overlaid playback of two clips (the base for M6)

### M3: Footwork tracking and movement segmentation (~3–4 weeks)
- Foot keypoints (from the M1 model decision) → **step events**, weight transfer, the bachata **tap/hip accent**
- Step-pattern recognition: basic, side, box, cross-body footwork
- Segmentation of a dance into **phrases and move segments** (pose-only first, refined by beats in M4)
- Footwork timeline under the video

### M4: Musicality and beat-synchronised movement analysis (~4 weeks)
- Audio extraction, song fingerprint (results reused per song), beat and downbeat tracking (licence-checked models)
- **1–8 count overlay** on playback; bachata count mapping (tap on 4 and 8)
- **Step-to-beat timing:** early/late bias and consistency per section, expressed in counts
- Section detection (*derecho*, *majao*, *mambo*, breaks) and whether the dancer marked the breaks
- A small founder-annotated bachata beat set for evaluation

### M5: Latin dance knowledge engine and multimodal LLM (~4 weeks, starting alongside M4)
- **Knowledge engine:** a structured bachata knowledge base: move taxonomy, technique principles, common errors and drills, musicality concepts, terminology (sensual / dominican / moderna). Sources must be original or licensed.
- **Provider-agnostic LLM gateway** (one interface; model IDs in config; token and cost logging; prompt caching where supported)
- **Grounded analysis:** the LLM receives a structured bundle (M1–M4 metrics, steps, timing, quality flags) plus selected keyframes; every statement must trace back to the bundle
- An evaluation set of founder- and instructor-written "ideal feedback" for ~50 clips

### M6: Instructor-versus-student comparison (~3 weeks)
- Upload or select an instructor reference; **DTW time-alignment** to the student's attempt (existing move-matching code)
- Per-segment differences: joint angles, footwork, timing against the beat grid, body movement
- Synchronised side-by-side and ghost-overlay playback; an LLM summary of the top differences
- Reference content must be the founders' own or used with permission

### M7: Personal dance repertoire and retention (~3 weeks)
- Tag moves in your videos (taxonomy from M5); personal move library; find variations in your own library
- Progress history per skill (timing, footwork, posture) across sessions
- Spaced-repetition practice prompts ("you haven't danced X in 3 weeks")

### M8: Personalised AI coaching and practice plans (~3 weeks)
- Coach conversation over your history (M7) and latest analysis
- Weekly practice plans and drills targeted at measured weaknesses; re-measure on the next upload

### M9: Jack & Jill competition preparation (~2–3 weeks)
- Random-song practice sessions (adapting to unfamiliar music)
- Consistency across runs; a judge-style rubric (timing, connection, musicality, styling, variety) built from M1–M6 metrics
- A "competition in N weeks" plan

### M10: Global Latin dance trends, entertainment and reality-show intelligence (~ongoing)
- Trending songs (with BPM and structure from M4), events, artists, notable performances and dance-show coverage, summarised by the LLM gateway
- **Can run earlier as a lightweight parallel workstream** (curated content, near-zero engineering) for brand building
- Uses only properly licensed or linked content (no rehosting of broadcast or social media video)

---

## Sequencing and parallelism

```
M0 ▓
M1   ▓▓▓▓
M2     ▓▓▓            (overlaps M1 end; player work is independent)
M3         ▓▓▓▓
M4           ▓▓▓▓     (audio pipeline independent of M3)
M5             ▓▓▓▓   (knowledge base authoring can start any time)
M6                 ▓▓▓
M7                   ▓▓▓
M8                     ▓▓▓
M9                       ▓▓▓
M10  ░░░░░░░░░░░░░░░░░░░░░░░░  lightweight parallel content track
```

## Principles for this phase
- Every milestone ships something the founders can **use on real practice videos**.
- Measure before claiming: each AI feature has a small evaluation set and honest results.
- Reuse what exists (DTW matching, 3D features, role labelling, the player) before writing new code.
- Cache expensive results (pose by video hash, audio by song) to keep iteration fast and cheap.
- Keep founder data private; no training on videos without explicit consent; no unlicensed reference content.

## Immediate next steps (M1 preparation)
1. Approve and run the M0 production steps.
2. Choose 20–30 practice clips for the golden set (your own or Kevin's, or clips you have permission to use; not the quarantined Instagram imports).
3. I'll add the benchmark harness and server-side movement-metrics module (pure Python, unit-tested), then batched inference and pose caching, then the tracker improvements, each on its own branch with before/after results on the golden set.
