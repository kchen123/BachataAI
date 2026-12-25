# M1: Advanced Pose & Movement Intelligence

Status: **implemented locally, not deployed** (branch `feature/m1-movement-intelligence`, uncommitted).
Last updated: 2026-12-08.

Production is unchanged. The pose model, GPU service and database schema are all as before.
The benchmark numbers below come from **synthetic** fixtures. They validate the algorithms, not real-world accuracy. No real clips have been benchmarked yet (see "Adding real clips").

---

## 1. What was built

| Area | Where | Status |
|---|---|---|
| Versioned schemas, keypoint layouts, config | `core/movement/schema.py` | Done |
| Confidence gating, gap filling, offline zero-lag smoothing, causal One-Euro filter | `core/movement/smoothing.py` | Done |
| Body-unit normalisation | `core/movement/normalise.py` | Done |
| Offline identity re-tracking, swap detection, continuity | `core/movement/tracking.py` | Done |
| 20 movement metric families (per dancer) | `core/movement/kinematics.py` | Done |
| Events: steps, taps, pivots, turns, pauses, segment candidates | `core/movement/events.py` | Done |
| Partner distance, orientation, sync, relative timing | `core/movement/partner.py` | Done |
| Data quality and reliability flags | `core/movement/quality.py` | Done |
| Pipeline: pose JSON to versioned result | `core/movement/pipeline.py` | Done |
| Compact pose storage, content-addressed cache | `core/movement/storage.py` | Done |
| Pose model adapter interface and candidate registry | `core/movement/models.py` | Done (no model switched) |
| Integration points (LLM, beats, comparison, progress) | `core/movement/integration.py` | Done |
| Synthetic dancers with ground truth | `core/movement/synthetic.py` | Done |
| Benchmark harness and CLI | `core/movement/benchmark.py`, `scripts/movement_benchmark.py` | Done |
| API `GET /api/videos/<id>/movement` | `backend/routers/movement.py` | Done (owner/admin only) |
| Studio player: **Movement** tab, overlays, clickable events | `frontend/src/pages/Studio/MovementPanel.tsx`, `movement.ts`, `useMovement.ts` | Done |
| Synthetic demo scenarios (clearly labelled) | `core/movement/demo.py` | Done |
| Testing page: synthetic demo + real-clip import + annotation | `frontend/src/pages/Testing/`, `backend/routers/testing_lab.py` (admin only) | Done |
| CLI to add an authorised clip to the local benchmark | `scripts/import_benchmark_clip.py` | Done |
| Offline lab (whole app, no cloud, synthetic video) | `scripts/paso_local.py` / `paso_local.bat` (127.0.0.1 only, never deploy) | Done |
| Tests | `tests/movement/*`, `tests/test_movement_api.py`, `tests/test_testing_lab_api.py` | 84 new tests |

The analysis runs on the **stored pose JSON**, so it never re-runs GPU inference. Results are cached in the existing bucket under `movement/v1/`. The cache key combines the pose content hash, config hash, algorithm versions, aspect ratio and roles. This adds no new infrastructure.

### Studio: Movement tab (no redesign)
To open it: turn **Pose** on, then choose **Movement** next to Speed and Angles. It reuses the existing tab, select, button and cell styles. The pose overlay, player, lead/follow assignment and the Speed/Angles tabs are unchanged.
- **Dancer selector:** Lead, Follow or Both (overlaid in role colours). **Metric selector:** about 40 metrics, grouped: movement, every joint angle and angular velocity, shoulder/hip (tilt, facing, twist), posture, isolations, arms, and partner (distance, offset, facing difference, sync).
- **History graph** with a playhead; click to seek. Low-confidence stretches are faded; turns and pauses shaded; segment boundaries dashed. The event strip shows ▲ left-foot steps, ▼ right-foot steps, • taps, ◆ pivots, ↻ turns; clicking near a marker jumps to that event's exact time.
- **Event list:** every step, tap, pivot, turn, pause and segment boundary with time, dancer and details (e.g. "Step L travel", "Turn 720° right (1.6 s)"). Filter by type; **click a row to jump the video to it**; the row under the playhead is highlighted. Events below the confidence threshold are faded and marked ⚠.
- **Overlays, each switchable:** feet trail (1.5 s ankle path), hip path, event labels at the feet.
- **Per-dancer summary** (steps, taps, pivots, turns, cadence, step length estimate, bounce, sway, tilt, isolations, lean, symmetry, smoothness, confidence, visibility) with a "data good / limited" indicator and reasons; **lead/follow block** (correlation, lag, step timing offset, distance).
- **Export:** full JSON result. **Export AI:** the compact, caveated LLM context.

