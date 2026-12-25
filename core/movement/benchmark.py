"""Benchmark harness for pose + movement intelligence.

Two sources:
  1. Synthetic scenarios with exact ground truth (always available).
  2. Authorised local clips: benchmarks/clips/<name>.pose.json (+ <name>.meta.json with
     {"authorised": true, "aspect": w/h, "description": "...", "gpu_seconds": optional,
      "annotations": {"dancers": [{"steps": [t...], "taps": [t...],
                                   "turns": [{"t":..,"t_end":..,"direction":..,"rotation_deg":..}]}, ...]}}).
     Dancer order = order of tracks in the analysis (index 0, 1, ...). The Testing page's
     annotation tool writes exactly this format.
     Clips without "authorised": true are skipped. Scraped/quarantined content must not be used.

Real clips without annotations get *unsupervised* reliability measures (noise-perturbation
stability, tracking/landmark statistics); accuracy numbers are only reported where ground
truth exists. Nothing is estimated or filled in when data is missing.
"""

from __future__ import annotations

import glob
import json
import os
import time

import numpy as np

from core.movement.normalise import body_centre
from core.movement.pipeline import analyse_sequence, prepare
from core.movement.schema import from_pose_json, merged_config, to_pose_json
from core.movement.storage import size_report
from core.movement.synthetic import Dancer, basic_couple, generate
from core.movement.tracking import continuity, suspected_swaps


# ── scenarios ────────────────────────────────────────────────────────────────

def synthetic_scenarios() -> list[dict]:
    """Each returns (seq, truth, reference_seq_without_swaps)."""
    def couple(**kw):
        return basic_couple(duration=12.0, **kw)

    crossing = [Dancer(x0=-1.0, segments=[("pause", 1.0), ("walk", 3.0, 2.0), ("basic", 1)]),
                Dancer(x0=1.0, z0=-1.0, height_scale=0.92, segments=[("pause", 1.0), ("walk", 3.0, -2.0), ("basic", 1)])]
    turns = [Dancer(segments=[("basic", 1), ("turn", 1.2, "left"), ("basic", 1), ("turn", 1.0, "right"), ("pause", 1.0)])]
    return [
        {"name": "couple_basic_clean", "make": lambda: couple()},
        {"name": "couple_basic_noise2px", "make": lambda: couple(noise=0.002, seed=11)},
        {"name": "couple_basic_noise5px", "make": lambda: couple(noise=0.005, seed=12)},
        {"name": "couple_basic_15fps", "make": lambda: basic_couple(duration=12.0, fps=15, noise=0.002, seed=13)},
        {"name": "couple_small_in_frame", "make": lambda: basic_couple(duration=12.0, scale_px=0.12, noise=0.002, seed=14)},
        {"name": "solo_turns", "make": lambda: generate(turns, duration=14, noise=0.002, seed=15)},
        {"name": "solo_turns_halpe26_feet", "make": lambda: generate(turns, duration=14, noise=0.002, seed=15, layout="halpe26")},
        {"name": "crossing_occlusion_idswap", "make": lambda: generate(crossing, duration=12, occlude=[(1, 2.3, 2.8)],
                                                                        swap_ids_at=2.8, noise=0.002, seed=16),
         "reference": lambda: generate(crossing, duration=12)},
    ]


# ── measurements ─────────────────────────────────────────────────────────────

def _hits(det, ref, tol):
    return sum(1 for t in ref if any(abs(t - d) <= tol for d in det))


def _prf(det, ref, tol=0.12):
    if not ref and not det:
        return {"precision": None, "recall": None, "n_true": 0, "n_detected": 0}
    tp_r = _hits(det, ref, tol)
    tp_d = _hits(ref, det, tol)
    return {"precision": round(tp_d / len(det), 3) if det else None,
            "recall": round(tp_r / len(ref), 3) if ref else None,
            "n_true": len(ref), "n_detected": len(det)}


