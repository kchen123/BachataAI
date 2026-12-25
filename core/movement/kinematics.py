"""Per-dancer kinematic series from a cleaned PoseSequence.

All quantities are image-plane (2D) from monocular video. Distances are in body
units (BU, see normalise.py); angles in degrees; rates per second. Every series is
aligned to seq.timestamps and carries a confidence series (min confidence of the
landmarks involved). Kinds: MEASURED / DERIVED / INFERRED (see schema.py).
"""

from __future__ import annotations

import warnings

import numpy as np

from core.movement.normalise import body_centre, body_scale, leg_length, midpoint
from core.movement.schema import DERIVED, INFERRED, MEASURED, PoseSequence
from core.movement.smoothing import zero_phase_smooth

# (name, a, vertex, c) — interior angle at the vertex, 0..180°
JOINT_ANGLES = [
    ("left_elbow", "left_shoulder", "left_elbow", "left_wrist"),
    ("right_elbow", "right_shoulder", "right_elbow", "right_wrist"),
    ("left_shoulder", "left_hip", "left_shoulder", "left_elbow"),
    ("right_shoulder", "right_hip", "right_shoulder", "right_elbow"),
    ("left_hip", "left_shoulder", "left_hip", "left_knee"),
    ("right_hip", "right_shoulder", "right_hip", "right_knee"),
    ("left_knee", "left_hip", "left_knee", "left_ankle"),
    ("right_knee", "right_hip", "right_knee", "right_ankle"),
]


# ── geometry ─────────────────────────────────────────────────────────────────

