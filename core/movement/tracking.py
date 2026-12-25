"""Offline identity tracking for dancers.

The pose service links detections frame-to-frame greedily (IoU + distance) and can
swap identities when partners cross, turn or occlude each other. `retrack` re-links
the stored detections with:
  1. constant-velocity motion prediction (dancers keep moving through a crossing),
  2. optimal (not greedy) assignment over all dancers,
  3. pose-shape similarity as a secondary cue,
  4. occlusion recovery: a dancer's identity stays reserved while they're unseen,
     with a widening search radius, so they're re-acquired instead of reassigned.
Identities and lead/follow roles are anchored to the first frame where each dancer
appears (where role labelling happens), so roles stay with the same person.
"""

from __future__ import annotations

import itertools

import numpy as np

from core.movement.schema import PoseSequence


def _centre(xy: np.ndarray, idx: dict) -> np.ndarray:
    """xy [K,2] → hip midpoint, else mean of visible landmarks."""
    lh, rh = idx.get("left_hip"), idx.get("right_hip")
    if lh is not None and np.isfinite(xy[[lh, rh]]).all():
        return xy[[lh, rh]].mean(axis=0)
    if np.isfinite(xy).any():
        return np.nanmean(xy, axis=0)
    return np.full(2, np.nan)


def _extent(xy: np.ndarray) -> float:
    v = xy[np.isfinite(xy).all(axis=1)]
    if len(v) < 2:
        return np.nan
    return float(np.linalg.norm(v.max(axis=0) - v.min(axis=0)))


def _shape(xy: np.ndarray, c: np.ndarray, scale: float) -> np.ndarray:
    return (xy - c) / max(scale, 1e-6)


def _shape_dist(a: np.ndarray, b: np.ndarray) -> float:
    m = np.isfinite(a).all(axis=1) & np.isfinite(b).all(axis=1)
    if m.sum() < 4:
        return 1.0
    return float(np.mean(np.linalg.norm(a[m] - b[m], axis=1)))


def _assign(cost: np.ndarray) -> list[tuple[int, int]]:
    """Minimum-cost assignment of tracks (rows) to detections (cols); inf = forbidden."""
    nT, nD = cost.shape
    best, best_pairs = np.inf, []
    if nT == 0 or nD == 0:
        return []
    if max(nT, nD) <= 6:
        n = min(nT, nD)
        rows = range(nT)
        for r_sel in itertools.combinations(rows, n):
            for perm in itertools.permutations(range(nD), n):
                pairs = [(r, c) for r, c in zip(r_sel, perm) if np.isfinite(cost[r, c])]
                # prefer more assignments, then lower cost
                total = sum(cost[r, c] for r, c in pairs) - 1000.0 * len(pairs)
                if total < best:
                    best, best_pairs = total, pairs
        return best_pairs
    # greedy fallback for crowds
    pairs, used_r, used_c = [], set(), set()
    for flat in np.argsort(cost, axis=None):
        r, c = np.unravel_index(flat, cost.shape)
        if r in used_r or c in used_c or not np.isfinite(cost[r, c]):
            continue
        pairs.append((int(r), int(c)))
        used_r.add(r)
        used_c.add(c)
    return pairs


