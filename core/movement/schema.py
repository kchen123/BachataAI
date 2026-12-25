"""Versioned data schemas for PASO movement intelligence.

One canonical in-memory container (`PoseSequence`) plus JSON-serialisable outputs.
Every downstream module (musicality, move recognition, comparison, coaching, LLM)
consumes these structures, so expensive pose inference is never repeated.

Coordinates: stored pose JSON uses x, y normalised to [0, 1] per image axis.
Internally we convert to *isotropic* units (x scaled by aspect = width/height),
so angles and distances are not distorted by non-square frames. When the aspect
ratio is unknown, 1.0 is assumed and the `aspect_unknown` quality flag is raised.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import numpy as np

# ── Versions (bump when outputs change meaning) ───────────────────────────────
SCHEMA_VERSION = "paso.movement.v1"
ANALYSIS_VERSION = "1.0.0"
TRACKER_VERSION = "1.0.0"
SMOOTHING_VERSION = "1.0.0"

# Kinds distinguish what is observed from what is estimated.
MEASURED = "measured"   # directly from 2D landmarks (image-plane geometry)
DERIVED = "derived"     # deterministic computation over measured values
INFERRED = "inferred"   # a proxy/estimate of something not directly observable

# ── Keypoint layouts ─────────────────────────────────────────────────────────
COCO17 = [
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
]
# Halpe-26 (e.g. RTMPose halpe26): COCO-17 + head, neck, hip + feet.
HALPE26 = COCO17 + [
    "head", "neck", "hip_center",
    "left_big_toe", "right_big_toe", "left_small_toe", "right_small_toe",
    "left_heel", "right_heel",
]
# COCO-WholeBody (e.g. RTMW): body 17, feet 6, then face 68 and hands 42 (not named here).
COCO_WHOLEBODY_FEET = COCO17 + [
    "left_big_toe", "left_small_toe", "left_heel",
    "right_big_toe", "right_small_toe", "right_heel",
]

LAYOUTS: dict[str, list[str]] = {
    "coco17": COCO17,
    "halpe26": HALPE26,
    "coco_wholebody": COCO_WHOLEBODY_FEET,  # first 23 points; remaining indices ignored
}

FOOT_POINTS = ("left_heel", "right_heel", "left_big_toe", "right_big_toe")


def layout_index(layout: str) -> dict[str, int]:
    return {name: i for i, name in enumerate(LAYOUTS[layout])}


def detect_layout(n_keypoints: int) -> str:
    if n_keypoints >= 133:
        return "coco_wholebody"
    if n_keypoints >= 26:
        return "halpe26"
    return "coco17"


# ── Canonical container ──────────────────────────────────────────────────────

@dataclass
class PoseSequence:
    """Tracked multi-person pose sequence.

    xy:   [T, P, K, 2] float64, isotropic image units (x*aspect, y); NaN where missing
    conf: [T, P, K]    float64 in [0, 1]; 0 where missing
    """
    layout: str
    timestamps: np.ndarray
    frame_nums: np.ndarray
    xy: np.ndarray
    conf: np.ndarray
    track_ids: list[int]
    roles: list[str | None]
    aspect: float = 1.0
    aspect_known: bool = False
    fps: float | None = None
    source: dict = field(default_factory=dict)

    @property
    def n_frames(self) -> int:
        return int(self.xy.shape[0])

    @property
    def n_persons(self) -> int:
        return int(self.xy.shape[1])

    def idx(self, name: str) -> int | None:
        return layout_index(self.layout).get(name)

    def has(self, name: str) -> bool:
        return self.idx(name) is not None

    def point(self, name: str, person: int) -> tuple[np.ndarray, np.ndarray]:
        """(xy [T,2], conf [T]) for a named keypoint; NaN/0 if the layout lacks it."""
        i = self.idx(name)
        if i is None or i >= self.xy.shape[2]:
            return np.full((self.n_frames, 2), np.nan), np.zeros(self.n_frames)
        return self.xy[:, person, i, :], self.conf[:, person, i]

    def copy(self) -> "PoseSequence":
        return PoseSequence(
            layout=self.layout, timestamps=self.timestamps.copy(), frame_nums=self.frame_nums.copy(),
            xy=self.xy.copy(), conf=self.conf.copy(), track_ids=list(self.track_ids),
            roles=list(self.roles), aspect=self.aspect, aspect_known=self.aspect_known,
            fps=self.fps, source=dict(self.source),
        )


def from_pose_json(pose_json: dict, aspect: float | None = None, max_persons: int = 4,
                   min_visibility: float = 0.0) -> PoseSequence:
    """Convert the stored pose JSON (pose-service output) to a PoseSequence.

    Backward compatible with frames that only have a legacy `keypoints` field.
    Persons are keyed by `person_id` (the stored track identity).
    """
    frames = pose_json.get("frames") or []
    T = len(frames)
    ids: list[int] = []
    roles: dict[int, str | None] = {}
    n_kp = 17
    for f in frames:
        persons = f.get("persons")
        if persons is None and f.get("keypoints"):
            persons = [{"person_id": 0, "keypoints": f["keypoints"]}]
        for p in persons or []:
            pid = int(p.get("person_id", len(ids)))
            if pid not in ids:
                ids.append(pid)
            if p.get("label") and not roles.get(pid):
                roles[pid] = p["label"]
            kp = p.get("keypoints") or {}
            if isinstance(kp, str):
                kp = json.loads(kp)
            if kp:
                n_kp = max(n_kp, max(int(k) for k in kp) + 1)
    ids = sorted(ids)[:max_persons]
    layout = detect_layout(n_kp)
    K = len(LAYOUTS[layout])
    P = len(ids)
    a = float(aspect) if aspect and aspect > 0 else 1.0
    xy = np.full((T, P, K, 2), np.nan)
    conf = np.zeros((T, P, K))
    ts = np.zeros(T)
    fn = np.zeros(T, dtype=np.int64)
    col = {pid: j for j, pid in enumerate(ids)}
    for t, f in enumerate(frames):
        ts[t] = float(f.get("timestamp_sec", 0.0))
        fn[t] = int(f.get("frame_num", t))
        persons = f.get("persons")
        if persons is None and f.get("keypoints"):
            persons = [{"person_id": 0, "keypoints": f["keypoints"]}]
        for p in persons or []:
            j = col.get(int(p.get("person_id", -1)))
            if j is None:
                continue
            kp = p.get("keypoints") or {}
            if isinstance(kp, str):
                kp = json.loads(kp)
            for k_str, v in kp.items():
                k = int(k_str)
                if k >= K or not isinstance(v, dict):
                    continue
                vis = float(v.get("visibility", 0.0))
                if vis <= min_visibility:
                    continue
                xy[t, j, k] = (float(v["x"]) * a, float(v["y"]))
                conf[t, j, k] = vis
    fps = pose_json.get("fps")
    return PoseSequence(
        layout=layout, timestamps=ts, frame_nums=fn, xy=xy, conf=conf,
        track_ids=ids, roles=[roles.get(i) for i in ids], aspect=a,
        aspect_known=bool(aspect and aspect > 0), fps=float(fps) if fps else None,
        source={"format": "pose_json", "frame_count": pose_json.get("frame_count")},
    )


def to_pose_json(seq: PoseSequence) -> dict:
    """Inverse of from_pose_json (for fixtures and backward-compatible export)."""
    frames = []
    for t in range(seq.n_frames):
        persons = []
        for j, pid in enumerate(seq.track_ids):
            if not np.isfinite(seq.xy[t, j]).any():
                continue
            kp = {}
            for k in range(seq.xy.shape[2]):
                if np.isfinite(seq.xy[t, j, k]).all():
                    kp[str(k)] = {"x": round(seq.xy[t, j, k, 0] / seq.aspect, 5),
                                  "y": round(seq.xy[t, j, k, 1], 5),
                                  "visibility": round(float(seq.conf[t, j, k]), 3)}
            p = {"person_id": pid, "keypoints": kp}
            if seq.roles[j]:
                p["label"] = seq.roles[j]
            persons.append(p)
        frames.append({"frame_num": int(seq.frame_nums[t]), "timestamp_sec": float(seq.timestamps[t]),
                       "persons": persons, "keypoints": persons[0]["keypoints"] if persons else {}})
    return {"fps": seq.fps, "frame_count": seq.source.get("frame_count"), "frames": frames}


# ── Analysis configuration ───────────────────────────────────────────────────

DEFAULT_CONFIG: dict = {
    "min_confidence": 0.3,          # landmarks below this are treated as missing
    "max_gap_sec": 0.25,            # interpolate gaps up to this length
    "smoothing": {"method": "zero_phase_gaussian", "sigma_sec": 0.06},
    "retrack": True,                # re-link identities offline before analysis
    "track_max_missing_sec": 1.0,   # keep a lost dancer's identity this long
    "step": {"min_stance_sec": 0.08, "speed_threshold": 0.6, "min_displacement_bu": 0.25,
             "travel_min_bu": 0.2, "pivot_max_bu": 0.5},
    "event_min_confidence": 0.5,    # events below this are marked reliable=False   # body-units/s
    "turn": {"max_turn_sec": 3.0},
    "pause": {"speed_threshold": 0.35, "min_sec": 0.4},
    "series_stride": 1,
}


def merged_config(overrides: dict | None) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    for k, v in (overrides or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def config_hash(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:16]


def versions() -> dict:
    return {"schema": SCHEMA_VERSION, "analysis": ANALYSIS_VERSION,
            "tracker": TRACKER_VERSION, "smoothing": SMOOTHING_VERSION}


# ── JSON helpers ─────────────────────────────────────────────────────────────

def series_to_list(arr: np.ndarray, ndigits: int = 4, stride: int = 1) -> list:
    """NaN-safe JSON list (NaN → None)."""
    a = np.asarray(arr, dtype=float)[::max(1, stride)]
    out = np.round(a, ndigits).tolist()
    if a.ndim == 1:
        return [None if (v is None or v != v) else v for v in out]
    return [[None if (x != x) else x for x in row] for row in out]


def metric(values, unit: str, kind: str, description: str, confidence=None, stride: int = 1) -> dict:
    d = {"unit": unit, "kind": kind, "description": description,
         "values": series_to_list(values, stride=stride)}
    if confidence is not None:
        d["confidence"] = series_to_list(confidence, 3, stride=stride)
    return d
