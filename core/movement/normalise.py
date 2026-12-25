"""Body-proportion normalisation: express movement in body units, not pixels.

Body unit (BU) = median torso length (shoulder-midpoint to hip-midpoint) of that
dancer over the clip. Distances in BU are comparable across dancers of different
size, camera distance and resolution. These are image-plane (2D) quantities.
"""

from __future__ import annotations

import warnings

import numpy as np

from core.movement.schema import PoseSequence


def midpoint(seq: PoseSequence, a: str, b: str, person: int) -> tuple[np.ndarray, np.ndarray]:
    pa, ca = seq.point(a, person)
    pb, cb = seq.point(b, person)
    return (pa + pb) / 2.0, np.minimum(ca, cb)


def torso_length(seq: PoseSequence, person: int) -> np.ndarray:
    sh, _ = midpoint(seq, "left_shoulder", "right_shoulder", person)
    hp, _ = midpoint(seq, "left_hip", "right_hip", person)
    return np.linalg.norm(sh - hp, axis=-1)


def body_scale(seq: PoseSequence, person: int) -> float:
    """Robust body unit for one dancer. Falls back to other segments if torso is unseen."""
    tl = torso_length(seq, person)
    tl = tl[np.isfinite(tl) & (tl > 1e-4)]
    if tl.size >= 3:
        return float(np.median(tl))
    # fallbacks: thigh length × 1.1, shoulder width × 1.4
    for (a, b, f) in (("left_hip", "left_knee", 1.1), ("right_hip", "right_knee", 1.1),
                      ("left_shoulder", "right_shoulder", 1.4)):
        pa, _ = seq.point(a, person)
        pb, _ = seq.point(b, person)
        d = np.linalg.norm(pa - pb, axis=-1)
        d = d[np.isfinite(d) & (d > 1e-4)]
        if d.size >= 3:
            return float(np.median(d) * f)
    return float("nan")


def body_centre(seq: PoseSequence, person: int) -> np.ndarray:
    """Hip midpoint per frame; falls back to the mean of visible landmarks."""
    hp, _ = midpoint(seq, "left_hip", "right_hip", person)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # frames where the dancer is fully unseen
        fallback = np.nanmean(seq.xy[:, person], axis=1)
    return np.where(np.isfinite(hp), hp, fallback)


def leg_length(seq: PoseSequence, person: int) -> float:
    vals = []
    for side in ("left", "right"):
        h, _ = seq.point(f"{side}_hip", person)
        k, _ = seq.point(f"{side}_knee", person)
        a, _ = seq.point(f"{side}_ankle", person)
        d = np.linalg.norm(h - k, axis=-1) + np.linalg.norm(k - a, axis=-1)
        vals.append(d[np.isfinite(d)])
    v = np.concatenate(vals)
    return float(np.median(v)) if v.size else float("nan")