def identity_accuracy(seq_processed, reference) -> float | None:
    """Fraction of frames where each slot stays on the same ground-truth dancer."""
    if reference is None or seq_processed.n_persons < 2:
        return None
    ok, total = 0, 0
    for t in range(seq_processed.n_frames):
        for j in range(seq_processed.n_persons):
            c = body_centre(seq_processed, j)[t]
            if not np.isfinite(c).all():
                continue
            d = [np.linalg.norm(c - body_centre(reference, k)[t]) for k in range(reference.n_persons)]
            ok += int(np.nanargmin(d) == j)
            total += 1
    return round(ok / total, 4) if total else None


def _landmark_block(result: dict) -> dict:
    ds = result["dancers"]
    def avg(key):
        vals = [d["quality"][key] for d in ds if d["quality"].get(key) is not None]
        return round(float(np.mean(vals)), 4) if vals else None
    return {"mean_confidence": avg("mean_confidence"), "missing_landmark_ratio": avg("missing_landmark_ratio"),
            "jitter_raw_bu": avg("jitter_bu")}


def _smoothed_jitter(seq, cfg) -> float | None:
    s, _ = prepare(seq, cfg)
    vals = []
    for j in range(s.n_persons):
        x = s.xy[:, j]
        from core.movement.normalise import body_scale
        S = body_scale(s, j)
        if not np.isfinite(S):
            continue
        d2 = np.linalg.norm(x[2:] - 2 * x[1:-1] + x[:-2], axis=-1) / S
        if np.isfinite(d2).any():
            vals.append(float(np.nanmedian(d2)))
    return round(float(np.mean(vals)), 4) if vals else None


def perturbation_stability(seq, cfg, sigma_bu: float = 0.01, seed: int = 0) -> dict:
    """Re-run with extra landmark noise; how much do the headline metrics move?
    Unsupervised reliability for clips with no annotations."""
    rng = np.random.default_rng(seed)
    base = analyse_sequence(seq, cfg, include_series=False)
    noisy = seq.copy()
    out = {}
    for j in range(seq.n_persons):
        S = base["dancers"][j].get("body_unit_image") or 0.1
        noisy.xy[:, j] = seq.xy[:, j] + rng.normal(0, sigma_bu * S, seq.xy[:, j].shape)
    pert = analyse_sequence(noisy, cfg, include_series=False)
    for j, (a, b) in enumerate(zip(base["dancers"], pert["dancers"])):
        sa, sb = a["summary"], b["summary"]
        if not sa:
            continue
        def rel(k):
            x, y = sa.get(k), sb.get(k)
            if x is None or y is None:
                return None
            return round(abs(x - y) / max(abs(x), 1e-6), 3)
        out[f"dancer{j}"] = {"steps": [sa["steps"], sb["steps"]], "turns": [sa["turns"], sb["turns"]],
                             "rel_change_step_length": rel("step_length_leg_median"),
                             "rel_change_vertical_range": rel("vertical_range_bu"),
                             "rel_change_activity": rel("mean_activity_bu_s")}
    return {"sigma_bu": sigma_bu, "per_dancer": out}