def retrack(seq: PoseSequence, max_missing_sec: float = 1.0, gate_bu: float = 1.6,
            shape_weight: float = 0.5) -> tuple[PoseSequence, dict]:
    """Re-link identities. Returns (new sequence, report)."""
    from core.movement.schema import layout_index
    idx = layout_index(seq.layout)
    T, P = seq.n_frames, seq.n_persons
    out = seq.copy()
    out.xy[:] = np.nan
    out.conf[:] = 0.0
    if P == 0 or T == 0:
        return out, {"reassignments": 0}

    # Track state per slot
    last_c = [None] * P
    vel = [np.zeros(2) for _ in range(P)]
    last_t = [None] * P
    last_shape = [None] * P
    scale = [np.nan] * P
    started = [False] * P
    reassigned = 0

    for t in range(T):
        dets = [j for j in range(P) if np.isfinite(seq.xy[t, j]).any()]
        info = []
        for j in dets:
            c = _centre(seq.xy[t, j], idx)
            ext = _extent(seq.xy[t, j])
            info.append((j, c, ext))

        cost = np.full((P, len(info)), np.inf)
        for s in range(P):
            for d, (j, c, ext) in enumerate(info):
                if not np.isfinite(c).all():
                    continue
                if not started[s]:
                    # an unstarted slot may only take its own original column
                    cost[s, d] = 0.0 if j == s else np.inf
                    continue
                dt = min(seq.timestamps[t] - last_t[s], 0.5)
                pred = last_c[s] + vel[s] * dt
                sc = scale[s] if np.isfinite(scale[s]) else (ext if np.isfinite(ext) else 0.3)
                missing_for = seq.timestamps[t] - last_t[s]
                gate = gate_bu * (1.0 + 2.0 * min(missing_for / max(max_missing_sec, 1e-6), 1.5))
                dpos = np.linalg.norm(c - pred) / max(sc, 1e-6)
                if dpos > gate:
                    continue
                sh = _shape(seq.xy[t, j], c, sc)
                cost[s, d] = dpos + shape_weight * (_shape_dist(sh, last_shape[s]) if last_shape[s] is not None else 0.5)
        for s, d in _assign(cost):
            j, c, ext = info[d]
            if started[s] and j != s:
                reassigned += 1
            out.xy[t, s] = seq.xy[t, j]
            out.conf[t, s] = seq.conf[t, j]
            if started[s]:
                dt = max(seq.timestamps[t] - last_t[s], 1e-6)
                v_new = (c - last_c[s]) / dt
                vel[s] = 0.5 * vel[s] + 0.5 * v_new if dt < 0.5 else np.zeros(2)
            sc_now = ext if np.isfinite(ext) else scale[s]
            scale[s] = sc_now if not np.isfinite(scale[s]) else 0.9 * scale[s] + 0.1 * sc_now
            last_c[s], last_t[s] = c, seq.timestamps[t]
            last_shape[s] = _shape(seq.xy[t, j], c, scale[s])
            started[s] = True
    return out, {"reassignments": int(reassigned)}


def suspected_swaps(seq: PoseSequence, ratio: float = 0.5, min_jump_bu: float = 0.3) -> list[dict]:
    """Frames where exchanging two dancers' identities explains the motion much better.

    Returns [{"t": time, "persons": [a, b]}]. Used as a tracking-quality metric.
    """
    from core.movement.normalise import body_scale, body_centre
    P = seq.n_persons
    centres = [body_centre(seq, j) for j in range(P)]
    scales = [body_scale(seq, j) for j in range(P)]
    events = []
    for a, b in itertools.combinations(range(P), 2):
        ca, cb = centres[a], centres[b]
        sc = np.nanmean([scales[a], scales[b]])
        if not np.isfinite(sc):
            continue
        keep = np.linalg.norm(ca[1:] - ca[:-1], axis=1) + np.linalg.norm(cb[1:] - cb[:-1], axis=1)
        swap = np.linalg.norm(cb[1:] - ca[:-1], axis=1) + np.linalg.norm(ca[1:] - cb[:-1], axis=1)
        hit = np.isfinite(keep) & np.isfinite(swap) & (keep > min_jump_bu * sc) & (swap < ratio * keep)
        for t in np.where(hit)[0] + 1:
            events.append({"t": round(float(seq.timestamps[t]), 3), "persons": [a, b]})
    return events


def continuity(seq: PoseSequence) -> list[dict]:
    """Per-dancer presence: coverage ratio, number of gaps, longest gap (s)."""
    out = []
    for j in range(seq.n_persons):
        present = np.isfinite(seq.xy[:, j]).any(axis=(1, 2))
        gaps, longest = 0, 0.0
        if present.any():
            first, last = np.argmax(present), len(present) - 1 - np.argmax(present[::-1])
            inner = ~present[first:last + 1]
            d = np.diff(np.concatenate([[0], inner.astype(np.int8), [0]]))
            for s, e in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
                gaps += 1
                t0 = seq.timestamps[first + s - 1]
                t1 = seq.timestamps[first + e] if first + e < seq.n_frames else seq.timestamps[-1]
                longest = max(longest, float(t1 - t0))
        out.append({"track_id": seq.track_ids[j], "coverage": round(float(present.mean()) if len(present) else 0.0, 3),
                    "gaps": gaps, "longest_gap_sec": round(longest, 3)})
    return out
