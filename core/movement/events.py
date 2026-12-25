"""Movement events: steps, taps, turns, pauses, segmentation candidates.

Event shape (schema paso.movement.v1):
  {"type", "t", "t_end"?, "dancer", "kind", "confidence", "data": {...}}
Times are seconds on the video timeline (frame timestamps from the pose file).
"""

from __future__ import annotations

import numpy as np

from core.movement.schema import INFERRED, MEASURED, PoseSequence


def _runs(mask: np.ndarray):
    if not mask.any():
        return []
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.where(d == 1)[0].tolist(), np.where(d == -1)[0].tolist()))


def _ev(type_, t, dancer, kind, conf, data, t_end=None):
    e = {"type": type_, "t": round(float(t), 3), "dancer": dancer, "kind": kind,
         "confidence": round(float(conf), 3), "data": data}
    if t_end is not None:
        e["t_end"] = round(float(t_end), 3)
    return e


def image_direction(dx: float, dy_up: float) -> str:
    """Coarse image-plane direction label for a displacement (screen terms)."""
    if abs(dx) >= abs(dy_up):
        return "screen_right" if dx > 0 else "screen_left"
    return "screen_up" if dy_up > 0 else "screen_down"


def _win_median(w: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    """Per-coordinate median of the fully finite rows of a small [n,2] window (fast path;
    np.nanmedian on tiny 2-D arrays goes through a slow masked-array route)."""
    ok = np.isfinite(w).all(axis=1)
    return np.median(w[ok], axis=0) if ok.any() else fallback


def _arrival_time(pos: np.ndarray, ts: np.ndarray, a: int, b: int, p0: np.ndarray, p1: np.ndarray,
                  remaining: float = 0.05) -> float:
    """When the foot arrives: first time (sub-frame, linear) the ankle is within `remaining`
    of its total displacement from the landing position. Falls back to the swing end.
    Speed thresholds alone report landings late, because the ankle decelerates before
    the swing is over; arrival matches foot contact more closely (matters for musicality)."""
    total = float(np.linalg.norm(p1 - p0))
    if total < 1e-9:
        return float(ts[b])
    tol = remaining * total
    d = np.linalg.norm(pos[a:b + 1] - p1, axis=1)
    for i in range(1, len(d)):
        if np.isfinite(d[i]) and d[i] <= tol:
            if np.isfinite(d[i - 1]) and d[i - 1] > d[i]:
                f = (d[i - 1] - tol) / (d[i - 1] - d[i])
                return float(ts[a + i - 1] + f * (ts[a + i] - ts[a + i - 1]))
            return float(ts[a + i])
    return float(ts[b])


def detect_steps(seq: PoseSequence, j: int, ds: dict, cfg: dict, dancer: int) -> list[dict]:
    """Foot landings. A swing is a run where ankle speed exceeds a threshold
    (with hysteresis); the landing is a step if the foot moved, else a tap."""
    s = ds["series"]
    ts = seq.timestamps
    S = ds["scale"]
    leg = ds.get("leg_bu") or 1.8
    thr = cfg["step"]["speed_threshold"]
    min_stance = cfg["step"]["min_stance_sec"]
    min_disp = cfg["step"].get("min_displacement_bu", 0.25)
    travel_min = cfg["step"].get("travel_min_bu", 0.2)
    from core.movement.normalise import body_centre
    centre = body_centre(seq, j)
    events = []
    for side in ("left", "right"):
        sp = s[f"foot.{side}.speed"]["values"]
        conf = s[f"foot.{side}.speed"]["conf"]
        pos, _ = seq.point(f"{side}_ankle", j)
        if np.isfinite(sp).sum() < 5:
            continue
        # hysteresis: enter swing above thr, leave below 0.6*thr
        swing = np.zeros(len(sp), dtype=bool)
        on = False
        for i, v in enumerate(sp):
            if not np.isfinite(v):
                on = False
                continue
            on = v > thr if not on else v > 0.6 * thr
            swing[i] = on
        for a, b in _runs(swing):
            # rest positions: median of the stance frames around the swing
            pre = slice(max(0, a - 4), a)
            post = slice(b, min(len(sp), b + 4))
            p0 = _win_median(pos[pre], pos[max(0, a - 1)])
            p1 = _win_median(pos[post], pos[min(len(sp) - 1, b)])
            if not (np.isfinite(p0).all() and np.isfinite(p1).all()):
                continue
            land = min(b, len(ts) - 1)
            t_land = _arrival_time(pos, ts, a, land, p0, p1)
            disp = (p1 - p0) / S
            dist = float(np.linalg.norm(disp))
            # did the whole body travel with this step? (hip centre, same windows)
            c0 = _win_median(centre[pre], centre[max(0, a - 1)])
            c1 = _win_median(centre[post], centre[min(len(sp) - 1, b)])
            travel = float(np.linalg.norm(c1 - c0) / S) if np.isfinite(c0).all() and np.isfinite(c1).all() else None
            c = float(np.nanmean(conf[a:b + 1])) if b > a else float(conf[a])
            # weight transfer onto the landing foot? (hip-centre proxy, after landing)
            wl = s["weight.left_proxy"]["values"]
            after = wl[land:min(len(wl), land + max(3, int(0.25 / max(np.median(np.diff(ts)), 1e-3))))]
            before = wl[max(0, a - 3):a + 1]
            transfer = None
            if np.isfinite(after).sum() >= 2 and np.isfinite(before).sum() >= 1:
                w_after, w_before = float(np.nanmean(after)), float(np.nanmean(before))
                gained = (w_after - w_before) if side == "left" else (w_before - w_after)
                on_foot = w_after > 0.6 if side == "left" else w_after < 0.4
                transfer = bool(on_foot or gained > 0.25)
            if dist >= min_disp and transfer is not False:
                events.append(_ev("step", t_land, dancer, MEASURED, c, {
                    "foot": side,
                    "start_t": round(float(ts[a]), 3),
                    "displacement_bu": [round(float(disp[0]), 3), round(float(-disp[1]), 3)],
                    "direction_image": image_direction(disp[0], -disp[1]),
                    "length_bu": round(dist, 3),
                    "length_leg": round(dist / leg, 3) if leg else None,
                    "length_note": "estimated, image-plane; foreshortened when stepping toward/away from camera",
                    "weight_transfer": transfer,
                    "travel_bu": round(travel, 3) if travel is not None else None,
                    "travelling": bool(travel is not None and travel >= travel_min),
                }))
            else:
                events.append(_ev("tap", t_land, dancer, INFERRED, c, {
                    "foot": side, "start_t": round(float(ts[a]), 3),
                    "length_bu": round(dist, 3), "weight_transfer": transfer,
                    "travel_bu": round(travel, 3) if travel is not None else None,
                    "note": "foot moved without a detected weight transfer (inferred)"}))
    events.sort(key=lambda e: e["t"])
    return events


def detect_turns(seq: PoseSequence, j: int, ds: dict, cfg: dict, dancer: int) -> list[dict]:
    """Turns from apparent facing (projected shoulder/pelvis width sign).

    front (cos > 0.25) → back (cos < -0.25) → front within max_turn_sec = one full turn.
    Direction (dancer's own left/right) from which side the nose is on while turning
    away from the camera. INFERRED: relies on correct left/right landmark labels.
    """
    s = ds["series"]
    ts = seq.timestamps
    cs = s["shoulder.facing_cos"]["values"]
    cp = s["pelvis.facing_cos"]["values"]
    cosf = np.nanmean(np.stack([cs, cp]), axis=0) if np.isfinite(cp).any() else cs
    conf = np.nanmean(np.stack([s["shoulder.facing_cos"]["conf"], s["pelvis.facing_cos"]["conf"]]), axis=0)
    max_turn = cfg["turn"]["max_turn_sec"]
    # hysteresis state per frame: 1 front, -1 back, 0 unknown/side
    state = np.zeros(len(cosf), dtype=int)
    cur = 0
    for i, c in enumerate(cosf):
        if np.isfinite(c):
            if c > 0.25:
                cur = 1
            elif c < -0.25:
                cur = -1
        state[i] = cur
    flips = [i for i in range(1, len(state)) if state[i] != 0 and state[i - 1] != 0 and state[i] != state[i - 1]]

    # nose side relative to shoulder centre (in BU) → sign of rotation
    nose, nconf = seq.point("nose", j)
    lsh, _ = seq.point("left_shoulder", j)
    rsh, _ = seq.point("right_shoulder", j)
    nose_off = (nose[:, 0] - (lsh[:, 0] + rsh[:, 0]) / 2) / ds["scale"]

    def direction_before(i_flip):
        lo = max(0, i_flip - int(0.6 / max(np.median(np.diff(ts)), 1e-3)))
        m = slice(lo, i_flip + 1)
        w = np.where((nconf[m] > 0.3) & np.isfinite(nose_off[m]), 1.0, 0.0)
        if w.sum() == 0:
            return None, 0.0
        val = float(np.sum(w * np.nan_to_num(nose_off[m])) / w.sum())
        # facing camera and nose moves toward image right → dancer turning to their LEFT
        if state[i_flip - 1] == 1:
            return ("left" if val > 0 else "right"), min(1.0, abs(val) / 0.1)
        return ("right" if val > 0 else "left"), min(1.0, abs(val) / 0.1)

    # facing is changing: |d cos/dt| above min_rate (per second), on the cos signal lightly smoothed
    dt = np.gradient(ts) if len(ts) > 1 else np.ones(len(ts))
    cs_fill = np.where(np.isfinite(cosf), cosf, 0.0)
    win = max(1, int(round(0.1 / max(float(np.median(dt)), 1e-3))))
    cs_s = np.convolve(cs_fill, np.ones(win) / win, mode="same") if win > 1 else cs_fill
    rotating = np.isfinite(cosf) & (np.abs(np.gradient(cs_s) / np.maximum(dt, 1e-6)) > cfg["turn"].get("min_rate", 0.8))

    events = []
    used = set()
    k = 0
    while k < len(flips):
        i1 = flips[k]
        # chain consecutive flips within the time window
        chain = [i1]
        while k + 1 < len(flips) and ts[flips[k + 1]] - ts[chain[-1]] <= max_turn / 2 + 0.25 \
                and ts[flips[k + 1]] - ts[chain[0]] <= max_turn * 2:
            k += 1
            chain.append(flips[k])
        k += 1
        if len(chain) < 2:
            continue  # a single flip = facing changed (half turn) — reported below
        n_half = len(chain)
        # start/end: extend outwards from the first/last flip while the body is still rotating,
        # i.e. apparent facing is still changing. An absolute |cos| level is not used: a dancer
        # standing at an angle to the camera rests well below |cos| = 1.
        a = chain[0]
        while a > 0 and rotating[a - 1] and abs(cosf[a - 1]) < 0.97 and ts[chain[0]] - ts[a - 1] < max_turn / 2:
            a -= 1
        b = chain[-1]
        while b < len(cosf) - 1 and rotating[b + 1] and abs(cosf[b + 1]) < 0.97 and ts[b + 1] - ts[chain[-1]] < max_turn / 2:
            b += 1
        d, dconf = direction_before(chain[0])
        c = float(np.nanmean(conf[a:b + 1])) * (0.5 + 0.5 * dconf)
        events.append(_ev("turn", ts[a], dancer, INFERRED, c, {
            "rotation_deg": 180 * n_half,
            "full_turns": n_half // 2,
            "direction": d,
            "direction_note": "dancer's own left/right; inferred from head position",
        }, t_end=ts[b]))
        used.update(chain)
    for i in flips:
        if i not in used:
            events.append(_ev("facing_change", ts[i], dancer, INFERRED, float(conf[i]),
                              {"to": "away_from_camera" if state[i] == -1 else "toward_camera"}))
    return events


def detect_pauses(seq: PoseSequence, ds: dict, cfg: dict, dancer: int) -> list[dict]:
    act = ds["series"]["activity"]["values"]
    ts = seq.timestamps
    thr, min_sec = cfg["pause"]["speed_threshold"], cfg["pause"]["min_sec"]
    out = []
    for a, b in _runs(np.nan_to_num(act, nan=np.inf) < thr):
        if ts[b - 1] - ts[a] >= min_sec:
            out.append(_ev("pause", ts[a], dancer, MEASURED, 0.8, {"mean_activity": round(float(np.nanmean(act[a:b])), 3)},
                           t_end=ts[b - 1]))
    return out


def segment_candidates(seq: PoseSequence, ds: dict, events: list[dict], dancer: int,
                       min_gap_sec: float = 1.0) -> list[dict]:
    """Candidate boundaries for movement segmentation (to be refined by music phrasing in M4)."""
    ts = seq.timestamps
    cands = []
    for e in events:
        if e["type"] == "pause":
            cands += [(e["t"], "pause_start", 0.7), (e["t_end"], "pause_end", 0.7)]
        elif e["type"] == "turn":
            cands += [(e["t"], "turn_start", 0.6), (e["t_end"], "turn_end", 0.6)]
    # activity novelty: large change in mean activity between adjacent 1 s windows
    act = ds["series"]["activity"]["values"]
    if len(ts) > 10:
        dt = float(np.median(np.diff(ts))) or 1 / 30
        w = max(3, int(round(1.0 / dt)))
        for i in range(w, len(act) - w, max(1, w // 4)):
            l, r = np.nanmean(act[i - w:i]), np.nanmean(act[i:i + w])
            if np.isfinite(l) and np.isfinite(r):
                nov = abs(r - l) / max(l, r, 1e-6)
                if nov > 0.6:
                    cands.append((float(ts[i]), "activity_change", round(min(1.0, nov), 3)))
    cands.sort()
    out = []
    for t, reason, score in cands:
        if out and t - out[-1]["t"] < min_gap_sec:
            prev = out[-1]
            prev["data"]["reasons"].append(reason)
            if score > prev["confidence"]:
                prev["confidence"] = round(float(score), 3)
                prev["data"]["reason"] = reason
            continue
        out.append(_ev("segment_boundary", t, dancer, INFERRED, score, {"reason": reason, "reasons": [reason]}))
    return out


def tag_steps_during_turns(events: list[dict]) -> None:
    """Mark steps/taps inside a turn window (turn steps / pivots), in place."""
    turns = [(e["t"] - 0.1, e["t_end"] + 0.1) for e in events if e["type"] == "turn"]
    for e in events:
        if e["type"] in ("step", "tap"):
            e["data"]["during_turn"] = any(a <= e["t"] <= b for a, b in turns)


def classify_turn_footwork(events: list[dict], pivot_max_bu: float = 0.5, travel_min_bu: float = 0.2) -> None:
    """Re-label foot movements inside turns, in place.

    Inside a detected turn window (slightly extended at the end, where the feet settle),
    a foot movement is a rotational foot movement ("pivot") when the foot stays close to
    where it started (< pivot_max_bu) or the body centre did not travel (a spot turn).
    Movements in a travelling turn stay steps/taps and are marked as turn steps.
    INFERRED: depends on the turn detection and on ankle landmarks during rotation.
    """
    turns = [(e["t"] - 0.15, e["t_end"] + 0.25) for e in events if e["type"] == "turn"]
    for e in events:
        if e["type"] not in ("step", "tap"):
            continue
        inside = any(a <= e["t"] <= b for a, b in turns)
        e["data"]["during_turn"] = inside
        travel = e["data"].get("travel_bu")
        small = (e["data"].get("length_bu") or 0.0) < pivot_max_bu
        stationary = travel is not None and travel < travel_min_bu
        if inside and (small or stationary):
            e["data"]["was"] = e["type"]
            e["type"] = "pivot"
            e["kind"] = INFERRED
            e["data"]["note"] = "rotational foot movement inside a turn (inferred)"


def mark_reliability(events: list[dict], min_conf: float = 0.5) -> None:
    """Flag events whose landmark confidence is too low to rely on."""
    for e in events:
        e["reliable"] = bool(e.get("confidence", 0) >= min_conf)