The panel code lives in `core/static/js/movement.js` and talks to its page only through `window.MovementHost` (`time, duration, seek, colors, onExport, redraw`), so Studio and the Testing page share it.

Checked in the real app with the offline lab in headless Chrome (synthetic video). **Not yet checked against production data.** The Lab tab was not changed (it holds your uncommitted work).

### Testing page: movement lab (admin only)
`/testing`, two modes. Nothing in either mode reads or writes production storage or the database.

**Synthetic demo.** Nine scenarios: bachata basic, side steps and taps, single turn, double turn, partner crossing (with tracker ID swap), temporary occlusion, different body proportions, follow late on the beat, noisy/incomplete data. Different speeds come from the BPM parameter. Parameters: BPM, landmark noise, missing landmarks, follow delay, height ratio, occlusion. It shows the stick-figure dancers, the full Movement panel, a **truth strip** under the graph (ground-truth events), and a detected-vs-truth table. Every view is labelled **SYNTHETIC DEMONSTRATION DATA** (banner, on-canvas watermark, export file name, and `"synthetic": true` in the API response).

**Real clip (import).** Choose a pose JSON (exported from Studio) and, optionally, the matching local video. The video plays only in your browser and is never uploaded; it supplies the aspect ratio. An "I am authorised" box must be ticked. Then:
1. **Analyse** to see the same panel over your own clip.
2. **Annotate** ground truth: pause on each landing and press **S** (step) or **T** (tap); press **R** at the start and again at the end of each turn (choose direction and 180/360/720°). Space plays/pauses. Annotations appear on the truth strip and can be removed.
3. **Score vs annotations** gives precision/recall for that clip (±120 ms).
4. **Download meta.json** or **Save to local benchmark** (writes `benchmarks/clips/<name>.*`; refused on Cloud Run; requires the authorised flag).

URL shortcuts for demos: `/testing?autodemo=1&scenario=double_turn&t=4.3&overlays=feet,hip`.

### Offline lab
`paso_local.bat` (or `venv/Scripts/python scripts/paso_local.py`), then open /studio or /testing on the printed 127.0.0.1 address. It runs the real app with a local database, a synthetic demo video, and no cloud access; login is bypassed and it only answers on 127.0.0.1. Never deploy it.

---

## 2. Measured vs derived vs inferred

Every series and event carries a `kind`:

| kind | Meaning | Examples |
|---|---|---|
| `measured` | Read directly from 2D landmarks (image plane) | Joint angles, foot and wrist positions, torso lean, shoulder/pelvis tilt, vertical hip position, steps (the foot moved) |
| `derived` | Deterministic computation over measured values | Angular velocity, speeds, isolations (segment relative to the body), activity, sync correlation, smoothness |
| `inferred` | Estimate of something not directly visible | Weight-transfer proxy, supporting leg, tap vs step (weight transfer), pivots, facing, turns and turn direction, torso twist, segment boundaries |

**Not claimed:**
- physical weight distribution
- force or connection pressure
- balance
- absolute 3D distances or metres