def accuracy_vs_truth(result: dict, truth: dict, end: float, tol: float = 0.12) -> dict:
    """Compare detected events/series with ground truth (synthetic or human annotations).

    truth = {"dancers": [{"steps": [{"t"}], "taps": [{"t"}], "turns": [{"t", "t_end", "direction",
             "rotation_deg"?}], optional synthetic series "elbow_deg", "yaw_deg", "weight_left"}]}
    """
    acc = {}
    for j, g in enumerate(truth.get("dancers", [])):
        if j >= len(result["dancers"]):
            break
        ev = [e for e in result["events"] if e["dancer"] == j]
        steps = [e["t"] for e in ev if e["type"] == "step"]
        steps_outside_turns = [e["t"] for e in ev if e["type"] == "step" and not e["data"].get("during_turn")]
        taps = [e["t"] for e in ev if e["type"] == "tap"]
        turns = [e for e in ev if e["type"] == "turn"]
        g_turns = [x for x in g.get("turns", []) if x.get("t_end", x["t"]) < end]
        overlap = lambda d, x: d["t"] <= x.get("t_end", x["t"]) and d["t_end"] >= x["t"]  # noqa: E731
        matched = [x for x in g_turns if any(overlap(d, x) for d in turns)]
        matched_dir = sum(1 for x in g_turns for d in turns if overlap(d, x) and x.get("direction")
                          and d["data"]["direction"] == x["direction"])
        matched_rot = sum(1 for x in g_turns for d in turns if overlap(d, x) and x.get("rotation_deg")
                          and d["data"]["rotation_deg"] == x["rotation_deg"])
        ref_steps = [x["t"] for x in g.get("steps", []) if x["t"] < end]
        a = {"steps": _prf(steps, ref_steps, tol),
             "taps": _prf(taps, [x["t"] for x in g.get("taps", []) if x["t"] < end], tol),
             "steps_outside_turns": _prf(steps_outside_turns, ref_steps, tol),
             "turns": {"n_true": len(g_turns), "n_detected": len(turns), "matched": len(matched),
                       "direction_correct": matched_dir, "rotation_correct": matched_rot}}
        stride = result["timeline"]["stride"]
        if "elbow_deg" in g and "series" in result["dancers"][j] and abs(np.cos(np.radians(g["yaw_deg"][0]))) > 0.99:
            meas = np.array([np.nan if v is None else v for v in result["dancers"][j]["series"]["angle.left_elbow"]["values"]], dtype=float)
            ref = np.asarray(g["elbow_deg"])[::stride][:len(meas)]
            m = np.isfinite(meas[:len(ref)])
            a["elbow_angle_mae_deg"] = round(float(np.mean(np.abs(meas[:len(ref)][m] - ref[m]))), 2) if m.any() else None
        if "weight_left" in g and "series" in result["dancers"][j]:
            w = np.array([np.nan if v is None else v for v in result["dancers"][j]["series"]["weight.left_proxy"]["values"]], dtype=float)
            ref = np.asarray(g["weight_left"])[::stride][:len(w)]
            w = w[:len(ref)]
            m = np.isfinite(w)
            a["weight_proxy_corr"] = round(float(np.corrcoef(w[m], ref[m])[0, 1]), 3) if m.sum() > 10 and np.std(ref[m]) > 0 else None
        acc[f"dancer{j}"] = a
    return acc


def evaluate(seq, truth: dict | None, cfg: dict, reference=None, pose_json_bytes: int | None = None,
             gpu_seconds: float | None = None) -> dict:
    t0 = time.perf_counter()
    result = analyse_sequence(seq, cfg, include_series=True)
    wall_ms = (time.perf_counter() - t0) * 1000
    processed, _ = prepare(seq, cfg)
    if pose_json_bytes is None:
        pose_json_bytes = len(json.dumps(to_pose_json(seq)).encode())
    dur = float(seq.timestamps[-1] - seq.timestamps[0]) if seq.n_frames > 1 else 0.0
    out = {
        "frames": seq.n_frames, "persons": seq.n_persons, "duration_sec": round(dur, 2), "layout": seq.layout,
        "processing": {"analysis_ms": round(wall_ms, 1),
                       "analysis_ms_per_video_min": round(wall_ms / max(dur / 60, 1e-6), 1) if dur else None,
                       "gpu_seconds": gpu_seconds,
                       "gpu_seconds_per_video_min": round(gpu_seconds / (dur / 60), 2) if gpu_seconds and dur else None,
                       "result_json_bytes": len(json.dumps(result).encode())},
        "landmarks": {**_landmark_block(result), "jitter_smoothed_bu": _smoothed_jitter(seq, cfg)},
        "tracking": {"suspected_swaps_raw": len(suspected_swaps(seq)),
                     "suspected_swaps_after": len(suspected_swaps(processed)),
                     "identity_accuracy_raw": identity_accuracy(seq, reference),
                     "identity_accuracy": identity_accuracy(processed, reference),
                     "continuity": continuity(processed)},
        "size": size_report(pose_json_bytes, seq),
        "quality_flags": result["quality"]["flags"] + sorted({f for d in result["dancers"] for f in d["quality"]["flags"]}),
    }
    if truth:
        out["accuracy_vs_ground_truth"] = accuracy_vs_truth(result, truth, float(seq.timestamps[-1]) - 0.1)
    else:
        out["stability"] = perturbation_stability(seq, cfg)
    return out


