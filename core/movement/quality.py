"""Data quality: landmark statistics, timestamp checks and reliability flags.

Flags tell downstream consumers (UI, coaching, LLM) when the visual data is too
weak to support a metric, so they can say "not enough information" instead of guessing.
"""

from __future__ import annotations

import numpy as np

from core.movement.normalise import body_scale
from core.movement.schema import PoseSequence


def timestamp_report(ts: np.ndarray, declared_fps: float | None) -> dict:
    if len(ts) < 2:
        return {"frames": int(len(ts)), "ok": False, "issues": ["too_few_frames"]}
    d = np.diff(ts)
    issues = []
    if (d <= 0).any():
        issues.append("non_monotonic_or_duplicate_timestamps")
    med = float(np.median(d[d > 0])) if (d > 0).any() else float("nan")
    irregular = float(np.mean(np.abs(d - med) > 0.5 * med)) if np.isfinite(med) else 1.0
    if irregular > 0.05:
        issues.append("irregular_frame_spacing")
    eff_fps = 1.0 / med if np.isfinite(med) and med > 0 else None
    if declared_fps and eff_fps and abs(eff_fps - declared_fps) / declared_fps > 0.2:
        issues.append("sampled_below_video_fps")  # pose service may skip frames
    if eff_fps and eff_fps < 12:
        issues.append("low_sample_rate")
    return {"frames": int(len(ts)), "duration_sec": round(float(ts[-1] - ts[0]), 3),
            "effective_fps": round(eff_fps, 2) if eff_fps else None, "declared_fps": declared_fps,
            "irregular_ratio": round(irregular, 3), "ok": not issues, "issues": issues}


def landmark_stats(seq: PoseSequence, j: int, min_conf: float) -> dict:
    c = seq.conf[:, j]
    present_frames = np.isfinite(seq.xy[:, j]).any(axis=(1, 2))
    body = c[:, :17] if c.shape[1] >= 17 else c
    vis = body >= min_conf
    pf = present_frames.sum()
    mean_conf = float(body[present_frames].mean()) if pf else 0.0
    missing = float(1 - vis[present_frames].mean()) if pf else 1.0
    S = body_scale(seq, j)
    # jitter: median |second difference| of landmark positions in body units. Smooth real motion
    # contributes ~a·dt² (tiny at video frame rates); frame-to-frame noise σ contributes ~√6·σ.
    jitter = float("nan")
    if pf > 10 and np.isfinite(S):
        x = seq.xy[:, j]
        d2 = np.linalg.norm(x[2:] - 2 * x[1:-1] + x[:-2], axis=-1) / S
        jitter = float(np.nanmedian(d2)) if np.isfinite(d2).any() else float("nan")
    per_kp = {}
    from core.movement.schema import LAYOUTS
    names = LAYOUTS[seq.layout]
    for k in range(min(len(names), c.shape[1])):
        if pf:
            per_kp[names[k]] = round(float(vis[present_frames, k].mean()) if k < vis.shape[1] else 0.0, 3)
    return {
        "frames_present": int(pf),
        "coverage": round(float(pf / max(len(present_frames), 1)), 3),
        "mean_confidence": round(mean_conf, 3),
        "missing_landmark_ratio": round(missing, 3),
        "jitter_bu": round(jitter, 4) if np.isfinite(jitter) else None,
        "body_height_image": round(float(S * 3.4), 3) if np.isfinite(S) else None,
        "landmark_visible_ratio": per_kp,
    }


def dancer_flags(stats: dict, seq: PoseSequence, ts_report: dict) -> list[str]:
    flags = []
    if stats["coverage"] < 0.5:
        flags.append("dancer_visible_less_than_half_the_clip")
    if stats["mean_confidence"] < 0.5:
        flags.append("low_landmark_confidence")
    if stats["missing_landmark_ratio"] > 0.3:
        flags.append("many_missing_landmarks")
    if stats["jitter_bu"] is not None and stats["jitter_bu"] > 0.06:
        flags.append("high_landmark_jitter")
    if stats["body_height_image"] is not None and stats["body_height_image"] < 0.15:
        flags.append("dancer_small_in_frame")
    vr = stats["landmark_visible_ratio"]
    if min(vr.get("left_ankle", 0), vr.get("right_ankle", 0)) < 0.6:
        flags.append("feet_often_not_visible")
    if min(vr.get("left_wrist", 0), vr.get("right_wrist", 0)) < 0.6:
        flags.append("wrists_often_not_visible")
    return flags


def metric_reliability(flags: list[str], ts_report: dict, layout: str) -> dict:
    """Which metric families are reliable for this dancer (ok / degraded / unavailable)."""
    feet_bad = "feet_often_not_visible" in flags
    low = "low_landmark_confidence" in flags or "high_landmark_jitter" in flags
    slow = "low_sample_rate" in ts_report.get("issues", [])

    def level(bad, degraded=False):
        return "unavailable" if bad else ("degraded" if degraded else "ok")

    return {
        "joint_angles": level(False, low),
        "steps": level(feet_bad, low or slow),
        "foot_orientation": "unavailable" if layout == "coco17" else level(feet_bad, low),
        "weight_transfer_proxy": level(feet_bad, True),   # always a proxy
        "turns": level(False, True),                        # depends on left/right labels
        "isolations": level(False, low),
        "arms": level("wrists_often_not_visible" in flags, low),
        "smoothness": level(False, low or slow),
    }


def camera_flags(seq: PoseSequence) -> list[str]:
    """Perspective/camera checks that 2D body units cannot absorb.

    Body units use each dancer's median torso length, which removes constant zoom and
    distance. If a dancer's apparent size changes a lot within the clip (walking toward
    or away from the camera, or zooming), distances and speeds drift and are flagged.
    Camera panning is NOT detected (partners moving together look the same as a pan).
    """
    from core.movement.normalise import torso_length
    flags = []
    for j in range(seq.n_persons):
        tl = torso_length(seq, j)
        tl = tl[np.isfinite(tl) & (tl > 1e-4)]
        if tl.size >= 20 and np.percentile(tl, 90) / np.percentile(tl, 10) > 1.4:
            flags.append(f"dancer{j}_apparent_size_changes_over_clip")
    return flags