All distances are in **body units** (BU = the dancer's median torso length in the image). Every result includes these caveats, and the LLM context carries explicit instructions not to over-claim.

---

## 3. Algorithms (summary)

**Pre-processing:** confidence gate (default 0.3), then offline re-tracking, then gap fill, then smoothing.
- **Gap fill:** linear interpolation of interior gaps of up to 0.25 s. Filled points get confidence of half the endpoint minimum.
- **Offline smoothing:** confidence-weighted zero-phase Gaussian (σ = 60 ms). It has no timing delay, which matters for beat alignment. The current EMA in the pose service lags by at least one frame on a movement peak (see the test).
- **Causal smoothing:** a One-Euro filter is available for future real-time use. Raw landmarks are never modified.

**Coordinates:** pose JSON stores x/width and y/height. The analysis rescales x by the aspect ratio, which the player sends, so angles aren't distorted. If the aspect ratio is unknown, 1.0 is assumed and the result is flagged.

**Re-tracking:** constant-velocity prediction, optimal assignment with a pose-shape cue, and a widening gate during occlusion. A dancer's identity stays reserved while they're unseen. Roles stay attached to the person who was labelled.

**Steps and taps:**
- A step is an ankle-speed swing with hysteresis (enter above 0.6 BU/s, exit below 0.36), ending in a landing.
- If the foot moved at least 0.25 BU *and* the hip-centre proxy shows weight moving onto it, it's a **step**; otherwise it's a **tap**.
- **Landing time** is when the ankle arrives within 5% of its final position (sub-frame interpolation), not when speed drops below the exit threshold. The speed rule reported landings about 50–70 ms late; arrival time is within about 15–25 ms (median) of ground truth on synthetic data.
- Each step records its image-plane direction, displacement, length relative to leg length (foreshortened toward or away from the camera), and **travel**: how far the body centre moved (`travelling` when ≥ 0.2 BU). This separates travelling side steps from in-place steps.
- **Pivots (rotational foot movements):** a foot movement during a detected turn (from 0.15 s before to 0.25 s after it) is relabelled `pivot` (`inferred`, with `data.was`) when the foot moved less than 0.5 BU or the body did not travel. Movements in a travelling turn stay steps and are tagged `during_turn`.
- **Reliability:** every event gets `reliable` (confidence ≥ 0.5, configurable). Unreliable events stay in the result but are faded in the UI.

**Weight-transfer proxy:** the hip centre's horizontal position between the ankles (1 = over the left ankle). Undefined when the feet are close together.

**Turns:**
- Apparent facing comes from the sign of the projected shoulder and pelvis widths: front, side or back, with hysteresis.
- Facing front → back → front within 3 s counts as one full turn (360°).
- Direction (the dancer's own left/right) comes from which side the nose is on as they turn away.
- A single front↔back flip is reported as `facing_change`.
- **Start and end** extend outwards from the first and last flip only while apparent facing is still changing (|d cos/dt| > 0.8/s). An earlier rule used a fixed |cos| level, which made every turn start up to 1.5 s early when a dancer stands at an angle to the camera (normal in partner work); a regression test covers this.
- Multiple turns are counted from the number of flips (720° = two full turns).

**Isolations:** each segment's motion relative to the body's own frame, with the median removed:
- head vs shoulders
- chest vs hips (side and up/down)
- hips vs feet (sway)
- shoulder and pelvis tilt

**Smoothness:** log dimensionless jerk (LDLJ). **Symmetry:** 1 − |L−R|/(L+R) on path length or range.

**Postural stability:** torso-lean SD, and hip-over-feet SD when still. These are proxies, labelled `inferred`.

**Partner metrics:**
- hip-centre distance, in the pair's body units
- rolling 2 s correlation of movement intensity
- cross-correlation lag (±0.5 s)
- median step timing offset

**Segmentation candidates:** pause and turn boundaries plus activity-change novelty, merged within 1 s with every reason kept. M4 will refine these with musical phrasing.

**Quality:**
- **Per dancer:** coverage, mean confidence, missing-landmark ratio, and jitter (median second difference in BU).
- **Flags:** low confidence, many missing landmarks, high jitter, small in frame, feet or wrists not visible, timestamp issues (duplicates, irregular spacing, sampled below video fps, low rate), and **apparent size changing over the clip** (torso length p90/p10 > 1.4: zoom, or dancing toward/away from the camera).
- Camera **panning** is deliberately not detected: a couple moving together looks identical to a pan in 2D, so a detector would raise false alarms.
- **Reliability:** `ok`, `degraded` or `unavailable` per metric family. For example, steps are unavailable when the feet aren't visible.

---

## 4. Data schemas (`paso.movement.v1`)

```text
result
├─ schema, versions {schema, analysis, tracker, smoothing}, config, config_hash
├─ input {layout, frames, persons, fps, aspect, aspect_known, pose_hash,
│         timestamps {effective_fps, irregular_ratio, issues[]}}
├─ processing {retrack{reassignments, suspected_swaps_before/after}, interpolated_ratio,
│              tracking_continuity[], suspected_swaps[], analysis_ms, served_from_cache}
├─ quality {flags[]}
├─ dancers[] {index, track_id, role, body_unit_image,
│             quality {coverage, mean_confidence, missing_landmark_ratio, jitter_bu,
│                      landmark_visible_ratio{}, flags[], reliability{}},
│             summary {...}, unavailable {...},
│             series {name: {unit, kind, description, values[], confidence[]}}}
├─ pairs[] {dancers, summary{...}, series{distance, offset_x, facing_diff, sync}}
├─ events[] {type, t, t_end?, dancer, kind, confidence, data{...}}
├─ timeline {t[], stride}          # series sampled at ~15 Hz
└─ caveats[]
```

- Event types: `step`, `tap`, `pivot`, `turn`, `facing_change`, `pause`, `segment_boundary`. Every event has `reliable`; steps and taps have `data.travel_bu`/`travelling` and `data.during_turn`.
- **Raw pose** keeps the existing pose JSON, unchanged and backward compatible: legacy single-person `keypoints` frames and JSON-string keypoints both parse.
- **Compact pose** (`paso.pose.c1`) is quantised and gzipped, 18–30× smaller (see the benchmark). It is not wired into storage yet.
- **Analysis config:** see `DEFAULT_CONFIG`. Any change produces a new `config_hash`, so the cache recomputes.
- **Keypoint layouts:** COCO-17 (current), Halpe-26 (adds heels and toes), COCO-WholeBody, and BlazePose-33 (via `models.remap`).

**Integration points** (`core/movement/integration.py`). All of them read the result, not the video:

| Consumer | Function |
|---|---|
| PASO LLM and coaching (M5/M8) | `llm_context`: summaries, reliability, sampled events, caveats, model instructions; under 40 KB |
| Musicality (M4) | `align_to_beats(event_times, beat_times)`: millisecond offsets and on-beat ratio |
| Instructor vs student (M6), lead vs follow | `compare_dancers`: DTW over angle and posture series (uses the existing `dtw_distance`) |
| Progress tracking (M7), J&J prep (M9) | `progress_snapshot`: stable per-session numbers with the analysis version |
| Move recognition (M3) | `series` plus `segment_boundary` events as candidate windows |

---

## 5. Benchmark (synthetic) results

To reproduce: `venv/Scripts/python scripts/movement_benchmark.py` (run 2026-12-08 on a local CPU). Timings vary by up to 3× between runs on this machine; treat them as order of magnitude.

| scenario | analysis ms per video-min | jitter raw → smoothed (BU) | identity accuracy raw → after | pose JSON → compact | steps P/R | taps P/R | turns detected (direction ok) |
|---|---|---|---|---|---|---|---|
| couple_basic_clean | ~1000 | 0.0073 → 0.0079 | – | 1041 KB → 34 KB (29.8×) | 1.0 / 1.0 | 1.0 / 1.0 | – |
| couple_basic_noise2px | ~900 | 0.0405 → 0.0081 | – | 1056 KB → 57 KB (18.2×) | 1.0 / 1.0 | 1.0 / 1.0 | – |
| couple_basic_noise5px | ~900 | 0.0953 → 0.0090 | – | 1056 KB → 58 KB | 1.0 / 1.0 | 1.0 / 1.0 | – |
| couple_basic_15fps | ~550 | 0.0582 → 0.0320 | – | 528 KB → 29 KB | 1.0 / 1.0 | 1.0 / 1.0 | – |
| couple_small_in_frame | ~2200 | 0.1033 → 0.0093 | – | 1056 KB → 57 KB | 1.0 / 1.0 | 1.0 / 1.0 | – |
| solo_turns | ~300 | 0.0382 → 0.0059 | – | 827 KB → 34 KB | 1.0 / 1.0 | 1.0 / 0.5† | 2 / 2 (2) |
| solo_turns_halpe26_feet | ~300 | 0.0380 → 0.0053 | – | 1246 KB → 51 KB | 1.0 / 1.0 | 1.0 / 0.5† | 2 / 2 (2) |
| crossing_occlusion_idswap | ~2000 | 0.0379 → 0.0044 | **0.217 → 1.0** | 1041 KB → 57 KB | 1.0 / 1.0 | 0.5 / 1.0‡ | – |

† A true tap placed right at the start of a turn is now absorbed as a pivot. Before the pivot rule, step precision in this scenario was 0.75 (foot pivots counted as steps); now it is 1.0. That trade-off is deliberate: on real turns, feet pivoting is far more common than a tap exactly at the preparation.
‡ False taps while the dancers walk past each other (short gliding foot movements without a clear weight shift).

**Interactive demo scenarios** (Testing page, default parameters, follow dancer): basic, side steps and taps, proportions and timing 1.0/1.0 on steps and taps; single turn steps 1.0/1.0, taps 0.75/0.75; double turn steps 1.0/0.83, taps 1.0/0.75, 720° and direction correct; occlusion step recall 0.83; noisy steps 0.92/0.92. Detected turn starts are within 0.1 s of truth; **turn ends are reported 0.4–0.5 s early**, because facing settles before the feet finish the turn.

Other results from the same run:
- **Weight-transfer proxy vs ground truth:** r = 0.99 in all scenarios.
- **Elbow angle:** within 0.5° when the dancer faces the camera (unit test), and 1.4–4.0° mean error over clips that include turns, because the arm plane rotates out of the image.

What the synthetic fixtures don't model:
- real detector noise, mislabelled left/right on back views, motion blur
- clothing (dresses hide knees and hips)
- partners overlapping in close hold
- camera motion, perspective

---

## 6. Pose model evaluation (M1.2)

This is a desk assessment from published model designs and licence texts. **It is not a measured comparison**, because no GPU or real clips were available. Licence summaries are for triage only, not legal advice. Weights inherit terms from their training datasets, so both code and weights must be reviewed before any switch.

| Model | Keypoints | Heels/toes | Hands | Multi-person | Close partner / occlusion | Fast turns | Code licence | Weights | Commercial |
|---|---|---|---|---|---|---|---|---|---|
| **YOLO26x-Pose** (production) | 17 | No | No | Yes, one-stage | Moderate; identity swaps when partners cross | Left/right labels can flip on back views | AGPL-3.0 / Enterprise | AGPL-3.0 / Enterprise | Paid (Enterprise) or AGPL obligations |
| RTMPose-Halpe26 | 26 | **Yes** | No | Top-down (needs a detector) | Good per-person; depends on the detector in overlap | Good | Apache-2.0 | Dataset terms to review | Review |
| RTMW (whole-body) | 133 | **Yes** | **Yes** | Top-down | As above | Good | Apache-2.0 | Dataset terms to review | Review |
| RTMO | 17 | No | No | **One-stage** | Designed for crowded/overlapping scenes | Good | Apache-2.0 | Dataset terms to review | Review |
| MediaPipe Pose | 33 | **Yes** | Partial | Weak (single-person design) | Poor for partner work | OK | Apache-2.0 | Apache-2.0 | OK |
| DWPose | 133 | Yes | Yes | Top-down | As RTMW | Good | Apache-2.0 | Dataset terms to review | Review |
| ViTPose | 17 | No | No | Top-down | Good | Good | Apache-2.0 | Dataset terms to review | Review |
| Sapiens | 308 | Yes | Yes | Top-down | Good | Good | CC BY-NC 4.0 | CC BY-NC 4.0 | **Blocked** |
| OpenPose | 25 | Yes | Yes | Bottom-up | Moderate | Moderate | Academic non-commercial | same | Paid |

Recommendation (needs your approval before any change):
1. Keep YOLO26x in production for now.
2. Shadow-evaluate a **detector + RTMPose-Halpe26** pipeline first, because heels and toes unlock foot orientation and more reliable steps. Then try **RTMW** for hand detail.
3. Assess both on the benchmark with real clips, and complete the weight and dataset licence review before any switch.

The adapter interface (`PoseModelAdapter`, `remap`, `blazepose_to_paso`) means only the GPU service changes; nothing downstream does.

---

## 7. Performance & cost (M1.7)

| Item | Status |
|---|---|
| Content-addressed cache of movement results (pose hash + config + versions) | **Done**: computed once per video and config |
| Versioned results | **Done** (`versions`, `config_hash`) |
| Compact pose storage (18–30× smaller) | **Done** as a library; not yet used for stored pose files |
| Reuse of artefacts | **Done**: the movement analysis reads the existing pose JSON; no GPU calls (tested) |
| Pose-inference cache by video content | Key function `pose_key(video_sha256, model, cfg)` done; **wiring into the GPU flow is pending** |
| Batched inference | **Not done**, because the GPU service can't be tested locally |

Findings in `pose-service/server.py` and proposed changes (need GPU testing and approval to deploy):
1. Inference is per frame (`MODEL(frame, ...)`). Batching frames (8–16) and using `half=True` on the L4 should cut GPU seconds per video-minute. The gain is **unmeasured**; measure before and after on the same clips.
2. Frame `width` and `height` are known but not saved. Add them, plus `model_id`, to the pose JSON so the aspect ratio doesn't depend on the browser.
3. EMA smoothing overwrites the stored keypoints. Store the raw keypoints, or skip smoothing, and let the server-side zero-lag smoothing do it. This keeps both raw and processed landmarks.
4. Log GPU seconds per video-minute in the analysis summary (the cost tracking rule in CLAUDE.md).
5. Before running inference, check `pose_key(video hash, model, config)` and reuse an existing pose file for identical uploads.

---

## 8. Limitations

- **2D monocular only.** Image-plane angles differ from true 3D angles whenever a limb isn't parallel to the camera, and step length is foreshortened.
- **Turns rely on correct left/right landmark labels.** If the detector labels left and right by image side on back views, turns appear as `facing_change` events or go undetected. This needs checking on real footage.
- **No heels or toes with the current model:** foot orientation is unavailable, and steps rely on the ankles.
- **The weight-transfer proxy is undefined with feet together,** and is only a hip-position estimate.
- **Close hold:** overlapping partners degrade landmarks for both. Re-tracking helps identity but cannot recover landmarks the model never produced.
- **Moving or zooming cameras** confound vertical displacement and positions. Body units absorb zoom; panning is not compensated.
- **Analysis speed** is about 0.3–2.2 s of CPU per video-minute (couples are slower because of re-tracking). It runs once per video thanks to the cache.
- **Turn ends** are early (see section 5) and turn-boundary taps may be counted as pivots.
- **Body normalisation** uses the median torso length per dancer. It absorbs zoom and distance to the camera only on average: a dancer who walks toward the camera during the clip changes size and is flagged (`apparent_size_changes_over_clip`) but not corrected frame by frame. Torso length itself shrinks when the dancer leans toward or away from the camera, which inflates BU values in deep dips.
- **Perspective:** with a camera above or below hip height, vertical measures (bounce, step length toward the camera) mix with depth. There is no camera calibration; nothing is reported in metres.

## 9. Adding real clips (progressive benchmark)

Only footage you are allowed to use: your own dancing, or people who agreed. **Never** scraped or quarantined content (`core/one_off/ig_*`, imported creator videos). User videos need explicit, recorded consent.

**Easiest: Testing page.**
1. Open the video in Studio and save `/api/videos/<id>/pose-data` (while logged in) as a `.json` file. Keep the original video file locally.
2. `/testing` → **Real clip (import)**: choose the pose JSON and the video, tick "authorised", **Analyse**.
3. Annotate (S / T / R, see section 1). Suggested protocol per clip: 20–60 s; annotate one dancer at a time; mark a step at the frame the foot is planted with weight, a tap when the foot touches without weight; turn start when the shoulders start rotating, end when the dancer faces the original direction. Scrub at 0.25× for fast footwork.
4. **Save to local benchmark** (or download meta.json and use the script below).

**Command line.**
```
venv/Scripts/python scripts/import_benchmark_clip.py founders_basic_01 pose.json --authorised \
    --video clip.mp4 --description "founders, studio, basic + 2 turns" --annotations founders_basic_01.meta.json
```

Both write `benchmarks/clips/<name>.pose.json` and `<name>.meta.json`:
```json
{"authorised": true, "aspect": 1.7778, "description": "founders, studio, basic + 2 turns",
 "annotations": {"dancers": [{"steps": [1.23, 1.70], "taps": [2.10],
                              "turns": [{"t": 4.0, "t_end": 5.1, "direction": "right", "rotation_deg": 360}]}]}}
```
Dancer indices follow the analysis order (as shown in the annotation dancer selector). Then run `venv/Scripts/python scripts/movement_benchmark.py`; clips without `"authorised": true` are skipped, and clips without annotations get only unsupervised stability numbers. `benchmarks/clips/` and `benchmarks/results/` are git-ignored.

**Suggested first real dataset** (progressive): 5 clips of the founders covering basic in place, side basic with taps, single turn, double turn, and a close-hold section, with one filmed side-on and one from a high angle. Annotate two of them first.

### Validation status

| Feature | Synthetic (algorithm) | Real video |
|---|---|---|
| Steps, step timing | Validated (P/R 1.0 on clean basic; landing within ~25 ms) | **Not yet validated** |
| Taps vs steps (weight transfer) | Validated, except near turns and during walk-pasts | **Not yet validated** |
| Travelling vs in-place steps | Validated (side vs together steps) | **Not yet validated** |
| Pivots inside turns | Validated on synthetic turns (orbiting-foot model) | **Not yet validated**; real pivots look different |
| Turns: count, direction, 360/720° | Validated (start ±0.1 s; ends early) | **Not yet validated**; depends on left/right labels on back views |
| Pauses | Validated | **Not yet validated** |
| Joint angles | Validated within 0.5° facing camera, 1.4–4° through turns | **Not yet validated**; 2D image-plane only |
| Weight-shift estimate | r ≈ 0.99 vs synthetic truth | **Not yet validated**; a hip-position proxy, never physical weight |
| Identity through crossing / occlusion | Validated (0.22 → 1.0) | **Not yet validated** in close hold |
| Partner sync, lag, step offset | Validated (follow delay detected) | **Not yet validated** |
| Isolations, posture, smoothness, symmetry | Computed; not benchmarked against truth | **Not yet validated** |
| Reliability and quality flags | Unit-tested | **Not yet validated** |

Synthetic accuracy shows the algorithms do what they are designed to do. It **does not establish real-world accuracy**; only annotated real clips can.

## 10. Outstanding work

- **Real-clip benchmark:** export 3–5 founder clips (needs cloud access, or local pose files) and annotate them with the Testing page tools; then tune thresholds on real data, not synthetic.
- **Pose-service changes in section 7:** batching, half precision, raw keypoints, width/height, GPU-seconds logging, pose cache. These need GPU testing and approval to deploy.
- **Shadow-evaluate RTMPose-Halpe26 and RTMW** on the same clips, and complete the licence review.
- **Wire compact storage** for new pose files. Keep the JSON for backward compatibility until every reader uses the adapter.
- **Lab tab:** optionally reuse `movement.js` and `/api/videos/<id>/movement`, when you choose.
- **Turn ends:** use foot settling as well as facing, once real turns are annotated.
- **Music:** M4 replaces activity-based segmentation with phrase-aware segmentation and uses `align_to_beats`.
- **Deploy** together with or after the M0 security changes, with your approval.
