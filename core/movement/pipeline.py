"""Movement analysis pipeline: pose JSON → versioned movement analysis.

    raw pose ─► confidence gate ─► (offline re-track) ─► gap fill ─► zero-phase smoothing
             ─► per-dancer series ─► events ─► partner relations ─► quality ─► result

Pure: no Flask, DB or GCS. Raw landmarks are not modified; the result records the
exact config and algorithm versions so it can be cached and reproduced.
"""

from __future__ import annotations

import hashlib
import json
import time
import warnings

import numpy as np

from core.movement import events as ev
from core.movement import kinematics as kin
from core.movement import partner, quality
from core.movement.schema import (
    PoseSequence, config_hash, from_pose_json, merged_config, metric, versions, SCHEMA_VERSION,
)
from core.movement.smoothing import fill_gaps, gate_confidence, smooth_sequence
from core.movement.tracking import continuity, retrack, suspected_swaps


def pose_content_hash(pose_json: dict | bytes) -> str:
    raw = pose_json if isinstance(pose_json, bytes) else json.dumps(pose_json, sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def prepare(seq: PoseSequence, cfg: dict) -> tuple[PoseSequence, dict]:
    """Clean a raw sequence. Returns (processed sequence, processing report)."""
    report = {}
    s = gate_confidence(seq, cfg["min_confidence"])
    if cfg.get("retrack") and s.n_persons > 1:
        before = len(suspected_swaps(s))
        s, rr = retrack(s, max_missing_sec=cfg["track_max_missing_sec"])
        after = suspected_swaps(s)
        report["retrack"] = {**rr, "suspected_swaps_before": before, "suspected_swaps_after": len(after)}
        report["_swaps_after"] = after
    s, interp = fill_gaps(s, cfg["max_gap_sec"])
    report["interpolated_ratio"] = round(float(interp.mean()), 4) if interp.size else 0.0
    sm = cfg["smoothing"]
    if sm.get("method") == "zero_phase_gaussian" and sm.get("sigma_sec", 0) > 0:
        s = smooth_sequence(s, sm["sigma_sec"])
    report["smoothing"] = sm
    return s, report


def analyse_sequence(raw: PoseSequence, config: dict | None = None, roles: dict | None = None,
                     include_series: bool = True) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # NaN-heavy series are expected (occlusion)
        return _analyse_sequence(raw, config, roles, include_series)


def _analyse_sequence(raw: PoseSequence, config: dict | None, roles: dict | None,
                      include_series: bool) -> dict:
    t0 = time.perf_counter()
    cfg = merged_config(config)
    if roles:
        raw = raw.copy()
        raw.roles = [roles.get(str(tid)) or roles.get(tid) or r for tid, r in zip(raw.track_ids, raw.roles)]
    seq, proc = prepare(raw, cfg)
    swaps_after = proc.pop("_swaps_after", None)
    ts_rep = quality.timestamp_report(seq.timestamps, seq.fps)

    dt = float(np.median(np.diff(seq.timestamps))) if seq.n_frames > 1 else 1 / 30
    series_hz = cfg.get("series_hz", 15)
    stride = max(1, int(round((1 / max(dt, 1e-6)) / series_hz))) if series_hz else max(1, cfg.get("series_stride", 1))

    all_events: list[dict] = []
    dancers = []
    per = []
    for j in range(seq.n_persons):
        ds = kin.dancer_series(seq, j, cfg)
        per.append(ds)
        stats = quality.landmark_stats(raw, j, cfg["min_confidence"])  # quality measured on RAW landmarks
        flags = quality.dancer_flags(stats, raw, ts_rep)
        evs = []
        if ds["series"]:
            evs += ev.detect_steps(seq, j, ds, cfg, j)
            evs += ev.detect_turns(seq, j, ds, cfg, j)
            evs += ev.detect_pauses(seq, ds, cfg, j)
            ev.classify_turn_footwork(evs, cfg["step"].get("pivot_max_bu", 0.5), cfg["step"].get("travel_min_bu", 0.2))
            evs += ev.segment_candidates(seq, ds, evs, j)
        all_events += evs
        d = {
            "index": j,
            "track_id": seq.track_ids[j],
            "role": seq.roles[j],
            "body_unit_image": round(ds["scale"], 4) if np.isfinite(ds["scale"]) else None,
            "quality": {**stats, "flags": flags, "reliability": quality.metric_reliability(flags, ts_rep, seq.layout)},
            "summary": kin.summarise_dancer(seq, j, ds, evs) if ds["series"] else {},
            "unavailable": ds.get("unavailable", {}),
        }
        if include_series:
            d["series"] = {k: metric(v["values"], v["unit"], v["kind"], v["description"], v["conf"], stride=stride)
                           for k, v in ds["series"].items()}
        dancers.append(d)

    pairs = []
    if seq.n_persons >= 2 and per[0]["series"] and per[1]["series"]:
        ps = partner.pair_series(seq, 0, 1, per[0], per[1])
        p = {"dancers": [0, 1], "summary": partner.pair_summary(seq, per[0], per[1], ps, all_events, 0, 1)}
        if include_series:
            p["series"] = {k: metric(v["values"], v["unit"], v["kind"], v["description"], v["conf"], stride=stride)
                           for k, v in ps.items()}
        pairs.append(p)

    ev.mark_reliability(all_events, cfg.get("event_min_confidence", 0.5))
    all_events.sort(key=lambda e: (e["t"], e["dancer"]))
    global_flags = list(ts_rep["issues"])
    if not raw.aspect_known:
        global_flags.append("aspect_ratio_unknown_assumed_1")
    if seq.n_persons == 0:
        global_flags.append("no_dancers_detected")
    if seq.layout == "coco17":
        global_flags.append("no_foot_landmarks_heel_toe")
    global_flags += quality.camera_flags(seq)

    result = {
        "schema": SCHEMA_VERSION,
        "versions": versions(),
        "config": cfg,
        "config_hash": config_hash(cfg),
        "input": {
            "layout": seq.layout, "frames": seq.n_frames, "persons": seq.n_persons,
            "fps": seq.fps, "aspect": seq.aspect, "aspect_known": raw.aspect_known,
            "timestamps": ts_rep,
        },
        "processing": {**proc, "tracking_continuity": continuity(seq),
                       "suspected_swaps": (swaps_after if swaps_after is not None else suspected_swaps(seq))[:50]},
        "quality": {"flags": global_flags},
        "dancers": dancers,
        "pairs": pairs,
        "events": all_events,
        "timeline": {"t": [round(float(x), 3) for x in seq.timestamps[::stride]], "stride": stride},
        "caveats": [
            "All positions, distances and angles are measured in the 2D image plane from monocular video.",
            "Distances are in body units (torso length), not metres.",
            "Weight-transfer, supporting-leg, facing and turn values are inferred proxies, not physical measurements.",
            "No measurement of force, connection pressure, balance or weight distribution is made.",
        ],
    }
    result["processing"]["analysis_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return result


def analyse(pose_json: dict, aspect: float | None = None, config: dict | None = None,
            roles: dict | None = None, include_series: bool = True) -> dict:
    """Entry point used by the API, the benchmark and tests."""
    raw = from_pose_json(pose_json, aspect=aspect)
    out = analyse_sequence(raw, config=config, roles=roles, include_series=include_series)
    out["input"]["pose_hash"] = pose_content_hash(pose_json)
    return out
