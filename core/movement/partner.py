"""Partner relations: distance, relative orientation, synchronisation, relative timing.

All image-plane. Distance is in body units of the pair (mean of both dancers' BU),
so it is relative, not metres. No claims about connection pressure or force.
"""

from __future__ import annotations

import numpy as np

from core.movement.normalise import body_centre
from core.movement.schema import DERIVED, INFERRED, MEASURED, PoseSequence


def _xcorr_lag(a: np.ndarray, b: np.ndarray, max_lag: int) -> tuple[float, int]:
    """Peak normalised cross-correlation and lag (frames) where b(t) ≈ a(t - lag)."""
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < 20:
        return float("nan"), 0
    a = np.where(m, a - np.nanmean(a[m]), 0.0)
    b = np.where(m, b - np.nanmean(b[m]), 0.0)
    best, best_lag = -np.inf, 0
    for lag in range(-max_lag, max_lag + 1):
        if lag >= 0:
            x, y, mm = a[:len(a) - lag], b[lag:], m[:len(a) - lag] & m[lag:]
        else:
            x, y, mm = a[-lag:], b[:lag], m[-lag:] & m[:lag]
        if mm.sum() < 10:
            continue
        x, y = x[mm], y[mm]
        den = np.sqrt(np.sum(x * x) * np.sum(y * y))
        if den < 1e-12:
            continue
        r = float(np.sum(x * y) / den)
        if r > best:
            best, best_lag = r, lag
    return (best if np.isfinite(best) else float("nan")), best_lag


def rolling_corr(a: np.ndarray, b: np.ndarray, win: int) -> np.ndarray:
    out = np.full(len(a), np.nan)
    h = win // 2
    for i in range(len(a)):
        x, y = a[max(0, i - h):i + h + 1], b[max(0, i - h):i + h + 1]
        m = np.isfinite(x) & np.isfinite(y)
        if m.sum() < max(5, win // 3):
            continue
        x, y = x[m] - x[m].mean(), y[m] - y[m].mean()
        den = np.sqrt(np.sum(x * x) * np.sum(y * y))
        out[i] = np.sum(x * y) / den if den > 1e-12 else np.nan
    return out


def pair_series(seq: PoseSequence, a: int, b: int, da: dict, db: dict) -> dict:
    ts = seq.timestamps
    scale = np.nanmean([da["scale"], db["scale"]])
    ca, cb = body_centre(seq, a), body_centre(seq, b)
    conf = np.minimum(da["series"]["centre.speed"]["conf"], db["series"]["centre.speed"]["conf"])
    d = (cb - ca) / scale
    series = {
        "distance": {"values": np.linalg.norm(d, axis=1), "conf": conf, "unit": "BU", "kind": MEASURED,
                     "description": "Hip-centre separation in the image, in the pair's body units (relative, not metres)."},
        "offset_x": {"values": d[:, 0], "conf": conf, "unit": "BU", "kind": MEASURED,
                     "description": "Horizontal offset of dancer B from dancer A (image right = +)."},
    }
    fa = da["series"]["shoulder.facing_cos"]["values"]
    fb = db["series"]["shoulder.facing_cos"]["values"]
    series["facing_diff"] = {
        "values": np.degrees(np.arccos(np.clip(fa, -1, 1))) - np.degrees(np.arccos(np.clip(fb, -1, 1))),
        "conf": np.minimum(da["series"]["shoulder.facing_cos"]["conf"], db["series"]["shoulder.facing_cos"]["conf"]),
        "unit": "deg", "kind": INFERRED,
        "description": "Difference in apparent facing angle (0 = same apparent orientation to camera). Sign-ambiguous.",
    }
    dt = float(np.median(np.diff(ts))) if len(ts) > 1 else 1 / 30
    win = max(5, int(round(2.0 / max(dt, 1e-3))))
    series["sync"] = {
        "values": rolling_corr(da["series"]["activity"]["values"], db["series"]["activity"]["values"], win),
        "conf": conf, "unit": "r", "kind": DERIVED,
        "description": "Rolling 2 s correlation of the two dancers' movement intensity (1 = moving together).",
    }
    return series


def pair_summary(seq: PoseSequence, ds_a: dict, ds_b: dict, ps: dict, events: list[dict], a: int, b: int) -> dict:
    ts = seq.timestamps
    dt = float(np.median(np.diff(ts))) if len(ts) > 1 else 1 / 30
    max_lag = max(1, int(round(0.5 / max(dt, 1e-3))))
    r, lag = _xcorr_lag(ds_a["series"]["activity"]["values"], ds_b["series"]["activity"]["values"], max_lag)
    # step timing: for each step of A, nearest step of B within 0.3 s
    sa = [e["t"] for e in events if e["dancer"] == a and e["type"] in ("step", "tap")]
    sb = np.array([e["t"] for e in events if e["dancer"] == b and e["type"] in ("step", "tap")])
    offs = []
    for t in sa:
        if sb.size:
            k = int(np.argmin(np.abs(sb - t)))
            if abs(sb[k] - t) <= 0.3:
                offs.append(sb[k] - t)
    dist = ps["distance"]["values"]

    def _r(x, n=3):
        return round(float(x), n) if x is not None and np.isfinite(x) else None

    return {
        "distance_bu": {"median": _r(np.nanmedian(dist)) if np.isfinite(dist).any() else None,
                        "min": _r(np.nanmin(dist)) if np.isfinite(dist).any() else None,
                        "max": _r(np.nanmax(dist)) if np.isfinite(dist).any() else None},
        "activity_correlation": _r(r),
        "activity_lag_sec": _r(lag * dt),
        "lag_note": "positive = dancer B's movement follows dancer A's by this much",
        "step_timing_offset_ms_median": _r(np.median(offs) * 1000, 0) if offs else None,
        "matched_steps": len(offs),
        "kind": "derived",
    }