def run(clips_dir: str | None = None, config: dict | None = None, synthetic: bool = True) -> dict:
    cfg = merged_config(config)
    report = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "config": cfg, "scenarios": [], "clips": [],
              "skipped_clips": []}
    if synthetic:
        for sc in synthetic_scenarios():
            seq, truth = sc["make"]()
            ref = sc["reference"]()[0] if "reference" in sc else None
            report["scenarios"].append({"name": sc["name"], "source": "synthetic",
                                        **evaluate(seq, truth, cfg, reference=ref)})
    if clips_dir and os.path.isdir(clips_dir):
        for path in sorted(glob.glob(os.path.join(clips_dir, "*.pose.json"))):
            name = os.path.basename(path)[:-len(".pose.json")]
            meta_path = os.path.join(clips_dir, name + ".meta.json")
            meta = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else {}
            if meta.get("authorised") is not True:
                report["skipped_clips"].append({"name": name, "reason": "meta.authorised is not true"})
                continue
            raw = open(path, "rb").read()
            pj = json.loads(raw)
            seq = from_pose_json(pj, aspect=meta.get("aspect"))
            truth = _annotations_to_truth(meta.get("annotations"), seq.n_persons)
            report["clips"].append({"name": name, "source": "local", "description": meta.get("description"),
                                    **evaluate(seq, truth, cfg, pose_json_bytes=len(raw),
                                               gpu_seconds=meta.get("gpu_seconds"))})
    return report


def _annotations_to_truth(ann: dict | None, n_persons: int) -> dict | None:
    """Annotations are per dancer: {"dancers": [{"steps":[t..], "taps":[t..], "turns":[...]}]}"""
    if not ann or not ann.get("dancers"):
        return None
    out = {"dancers": []}
    for d in ann["dancers"][:n_persons]:
        out["dancers"].append({
            "steps": [{"t": t} for t in d.get("steps", [])],
            "taps": [{"t": t} for t in d.get("taps", [])],
            "turns": d.get("turns", []),
        })
    return out


def to_markdown(report: dict) -> str:
    rows = report["scenarios"] + report["clips"]
    lines = ["| scenario | src | frames | analysis ms/min | conf | missing | jitter raw→smooth (BU) | swaps raw→after | id acc raw→after | JSON→compact | steps P/R | taps P/R | turns (dir ok) | flags |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        acc = (r.get("accuracy_vs_ground_truth") or {}).get("dancer0", {})
        st, tp, tu = acc.get("steps", {}), acc.get("taps", {}), acc.get("turns", {})
        pr = lambda x: f"{x.get('precision')}/{x.get('recall')}" if x else "–"  # noqa: E731
        lm, tr, sz = r["landmarks"], r["tracking"], r["size"]
        lines.append(
            f"| {r['name']} | {r['source']} | {r['frames']} | {r['processing']['analysis_ms_per_video_min']} | "
            f"{lm['mean_confidence']} | {lm['missing_landmark_ratio']} | {lm['jitter_raw_bu']}→{lm['jitter_smoothed_bu']} | "
            f"{tr['suspected_swaps_raw']}→{tr['suspected_swaps_after']} | {tr['identity_accuracy_raw'] if tr['identity_accuracy_raw'] is not None else '–'}→{tr['identity_accuracy'] if tr['identity_accuracy'] is not None else '–'} | "
            f"{sz['pose_json_bytes'] // 1024}KB→{sz['compact_bytes'] // 1024}KB ({sz['ratio']}×) | {pr(st)} | {pr(tp)} | "
            f"{(str(tu.get('n_detected')) + '/' + str(tu.get('n_true')) + ' (' + str(tu.get('direction_correct')) + ')') if tu else '–'} | "
            f"{', '.join(r['quality_flags']) or '–'} |")
    if report["skipped_clips"]:
        lines.append("")
        lines.append("Skipped clips: " + ", ".join(f"{c['name']} ({c['reason']})" for c in report["skipped_clips"]))
    if not report["clips"]:
        lines.append("")
        lines.append("No authorised real clips were found; the rows above are synthetic and validate algorithms, not real-world accuracy.")
    return "\n".join(lines)
