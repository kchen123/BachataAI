"""Interactive movement-intelligence demo scenarios (synthetic data only).

Builds clearly-labelled synthetic dancers with ground truth so the engine can be
evaluated without Google Cloud, a GPU or production video. Pure: no Flask/DB/GCS.
"""

from __future__ import annotations

import numpy as np

from core.movement.benchmark import accuracy_vs_truth
from core.movement.pipeline import analyse_sequence
from core.movement.schema import to_pose_json
from core.movement.synthetic import Dancer, generate

SCENARIOS = {
    "basic": "Bachata basic (couple)",
    "side_taps": "Side steps and taps (solo, slow)",
    "single_turn": "Follow single turn",
    "double_turn": "Follow double turn",
    "crossing": "Partners cross (identity swap injected)",
    "occlusion": "Follow hidden for 1 s",
    "proportions": "Very different body proportions",
    "timing": "Follow late on the beat",
    "noisy": "Noisy and incomplete pose data",
}

DEFAULTS = {"bpm": 130.0, "noise_px": 1.5, "missing": 0.0, "follow_delay": 0.0, "height_ratio": 0.93,
            "occlusion": False, "duration": 12.0}

LIMITS = {"bpm": (80.0, 180.0), "noise_px": (0.0, 10.0), "missing": (0.0, 0.5), "follow_delay": (0.0, 0.5),
          "height_ratio": (0.7, 1.3), "duration": (4.0, 20.0)}


def _clean(params: dict | None) -> dict:
    p = dict(DEFAULTS)
    for k, v in (params or {}).items():
        if k not in DEFAULTS:
            continue
        if k == "occlusion":
            p[k] = bool(v)
            continue
        try:
            x = float(v)
        except (TypeError, ValueError):
            continue
        lo, hi = LIMITS[k]
        p[k] = min(hi, max(lo, x))
    return p


def _dancers(scenario: str, p: dict) -> tuple[list[Dancer], dict]:
    beat = 60.0 / p["bpm"]
    bars = max(1, int((p["duration"] - 1.5) / (8 * beat)))
    lead_kw = dict(x0=-0.45, yaw0=np.radians(50))
    fol_kw = dict(x0=0.45, z0=0.1, yaw0=np.radians(-50), height_scale=p["height_ratio"], start=0.5 + p["follow_delay"])
    extra: dict = {}
    if scenario == "side_taps":
        return [Dancer(yaw0=0.0, segments=[("basic", bars)])], {"bpm_override": min(p["bpm"], 110.0)}
    if scenario in ("single_turn", "double_turn"):
        n = 2 if scenario == "double_turn" else 1
        half = max(1, bars // 2)
        lead = Dancer(**lead_kw, segments=[("basic", bars)])
        fol = Dancer(**fol_kw, segments=[("basic", half), ("turn", 1.0 * n + 0.2, "right", n), ("basic", half)])
        return [lead, fol], extra
    if scenario == "crossing":
        lead = Dancer(x0=-1.0, segments=[("pause", 1.0), ("walk", 3.0, 2.0), ("basic", max(1, bars - 1))])
        fol = Dancer(x0=1.0, z0=-1.0, height_scale=p["height_ratio"], start=0.5 + p["follow_delay"],
                     segments=[("pause", 1.0), ("walk", 3.0, -2.0), ("basic", max(1, bars - 1))])
        return [lead, fol], {"swap_ids_at": 2.8, "occlude": [(1, 2.3, 2.8)]}
    if scenario == "proportions":
        lead = Dancer(**{**lead_kw}, height_scale=1.15, segments=[("basic", bars)])
        fol = Dancer(**{**fol_kw, "height_scale": 0.8}, segments=[("basic", bars)])
        return [lead, fol], extra
    if scenario == "timing":
        fol_kw["start"] = 0.5 + max(p["follow_delay"], 0.15)
    lead = Dancer(**lead_kw, segments=[("basic", bars)])
    fol = Dancer(**fol_kw, segments=[("basic", bars)])
    if scenario == "occlusion":
        extra["occlude"] = [(1, 3.0, 4.0)]
    return [lead, fol], extra


def build(scenario: str, params: dict | None = None, aspect: float = 16 / 9) -> dict:
    """Generate a scenario, analyse it, and score it against its ground truth."""
    if scenario not in SCENARIOS:
        raise ValueError("unknown scenario")
    p = _clean(params)
    if scenario == "noisy":
        p["noise_px"] = max(p["noise_px"], 5.0)
        p["missing"] = max(p["missing"], 0.15)
    dancers, extra = _dancers(scenario, p)
    bpm = extra.pop("bpm_override", p["bpm"])
    occlude = list(extra.pop("occlude", []))
    if p["occlusion"] and len(dancers) > 1 and not occlude:
        occlude = [(1, p["duration"] * 0.4, p["duration"] * 0.4 + 1.0)]
    seq, truth = generate(dancers, duration=p["duration"], bpm=bpm, aspect=aspect,
                          noise=p["noise_px"] / 1080.0, seed=17, occlude=occlude, **extra)
    if p["missing"] > 0:
        rng = np.random.default_rng(23)
        drop = rng.random(seq.conf.shape) < p["missing"]
        seq.conf[drop] = 0.0
        seq.xy[drop] = np.nan
    roles = ["lead", "follow", None, None]
    seq.roles = roles[:seq.n_persons]
    result = analyse_sequence(seq, include_series=True)
    acc = accuracy_vs_truth(result, truth, float(seq.timestamps[-1]) - 0.1)
    gt_events = []
    for j, g in enumerate(truth["dancers"]):
        gt_events += [{"type": "step", "t": round(s["t"], 3), "dancer": j, "foot": s["foot"]} for s in g["steps"]]
        gt_events += [{"type": "tap", "t": round(s["t"], 3), "dancer": j, "foot": s["foot"]} for s in g["taps"]]
        gt_events += [{"type": "turn", "t": round(s["t"], 3), "t_end": round(s["t_end"], 3), "dancer": j,
                       "direction": s["direction"], "rotation_deg": s["rotation_deg"]} for s in g["turns"]]
        gt_events += [{"type": "pause", "t": round(s["t"], 3), "t_end": round(s["t_end"], 3), "dancer": j} for s in g["pauses"]]
    gt_events = [e for e in gt_events if e["t"] <= p["duration"]]
    pose = to_pose_json(seq)
    for f in pose["frames"]:
        for person in f["persons"]:
            person["label"] = roles[person["person_id"]] if person["person_id"] < 2 else None
    return {
        "synthetic": True,
        "label": "SYNTHETIC DEMONSTRATION DATA — generated stick-figure dancers, not real video",
        "scenario": scenario, "scenario_name": SCENARIOS[scenario], "params": {**p, "bpm": bpm},
        "aspect": aspect, "pose": pose, "analysis": result,
        "ground_truth": {"events": sorted(gt_events, key=lambda e: e["t"]), "accuracy": acc,
                         "note": "Accuracy on synthetic data validates the algorithms only; it does not establish real-world accuracy."},
    }


def scenario_list() -> list[dict]:
    return [{"id": k, "name": v} for k, v in SCENARIOS.items()]
