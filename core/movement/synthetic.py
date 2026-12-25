"""Synthetic dancers with ground truth, for tests and the benchmark harness.

A simple 3D stick body (metres, body frame: X = dancer's left, Y = up, Z = forward)
is posed procedurally (steps, weight shifts, hip action, arms, turns) and projected
orthographically onto the image: at yaw 0 the dancer faces the camera; increasing
yaw = turning to the dancer's own LEFT. Output is a PoseSequence in COCO-17
(optionally Halpe-26 with heels/toes) plus a ground-truth dict.

These are idealised fixtures: they validate the algorithms, not real-world accuracy.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from core.movement.schema import LAYOUTS, PoseSequence, layout_index

# body dimensions (m) — scaled per dancer by `height_scale`
HIP_H, SH_H, NOSE_H, EYE_H, EAR_H = 0.95, 1.45, 1.62, 1.66, 1.63
HIP_W, SH_W = 0.10, 0.19
THIGH, SHIN, ANKLE_H = 0.45, 0.43, 0.07
UPPER_ARM, FOREARM = 0.30, 0.27


def _smoothstep(u):
    u = np.clip(u, 0, 1)
    return u * u * (3 - 2 * u)


def _rot(yaw):
    """Body→world rotation about the vertical axis (world x = image right, z = toward camera)."""
    c, s = np.cos(yaw), np.sin(yaw)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def _ik(hip, ankle, l1, l2, fwd):
    d = ankle - hip
    dist = np.linalg.norm(d)
    dist_c = min(dist, l1 + l2 - 1e-6)
    u = d / max(dist, 1e-9)
    a = (l1 * l1 - l2 * l2 + dist_c * dist_c) / (2 * dist_c)
    h = np.sqrt(max(l1 * l1 - a * a, 0.0))
    n = fwd - np.dot(fwd, u) * u
    n = n / max(np.linalg.norm(n), 1e-9)
    return hip + a * u + h * n


@dataclass
class Dancer:
    x0: float = 0.0               # world x of starting centre (m)
    z0: float = 0.0               # depth (m); larger = nearer the camera
    yaw0: float = 0.0             # radians
    height_scale: float = 1.0
    arm_abduction_deg: float = 30.0
    elbow_mean_deg: float = 110.0
    elbow_amp_deg: float = 25.0
    knee_dip_m: float = 0.04      # vertical bounce amplitude
    start: float = 0.5            # time the choreography starts (s)
    segments: list = field(default_factory=list)  # [("basic", bars) | ("turn", sec, "left"/"right") | ("pause", sec) | ("walk", sec, dx_m)]


def _plan(d: Dancer, bpm: float, fps: float, duration: float):
    """Build time-indexed plans: feet keyframes, weight, yaw, centre walk, ground truth."""
    beat = 60.0 / bpm
    n = int(round(duration * fps))
    ts = np.arange(n) / fps
    yaw = np.full(n, d.yaw0)
    walk = np.zeros((n, 2))  # world xz offset of the body centre (beyond feet)
    gt = {"steps": [], "taps": [], "turns": [], "pauses": [], "beat_sec": beat}
    moves = {"left": [], "right": []}   # (t0, t1, from_lat, to_lat, lift) in lateral metres
    weight_kf = [(0.0, 0.5)]
    lat = {"left": HIP_W, "right": -HIP_W}
    t = d.start
    for seg in d.segments:
        kind = seg[0]
        if kind == "basic":
            bars = seg[1]
            # side basic: 1 side, 2 together, 3 side, 4 tap together (no weight); mirror on 5-8
            pattern = [("left", "open", 1.0), ("right", "close", 0.0), ("left", "open", 1.0), ("right", "close", None),
                       ("right", "open", 0.0), ("left", "close", 1.0), ("right", "open", 0.0), ("left", "close", None)]
            for _ in range(bars):
                for foot, how, w in pattern:
                    other = "right" if foot == "left" else "left"
                    sgn = 1.0 if foot == "left" else -1.0
                    target = lat[other] + sgn * (2 * HIP_W + (0.30 if how == "open" else 0.0))
                    t_land = t + beat
                    t_lift = t_land - 0.6 * beat
                    tap = w is None
                    moves[foot].append((t_lift, t_land, lat[foot], target, 0.03 if tap else 0.05, tap))
                    disp = target - lat[foot]
                    lat[foot] = target
                    if tap:
                        gt["taps"].append({"t": t_land, "foot": foot, "lateral_m": disp})
                    else:
                        weight_kf += [(t_land - 0.05, weight_kf[-1][1]), (t_land + 0.08, w)]
                        gt["steps"].append({"t": t_land, "foot": foot, "lateral_m": disp})
                    t = t_land
        elif kind == "turn":
            dur, direction = seg[1], seg[2]
            n_turns = seg[3] if len(seg) > 3 else 1
            i0, i1 = int(t * fps), min(n, int((t + dur) * fps))
            sign = 1 if direction == "left" else -1
            base = yaw[i0] if i0 < n else yaw[-1]
            u = _smoothstep((ts[i0:i1] - t) / dur)
            yaw[i0:i1] = base + sign * 2 * np.pi * n_turns * u
            yaw[i1:] = base + sign * 2 * np.pi * n_turns
            gt["turns"].append({"t": t, "t_end": t + dur, "direction": direction, "rotation_deg": 360 * n_turns})
            t += dur
        elif kind == "pause":
            gt["pauses"].append({"t": t, "t_end": t + seg[1]})
            t += seg[1]
        elif kind == "walk":
            dur, dx = seg[1], seg[2]
            i0, i1 = int(t * fps), min(n, int((t + dur) * fps))
            u = _smoothstep((ts[i0:i1] - t) / dur)
            start = walk[i0 - 1, 0] if i0 > 0 else 0.0
            walk[i0:i1, 0] = start + dx * u
            walk[i1:, 0] = start + dx
            t += dur
    gt["end_t"] = t
    # motion clock: arms and bounce freeze during explicit pauses (a held pose)
    still = np.zeros(n, dtype=bool)
    for p_ in gt["pauses"]:
        still |= (ts >= p_["t"]) & (ts < p_["t_end"])
    gt["motion_clock"] = np.concatenate([[0.0], np.cumsum(~still[1:]) / fps])
    wk = np.array(weight_kf)
    weight = np.interp(ts, wk[:, 0], wk[:, 1])
    return ts, yaw, walk, moves, weight, gt


def _foot_lat(moves, foot, t, rest0):
    pos, lift = rest0, 0.0
    for (t0, t1, a, b, h, tap) in moves[foot]:
        if t < t0:
            break
        if t >= t1:
            pos = b
            continue
        u = (t - t0) / (t1 - t0)
        pos = a + (b - a) * _smoothstep(u)
        lift = h * np.sin(np.pi * u)
        break
    return pos, lift


def generate(dancers: list[Dancer], duration: float = 8.0, fps: float = 30.0, bpm: float = 130.0,
             aspect: float = 16 / 9, noise: float = 0.0, layout: str = "coco17", seed: int = 0,
             occlude: list[tuple[int, float, float]] | None = None, scale_px: float = 0.33,
             swap_ids_at: float | None = None) -> tuple[PoseSequence, dict]:
    """Render dancers into a PoseSequence.

    noise: Gaussian landmark noise (image units, image height = 1).
    occlude: [(dancer, t0, t1)] — dancer fully undetected in that window.
    swap_ids_at: simulate a tracker identity swap from this time on (columns exchanged).
    """
    rng = np.random.default_rng(seed)
    names = LAYOUTS[layout]
    idx = layout_index(layout)
    T = int(round(duration * fps))
    P = len(dancers)
    xy = np.full((T, P, len(names), 2), np.nan)
    conf = np.zeros((T, P, len(names)))
    truth = {"dancers": [], "fps": fps, "bpm": bpm, "aspect": aspect}
    for j, d in enumerate(dancers):
        ts, yaw, walk, moves, weight, gt = _plan(d, bpm, fps, duration)
        hs = d.height_scale
        mc = gt["motion_clock"]
        elbow_true = d.elbow_mean_deg + d.elbow_amp_deg * np.sin(2 * np.pi * mc / (2 * gt["beat_sec"]))
        knee_true = np.zeros((T, 2))
        hip_tilt_true = np.zeros(T)
        centre_y = np.zeros(T)
        for t_i, t in enumerate(ts):
            R = _rot(yaw[t_i])
            centre = np.array([d.x0 + walk[t_i, 0], 0.0, d.z0])
            lat_l, lift_l = _foot_lat(moves, "left", t, HIP_W)
            lat_r, lift_r = _foot_lat(moves, "right", t, -HIP_W)
            # feet in body frame (lateral only); pelvis over the weighted foot
            ank_l = np.array([lat_l, ANKLE_H + lift_l, 0.0]) * hs
            ank_r = np.array([lat_r, ANKLE_H + lift_r, 0.0]) * hs
            w = weight[t_i]
            pel_x = (w * lat_l + (1 - w) * lat_r)
            dip = d.knee_dip_m * (0.5 + 0.5 * np.cos(2 * np.pi * mc[t_i] / gt["beat_sec"]))
            # hip lift on taps: raise the tapping side
            tilt = 0.0
            for tap in gt["taps"]:
                if abs(t - tap["t"]) < 0.15:
                    tilt = (0.03 if tap["foot"] == "left" else -0.03) * (1 - abs(t - tap["t"]) / 0.15)
            hip_tilt_true[t_i] = tilt
            pel = np.array([pel_x * hs, (HIP_H - dip) * hs, 0.0])
            centre_y[t_i] = pel[1]
            hip_l = pel + np.array([HIP_W * hs, tilt * hs, 0])
            hip_r = pel + np.array([-HIP_W * hs, -tilt * hs, 0])
            fwd = np.array([0, 0, 1.0])
            knee_l = _ik(hip_l, ank_l, THIGH * hs, SHIN * hs, fwd)
            knee_r = _ik(hip_r, ank_r, THIGH * hs, SHIN * hs, fwd)
            for k_i, (h_, k_, a_) in enumerate(((hip_l, knee_l, ank_l), (hip_r, knee_r, ank_r))):
                v1, v2 = h_ - k_, a_ - k_
                knee_true[t_i, k_i] = np.degrees(np.arccos(np.clip(np.dot(v1, v2) / np.linalg.norm(v1) / np.linalg.norm(v2), -1, 1)))
            sh_c = np.array([pel[0], SH_H * hs - dip * hs, 0.0])
            sh_l = sh_c + np.array([SH_W * hs, 0, 0])
            sh_r = sh_c + np.array([-SH_W * hs, 0, 0])
            ab = np.radians(d.arm_abduction_deg)
            phi = np.radians(180 - elbow_true[t_i])
            pts = {}
            for side, sh, sx in (("left", sh_l, 1), ("right", sh_r, -1)):
                du = np.array([sx * np.sin(ab), -np.cos(ab), 0.0])
                # rotate in the frontal plane so the forearm folds upward/outward
                c, s = np.cos(sx * phi), np.sin(sx * phi)
                df = np.array([c * du[0] - s * du[1], s * du[0] + c * du[1], 0.0])
                el = sh + UPPER_ARM * hs * du
                wr = el + FOREARM * hs * df
                pts[f"{side}_elbow"], pts[f"{side}_wrist"] = el, wr
            head_c = np.array([pel[0], 0, 0])
            pts.update({
                "left_shoulder": sh_l, "right_shoulder": sh_r, "left_hip": hip_l, "right_hip": hip_r,
                "left_knee": knee_l, "right_knee": knee_r, "left_ankle": ank_l, "right_ankle": ank_r,
                "nose": head_c + np.array([0, (NOSE_H - dip) * hs, 0.10 * hs]),
                "left_eye": head_c + np.array([0.03 * hs, (EYE_H - dip) * hs, 0.08 * hs]),
                "right_eye": head_c + np.array([-0.03 * hs, (EYE_H - dip) * hs, 0.08 * hs]),
                "left_ear": head_c + np.array([0.07 * hs, (EAR_H - dip) * hs, 0.0]),
                "right_ear": head_c + np.array([-0.07 * hs, (EAR_H - dip) * hs, 0.0]),
            })
            if layout != "coco17":
                for side, ank in (("left", ank_l), ("right", ank_r)):
                    pts[f"{side}_heel"] = ank + np.array([0, -0.05 * hs, -0.05 * hs])
                    pts[f"{side}_big_toe"] = ank + np.array([0.02 * hs, -0.06 * hs, 0.15 * hs])
                    pts[f"{side}_small_toe"] = ank + np.array([0.05 * hs, -0.06 * hs, 0.12 * hs])
                pts["neck"] = sh_c + np.array([0, 0.05 * hs, 0])
                pts["head"] = head_c + np.array([0, (1.75 - dip) * hs, 0])
                pts["hip_center"] = pel
            cyaw = np.cos(yaw[t_i])
            for name, p in pts.items():
                if name not in idx:
                    continue
                wp = centre + R @ p
                ix = aspect / 2 + scale_px * wp[0]
                iy = 0.95 - scale_px * wp[1] - 0.02 * wp[2]  # slight depth cue
                k = idx[name]
                xy[t_i, j, k] = (ix, iy)
                c = 0.92
                if name in ("nose", "left_eye", "right_eye"):
                    c = 0.05 + 0.9 * max(cyaw, 0.0)
                elif name in ("left_ear", "right_ear"):
                    c = 0.6
                conf[t_i, j, k] = c
        truth["dancers"].append({
            **gt, "yaw_deg": np.degrees(yaw), "weight_left": weight, "elbow_deg": elbow_true,
            "knee_deg": knee_true, "hip_tilt_m": hip_tilt_true, "pelvis_height_m": centre_y,
            "height_scale": hs,
        })
    if noise > 0:
        xy = xy + rng.normal(0, noise, xy.shape)
        conf = np.clip(conf + rng.normal(0, 0.03, conf.shape), 0.01, 0.99) * (conf > 0)
    ts = np.arange(T) / fps
    for (dj, t0, t1) in occlude or []:
        m = (ts >= t0) & (ts < t1)
        xy[m, dj] = np.nan
        conf[m, dj] = 0.0
    if swap_ids_at is not None and P >= 2:
        m = ts >= swap_ids_at
        xy[m, 0], xy[m, 1] = xy[m, 1].copy(), xy[m, 0].copy()
        conf[m, 0], conf[m, 1] = conf[m, 1].copy(), conf[m, 0].copy()
    seq = PoseSequence(layout=layout, timestamps=ts, frame_nums=np.arange(T), xy=xy, conf=conf,
                       track_ids=list(range(P)), roles=[None] * P, aspect=aspect, aspect_known=True,
                       fps=fps, source={"format": "synthetic"})
    # stored pose JSON uses x normalised by width
    return seq, truth


def basic_couple(duration: float = 10.0, **kw) -> tuple[PoseSequence, dict]:
    """Lead and follow doing mirrored basics, facing each other at ~45° to camera."""
    lead = Dancer(x0=-0.45, z0=0.0, yaw0=np.radians(50), segments=[("basic", 3)])
    follow = Dancer(x0=0.45, z0=0.1, yaw0=np.radians(-50), height_scale=0.93, segments=[("basic", 3)])
    return generate([lead, follow], duration=duration, **kw)
