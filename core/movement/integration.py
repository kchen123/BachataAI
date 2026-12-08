"""Integration points for downstream PASO modules.

These consume the movement analysis result (schema paso.movement.v1) — never raw
video — so pose inference is never repeated:

- `llm_context`        → compact, caveated facts for the PASO Latin Dance LLM / coaching
- `align_to_beats`     → musicality (M4): event timing vs beat times
- `compare_dancers`    → instructor-vs-student (M6) / lead-vs-follow
- `progress_snapshot`  → progress tracking (M7) / J&J prep (M9): stable per-session numbers
"""

from __future__ import annotations

import numpy as np

from core.movement.schema import SCHEMA_VERSION


def llm_context(result: dict, max_events: int = 60) -> dict:
    """Structured, size-bounded input for an LLM. Carries kinds, confidence and caveats
    so the model can distinguish measurement from inference and refuse to over-claim."""
    dancers = []
    for d in result.get("dancers", []):
        dancers.append({
            "dancer": d["index"], "role": d.get("role"),
            "summary": d.get("summary", {}),
            "quality_flags": d["quality"]["flags"],
            "reliability": d["quality"]["reliability"],
            "unavailable": d.get("unavailable", {}),
        })
    keep = ("step", "tap", "turn", "pause", "segment_boundary")
    events = [{k: e[k] for k in ("type", "t", "t_end", "dancer", "kind", "confidence") if k in e}
              | {"data": {k: v for k, v in e["data"].items() if k not in ("length_note", "direction_note", "note")}}
              for e in result.get("events", []) if e["type"] in keep]
    if len(events) > max_events:
        idx = np.linspace(0, len(events) - 1, max_events).round().astype(int)
        events = [events[i] for i in idx]
    return {
        "schema": result.get("schema", SCHEMA_VERSION),
        "versions": result.get("versions"),
        "clip": {"duration_sec": result["input"]["timestamps"].get("duration_sec"),
                 "fps": result["input"].get("fps"), "dancers": len(dancers)},
        "global_quality_flags": result.get("quality", {}).get("flags", []),
        "dancers": dancers,
        "partner": [p["summary"] for p in result.get("pairs", [])],
        "events_sample": events,
        "caveats": result.get("caveats", []),
        "instructions_for_model": (
            "Treat 'measured' values as 2D image-plane observations, 'derived' as computations over them, and "
            "'inferred' as estimates. Do not state weight distribution, force, connection pressure, balance or "
            "absolute distances as facts. If reliability is 'degraded' or 'unavailable', say the video does not "
            "show enough to judge."
        ),
    }


def align_to_beats(event_times: list[float], beat_times: list[float], tolerance: float = 0.25) -> dict:
    """Offset of each event from its nearest beat (ms). Positive = after the beat."""
    if not event_times or not beat_times:
        return {"offsets_ms": [], "median_ms": None, "on_beat_ratio": None}
    beats = np.asarray(sorted(beat_times))
    offs = []
    for t in event_times:
        k = int(np.argmin(np.abs(beats - t)))
        d = t - beats[k]
        if abs(d) <= tolerance:
            offs.append(d * 1000)
    on = [abs(o) <= 80 for o in offs]
    return {"offsets_ms": [round(o, 1) for o in offs],
            "median_ms": round(float(np.median(offs)), 1) if offs else None,
            "on_beat_ratio": round(float(np.mean(on)), 3) if on else None,
            "matched": len(offs), "events": len(event_times)}


def _series(result: dict, dancer: int, name: str) -> np.ndarray | None:
    s = result["dancers"][dancer].get("series", {}).get(name)
    if not s:
        return None
    return np.array([np.nan if v is None else v for v in s["values"]], dtype=float)


def compare_dancers(result_a: dict, result_b: dict, dancer_a: int = 0, dancer_b: int = 0,
                    metrics: tuple = ("angle.left_knee", "angle.right_knee", "angle.left_elbow",
                                      "angle.right_elbow", "torso.inclination", "vertical.hip"),
                    max_points: int = 240) -> dict:
    """Time-aligned (DTW) comparison of two dancers, e.g. instructor vs student.
    Uses the existing DTW implementation; returns per-metric mean absolute differences."""
    from core.pose_matching import dtw_distance  # existing implementation
    A = [m for m in metrics if _series(result_a, dancer_a, m) is not None and _series(result_b, dancer_b, m) is not None]
    if not A:
        return {"metrics": [], "dtw_distance": None}

    def mat(res, d):
        X = np.stack([_series(res, d, m) for m in A], axis=1)
        col_mean = np.nanmean(X, axis=0)
        X = np.where(np.isfinite(X), X, col_mean)
        return np.nan_to_num(X)

    Xa, Xb = mat(result_a, dancer_a), mat(result_b, dancer_b)
    # the existing DTW is O(n·m) in Python: compare at ≤ max_points samples
    for_len = lambda X: X[np.linspace(0, len(X) - 1, min(len(X), max_points)).round().astype(int)]  # noqa: E731
    Xa, Xb = for_len(Xa), for_len(Xb)
    scale = np.maximum(np.nanstd(np.vstack([Xa, Xb]), axis=0), 1e-6)
    dist = float(dtw_distance(Xa / scale, Xb / scale))
    diffs = {m: round(float(abs(np.nanmean(Xa[:, i]) - np.nanmean(Xb[:, i]))), 2) for i, m in enumerate(A)}
    return {"metrics": A, "dtw_distance": round(dist, 4), "mean_abs_difference": diffs,
            "note": "Image-plane comparison; filming both dancers from a similar angle makes it meaningful."}


def progress_snapshot(result: dict) -> list[dict]:
    """Stable per-dancer numbers suitable for tracking over sessions."""
    out = []
    for d in result.get("dancers", []):
        s = d.get("summary") or {}
        out.append({
            "dancer": d["index"], "role": d.get("role"),
            "analysis_version": result.get("versions", {}).get("analysis"),
            "cadence_steps_per_min": s.get("cadence_steps_per_min"),
            "step_length_leg_median": s.get("step_length_leg_median"),
            "turns": s.get("turns"),
            "hip_isolation_range_bu": (s.get("isolation_range") or {}).get("hip_x_bu"),
            "smoothness_hip_ldlj": (s.get("smoothness_ldlj") or {}).get("hip_centre"),
            "quality_flags": d["quality"]["flags"],
        })
    return out