def angle_at(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Interior angle ABC in degrees for [T,2] arrays; NaN where undefined."""
    v1, v2 = a - b, c - b
    n1, n2 = np.linalg.norm(v1, axis=-1), np.linalg.norm(v2, axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosv = np.sum(v1 * v2, axis=-1) / (n1 * n2)
    out = np.degrees(np.arccos(np.clip(cosv, -1, 1)))
    out[(n1 < 1e-9) | (n2 < 1e-9)] = np.nan
    return out


def line_tilt(p_left: np.ndarray, p_right: np.ndarray) -> np.ndarray:
    """Tilt of the right→left line from horizontal, degrees; + = left side higher in image."""
    d = p_left - p_right
    # image y grows downward → negate so "left higher" is positive
    ang = np.degrees(np.arctan2(-d[:, 1], np.abs(d[:, 0]) + 1e-12))
    return np.where(np.isfinite(d).all(axis=1), ang, np.nan)


def derivative(values: np.ndarray, ts: np.ndarray) -> np.ndarray:
    """Time derivative along axis 0 (central differences, NaN-aware)."""
    if len(ts) < 2:
        return np.full_like(values, np.nan, dtype=float)
    return np.gradient(values, ts, axis=0)


def speed(xy: np.ndarray, ts: np.ndarray) -> np.ndarray:
    return np.linalg.norm(derivative(xy, ts), axis=-1)


def unwrap_deg(a: np.ndarray) -> np.ndarray:
    out = a.copy()
    m = np.isfinite(a)
    if m.sum() > 1:
        out[m] = np.degrees(np.unwrap(np.radians(a[m])))
    return out


def robust_range(x: np.ndarray, lo: float = 10, hi: float = 90) -> float:
    v = x[np.isfinite(x)]
    if v.size < 5:
        return float("nan")
    return float(np.percentile(v, hi) - np.percentile(v, lo))


def nanmean(x) -> float:
    x = np.asarray(x, dtype=float)
    return float(np.nanmean(x)) if np.isfinite(x).any() else float("nan")


# ── per-dancer analysis ──────────────────────────────────────────────────────

def dancer_series(seq: PoseSequence, j: int, cfg: dict) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN slices are expected for unseen landmarks
        return _dancer_series(seq, j, cfg)


def _dancer_series(seq: PoseSequence, j: int, cfg: dict) -> dict:
    """Compute all per-dancer series. Returns {"scale":..., "series": {name: spec}}.

    spec = {"values": ndarray, "conf": ndarray, "unit", "kind", "description"}
    """
    ts = seq.timestamps
    T = seq.n_frames
    S = body_scale(seq, j)
    if not np.isfinite(S) or S <= 0:
        return {"scale": float("nan"), "series": {}, "unavailable": {"all": "dancer never sufficiently visible"}}
    P = lambda name: seq.point(name, j)  # noqa: E731
    series: dict = {}
    unavailable: dict = {}

    def add(name, values, conf, unit, kind, desc):
        series[name] = {"values": np.asarray(values, dtype=float), "conf": np.asarray(conf, dtype=float),
                        "unit": unit, "kind": kind, "description": desc}

    # 1. joint angles + angular velocity
    for name, a, b, c in JOINT_ANGLES:
        (pa, ca), (pb, cb), (pc, cc) = P(a), P(b), P(c)
        ang = angle_at(pa, pb, pc)
        conf = np.minimum(np.minimum(ca, cb), cc)
        add(f"angle.{name}", ang, conf, "deg", MEASURED,
            f"Interior {name.replace('_', ' ')} angle in the image plane (true 3D angle differs when the limb is not parallel to the camera).")
        add(f"angvel.{name}", derivative(ang, ts), conf, "deg/s", DERIVED,
            f"Rate of change of the {name.replace('_', ' ')} angle.")

    centre = body_centre(seq, j)
    centre_conf = np.minimum(P("left_hip")[1], P("right_hip")[1])
    sh_mid, sh_conf = midpoint(seq, "left_shoulder", "right_shoulder", j)
    hip_mid, hip_conf = midpoint(seq, "left_hip", "right_hip", j)

    # body centre motion
    c_bu = (centre - np.nanmedian(centre, axis=0)) / S
    add("centre.x", c_bu[:, 0], centre_conf, "BU", MEASURED, "Hip-centre horizontal position relative to its clip median (image right = +).")
    add("centre.y", -c_bu[:, 1], centre_conf, "BU", MEASURED, "Hip-centre vertical position relative to its clip median (up = +).")
    add("centre.speed", speed(centre / S, ts), centre_conf, "BU/s", DERIVED, "Hip-centre speed in the image plane.")

    # 10. vertical displacement (body bounce)
    add("vertical.hip", -c_bu[:, 1], centre_conf, "BU", MEASURED,
        "Vertical hip displacement (bounce/level changes). Includes camera motion if the camera moves.")

    # 2-3. foot trajectories (relative to hip centre and in the image)
    ankles = {}
    for side in ("left", "right"):
        pa, ca = P(f"{side}_ankle")
        ankles[side] = (pa, ca)
        rel = (pa - centre) / S
        add(f"foot.{side}.x", (pa[:, 0] - np.nanmedian(centre[:, 0])) / S, ca, "BU", MEASURED,
            f"{side.title()} ankle horizontal image position relative to the dancer's median hip position.")
        add(f"foot.{side}.y", -(pa[:, 1] - np.nanmedian(centre[:, 1])) / S, ca, "BU", MEASURED,
            f"{side.title()} ankle vertical image position relative to the dancer's median hip position (up = +).")
        add(f"foot.{side}.rel_x", rel[:, 0], np.minimum(ca, centre_conf), "BU", MEASURED,
            f"{side.title()} ankle horizontal offset from the hip centre.")
        add(f"foot.{side}.speed", speed(pa / S, ts), ca, "BU/s", DERIVED, f"{side.title()} ankle speed.")

    # 4. foot orientation (needs heel + toe landmarks)
    if seq.has("left_heel") and seq.has("left_big_toe"):
        for side in ("left", "right"):
            ph, ch = P(f"{side}_heel")
            pt, ct = P(f"{side}_big_toe")
            d = pt - ph
            ang = np.degrees(np.arctan2(-d[:, 1], d[:, 0]))
            add(f"foot.{side}.orientation", ang, np.minimum(ch, ct), "deg", MEASURED,
                f"{side.title()} heel→toe direction in the image (0 = pointing image-right, 90 = up).")
    else:
        unavailable["foot.orientation"] = f"layout '{seq.layout}' has no heel/toe landmarks"

    # 5. supporting leg & weight-transfer proxy
    la, lc = ankles["left"]
    ra, rc = ankles["right"]
    span = la[:, 0] - ra[:, 0]
    with np.errstate(invalid="ignore", divide="ignore"):
        w = (hip_mid[:, 0] - ra[:, 0]) / span
    valid = np.abs(span) > 0.12 * S
    w = np.where(valid, np.clip(w, 0, 1), np.nan)
    add("weight.left_proxy", w, np.minimum(np.minimum(lc, rc), hip_conf) * valid, "ratio", INFERRED,
        "Horizontal position of the hip centre between the ankles (1 = over left ankle, 0 = over right). "
        "A proxy for weight transfer only — not a measurement of weight distribution.")
    lsp = series["foot.left.speed"]["values"]
    rsp = series["foot.right.speed"]["values"]
    thr = cfg["step"]["speed_threshold"]
    support = np.full(T, np.nan)
    # 1 = left supporting, 0 = right, 0.5 = both/undetermined
    support[(lsp < thr) & (rsp >= thr)] = 1.0
    support[(rsp < thr) & (lsp >= thr)] = 0.0
    both = (lsp < thr) & (rsp < thr)
    support[both] = np.where(np.isfinite(w[both]), np.round(w[both] * 2) / 2, 0.5)
    add("support.left", support, np.minimum(lc, rc), "ratio", INFERRED,
        "Supporting-leg estimate (1 = left, 0 = right, 0.5 = both). Inferred from which foot is still and where the hips are.")

    # 7. shoulder and pelvis orientation
    for part, a, b in (("shoulder", "left_shoulder", "right_shoulder"), ("pelvis", "left_hip", "right_hip")):
        (pl, cl), (pr, cr) = P(a), P(b)
        conf = np.minimum(cl, cr)
        add(f"{part}.tilt", line_tilt(pl, pr), conf, "deg", MEASURED,
            f"{part.title()} line tilt from horizontal in the image (+ = dancer's left side higher).")
        dx = (pl[:, 0] - pr[:, 0]) / S
        width = np.linalg.norm(pl - pr, axis=-1) / S
        wmax = np.nanpercentile(width, 95) if np.isfinite(width).sum() >= 5 else np.nan
        cosf = np.clip(dx / wmax, -1, 1) if np.isfinite(wmax) and wmax > 0 else np.full(T, np.nan)
        add(f"{part}.facing_cos", cosf, conf, "cos", INFERRED,
            f"Apparent {part} facing from projected width: +1 facing camera, 0 side-on, -1 back to camera. "
            "Relies on correct left/right landmark labels.")
    add("twist.shoulder_minus_pelvis", series["shoulder.facing_cos"]["values"] - series["pelvis.facing_cos"]["values"],
        np.minimum(series["shoulder.facing_cos"]["conf"], series["pelvis.facing_cos"]["conf"]), "cos", INFERRED,
        "Difference between apparent shoulder and pelvis facing (torso twist / contra-body proxy).")

    # 8. torso inclination (hip-centre → shoulder-centre vs vertical)
    d = sh_mid - hip_mid
    incl = np.degrees(np.arctan2(d[:, 0], -d[:, 1]))
    add("torso.inclination", incl, np.minimum(sh_conf, hip_conf), "deg", MEASURED,
        "Torso lean from vertical in the image (+ = top of torso toward image right).")

    # 9. isolations (segment motion relative to the body's own frame)
    nose, nconf = P("nose")
    head_rel = (nose - sh_mid) / S
    head_rel -= np.nanmedian(head_rel, axis=0)
    add("isolation.head.x", head_rel[:, 0], np.minimum(nconf, sh_conf), "BU", DERIVED,
        "Head (nose) horizontal displacement relative to the shoulders, median removed.")
    chest_rel = (sh_mid - hip_mid) / S
    chest_rel -= np.nanmedian(chest_rel, axis=0)
    add("isolation.chest.x", chest_rel[:, 0], np.minimum(sh_conf, hip_conf), "BU", DERIVED,
        "Chest (shoulder centre) horizontal displacement relative to the hips, median removed.")
    add("isolation.chest.y", -chest_rel[:, 1], np.minimum(sh_conf, hip_conf), "BU", DERIVED,
        "Chest vertical displacement relative to the hips (lift/compress), median removed.")
    ank_mid = (la + ra) / 2
    hip_rel = (hip_mid - ank_mid) / S
    hip_rel -= np.nanmedian(hip_rel, axis=0)
    add("isolation.hip.x", hip_rel[:, 0], np.minimum(hip_conf, np.minimum(lc, rc)), "BU", DERIVED,
        "Hip horizontal displacement relative to the feet (hip sway), median removed.")
    st = series["shoulder.tilt"]["values"]
    add("isolation.shoulder.tilt", st - np.nanmedian(st), series["shoulder.tilt"]["conf"], "deg", DERIVED,
        "Shoulder-line tilt relative to its median (shoulder isolation / shimmy).")
    pt_ = series["pelvis.tilt"]["values"]
    add("isolation.hip.tilt", pt_ - np.nanmedian(pt_), series["pelvis.tilt"]["conf"], "deg", DERIVED,
        "Pelvis-line tilt relative to its median (hip lift / hip action).")

    # 14. arm trajectories (wrists relative to shoulder centre)
    for side in ("left", "right"):
        pw, cw = P(f"{side}_wrist")
        rel = (pw - sh_mid) / S
        add(f"arm.{side}.x", rel[:, 0], np.minimum(cw, sh_conf), "BU", MEASURED,
            f"{side.title()} wrist horizontal position relative to the shoulder centre.")
        add(f"arm.{side}.y", -rel[:, 1], np.minimum(cw, sh_conf), "BU", MEASURED,
            f"{side.title()} wrist vertical position relative to the shoulder centre (up = +).")
        add(f"arm.{side}.speed", speed(pw / S, ts), cw, "BU/s", DERIVED, f"{side.title()} wrist speed.")

    # overall activity
    act = np.nanmean(np.stack([series[k]["values"] for k in
                               ("centre.speed", "foot.left.speed", "foot.right.speed", "arm.left.speed", "arm.right.speed")]), axis=0) \
        if T else np.zeros(0)
    act_conf = np.nanmean(np.stack([series[k]["conf"] for k in
                                    ("centre.speed", "foot.left.speed", "foot.right.speed", "arm.left.speed", "arm.right.speed")]), axis=0) \
        if T else np.zeros(0)
    add("activity", zero_phase_smooth(act, np.ones_like(act), ts, 0.15) if T > 2 else act, act_conf, "BU/s", DERIVED,
        "Overall movement intensity: mean speed of hips, ankles and wrists.")

    return {"scale": S, "leg_bu": leg_length(seq, j) / S, "series": series, "unavailable": unavailable}


# ── summaries ────────────────────────────────────────────────────────────────

def log_dimensionless_jerk(pos: np.ndarray, ts: np.ndarray) -> float:
    """LDLJ smoothness (Balasubramanian et al.). Higher (less negative) = smoother."""
    m = np.isfinite(pos).all(axis=1)
    if m.sum() < 10:
        return float("nan")
    p, t = pos[m], ts[m]
    v = np.gradient(p, t, axis=0)
    a = np.gradient(v, t, axis=0)
    j = np.gradient(a, t, axis=0)
    dur = t[-1] - t[0]
    vpeak = np.max(np.linalg.norm(v, axis=1))
    if dur <= 0 or vpeak <= 1e-9:
        return float("nan")
    integ = np.trapezoid(np.sum(j ** 2, axis=1), t)
    return float(-np.log(max(dur ** 3 / vpeak ** 2 * integ, 1e-12)))


def symmetry_index(left: float, right: float) -> float:
    """1 = perfectly symmetric, 0 = all on one side."""
    if not (np.isfinite(left) and np.isfinite(right)) or (left + right) <= 1e-9:
        return float("nan")
    return float(1 - abs(left - right) / (left + right))


def path_length(xy: np.ndarray) -> float:
    d = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    return float(np.nansum(d))


def summarise_dancer(seq: PoseSequence, j: int, ds: dict, events: list[dict]) -> dict:
    s = ds["series"]
    if not s:
        return {}
    ts = seq.timestamps
    S = ds["scale"]
    dur = float(ts[-1] - ts[0]) if len(ts) > 1 else 0.0
    steps = [e for e in events if e["type"] == "step"]
    taps = [e for e in events if e["type"] == "tap"]
    turns = [e for e in events if e["type"] == "turn"]
    v = lambda k: s[k]["values"]  # noqa: E731

    def stat(k, fn=robust_range):
        return round(fn(v(k)), 3) if k in s and np.isfinite(fn(v(k))) else None

    lw, _ = seq.point("left_wrist", j)
    rw, _ = seq.point("right_wrist", j)
    la, _ = seq.point("left_ankle", j)
    ra, _ = seq.point("right_ankle", j)
    lk_r, rk_r = robust_range(v("angle.left_knee")), robust_range(v("angle.right_knee"))

    def _r(x, n=3):
        return round(float(x), n) if x is not None and np.isfinite(x) else None

    step_len = [e["data"]["length_leg"] for e in steps if e["data"].get("length_leg") is not None]
    out = {
        "duration_sec": round(dur, 3),
        "steps": len(steps), "taps": len(taps), "turns": len(turns),
        "turn_rotation_deg": _r(sum(abs(e["data"]["rotation_deg"]) for e in turns), 0),
        "cadence_steps_per_min": _r(len(steps) / dur * 60, 1) if dur > 0 else None,
        "step_length_leg_median": _r(np.median(step_len)) if step_len else None,
        "vertical_range_bu": stat("vertical.hip"),
        "isolation_range": {
            "head_x_bu": stat("isolation.head.x"), "chest_x_bu": stat("isolation.chest.x"),
            "chest_y_bu": stat("isolation.chest.y"), "hip_x_bu": stat("isolation.hip.x"),
            "shoulder_tilt_deg": stat("isolation.shoulder.tilt"), "hip_tilt_deg": stat("isolation.hip.tilt"),
        },
        "torso_inclination_mean_deg": stat("torso.inclination", nanmean),
        "torso_inclination_range_deg": stat("torso.inclination"),
        "symmetry": {
            "wrist_path": _r(symmetry_index(path_length(lw / S), path_length(rw / S))),
            "ankle_path": _r(symmetry_index(path_length(la / S), path_length(ra / S))),
            "knee_range": _r(symmetry_index(lk_r, rk_r)),
        },
        "smoothness_ldlj": {
            "hip_centre": _r(log_dimensionless_jerk(body_centre(seq, j) / S, ts), 2),
            "left_wrist": _r(log_dimensionless_jerk(lw / S, ts), 2),
            "right_wrist": _r(log_dimensionless_jerk(rw / S, ts), 2),
        },
        "stability": _stability(s),
        "arm_path_bu": {"left": _r(path_length(lw / S), 2), "right": _r(path_length(rw / S), 2)},
        "mean_activity_bu_s": stat("activity", nanmean),
    }
    return out


def _stability(s: dict) -> dict:
    """Postural stability indicators (INFERRED proxies, not balance measurements)."""
    incl = s["torso.inclination"]["values"]
    hipx = s["isolation.hip.x"]["values"]
    act = s["activity"]["values"]
    still = act < np.nanpercentile(act, 30) if np.isfinite(act).sum() > 10 else np.zeros_like(act, dtype=bool)
    sd = lambda x: round(float(np.nanstd(x)), 3) if np.isfinite(x).sum() > 5 else None  # noqa: E731
    return {
        "torso_inclination_sd_deg": sd(incl),
        "hip_over_feet_sd_bu_when_still": sd(hipx[still]) if still.any() else None,
        "kind": INFERRED,
    }
