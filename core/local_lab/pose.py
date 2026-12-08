"""CPU pose estimation for local founder testing (MediaPipe Pose Landmarker, Apache-2.0).

Produces the same pose JSON the GPU pose service stores (frames → persons → keypoints keyed
by index, x/y normalised to the frame, visibility), in the Halpe-26 layout so heels and toes
are kept. Multi-person via MediaPipe's `num_poses`, with a simple nearest-centre tracker for
stable person ids.

Limits (stated in the demo guide): MediaPipe is designed for single people; with two dancers
in close hold it can swap or merge people. Production uses the GPU service (YOLO) instead.
This module is used only by the offline lab and is never deployed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from core.movement.models import BLAZEPOSE33
from core.movement.schema import LAYOUTS

MODEL_ID = "mediapipe-pose-landmarker-full"
HALPE = LAYOUTS["halpe26"]
BLAZE_FOR_HALPE = {HALPE.index(n): BLAZEPOSE33.index(n) for n in HALPE if n in BLAZEPOSE33}
# Blaze "foot_index" ≈ big toe (already named left/right_big_toe in BLAZEPOSE33)


class Cancelled(Exception):
    pass


@dataclass
class Track:
    pid: int
    centre: np.ndarray
    last_t: float


def person_keypoints(landmarks) -> dict:
    """MediaPipe landmark list (33, normalised) → {halpe_index: {x, y, visibility}}."""
    kp = {}
    for hi, bi in BLAZE_FOR_HALPE.items():
        lm = landmarks[bi]
        vis = float(getattr(lm, "visibility", None) or 0.0)
        pres = getattr(lm, "presence", None)
        if pres is not None:
            vis = min(vis, float(pres)) if vis else float(pres)
        if not (-0.2 <= lm.x <= 1.2 and -0.2 <= lm.y <= 1.2):
            continue
        kp[str(hi)] = {"x": round(float(lm.x), 5), "y": round(float(lm.y), 5), "visibility": round(vis, 3)}
    # Derived points the Halpe layout has and the movement code can use
    def mid(a, b):
        if a in kp and b in kp:
            return {"x": round((kp[a]["x"] + kp[b]["x"]) / 2, 5), "y": round((kp[a]["y"] + kp[b]["y"]) / 2, 5),
                    "visibility": round(min(kp[a]["visibility"], kp[b]["visibility"]), 3)}
        return None
    for name, (a, b) in (("hip_center", ("left_hip", "right_hip")), ("neck", ("left_shoulder", "right_shoulder"))):
        m = mid(str(HALPE.index(a)), str(HALPE.index(b)))
        if m:
            kp[str(HALPE.index(name))] = m
    return kp


def _centre(kp: dict) -> np.ndarray | None:
    pts = [kp[str(HALPE.index(n))] for n in ("left_hip", "right_hip", "left_shoulder", "right_shoulder")
           if str(HALPE.index(n)) in kp]
    if not pts:
        return None
    return np.array([np.mean([p["x"] for p in pts]), np.mean([p["y"] for p in pts])])


class Tracker:
    """Greedy nearest-centre assignment with a gap tolerance. Ids are assigned left-to-right
    on first sight so person 0 is the left-most dancer at the start (like the GPU service's
    deterministic ordering)."""

    def __init__(self, max_persons: int, max_jump: float = 0.25, max_gap_sec: float = 1.5):
        self.max_persons, self.max_jump, self.max_gap = max_persons, max_jump, max_gap_sec
        self.tracks: list[Track] = []
        self.next_id = 0

    def assign(self, t: float, people: list[dict]) -> list[tuple[int, dict]]:
        cands = [(c, kp) for kp in people if (c := _centre(kp)) is not None]
        self.tracks = [tr for tr in self.tracks if t - tr.last_t <= self.max_gap] or self.tracks
        pairs = sorted(((float(np.linalg.norm(tr.centre - c)), ti, ci)
                        for ti, tr in enumerate(self.tracks) for ci, (c, _) in enumerate(cands)))
        used_t, used_c, out = set(), set(), []
        for d, ti, ci in pairs:
            if ti in used_t or ci in used_c or d > self.max_jump:
                continue
            used_t.add(ti); used_c.add(ci)
            tr = self.tracks[ti]
            tr.centre, tr.last_t = cands[ci][0], t
            out.append((tr.pid, cands[ci][1]))
        new = sorted((ci for ci in range(len(cands)) if ci not in used_c), key=lambda ci: cands[ci][0][0])
        for ci in new:
            if self.next_id >= self.max_persons:
                # all ids used: give the slot of the longest-unseen track to this person
                stale = [tr for i, tr in enumerate(self.tracks) if i not in used_t]
                if not stale:
                    break
                tr = min(stale, key=lambda tr: tr.last_t)
                used_t.add(self.tracks.index(tr))
                tr.centre, tr.last_t = cands[ci][0], t
                out.append((tr.pid, cands[ci][1]))
                continue
            tr = Track(self.next_id, cands[ci][0], t)
            self.next_id += 1
            self.tracks.append(tr)
            used_t.add(len(self.tracks) - 1)
            out.append((tr.pid, cands[ci][1]))
        return sorted(out)


def analyse_video(video_path: Path, model_path: Path, max_persons: int = 2, sample_every_n: int = 2,
                  max_width: int = 640, role_labels: dict | None = None,
                  on_progress: Callable[[float, str], None] | None = None,
                  should_cancel: Callable[[], bool] | None = None) -> dict:
    """Run pose estimation over a local video file. Returns pose JSON."""
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError("could not open the video file")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    opts = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.VIDEO, num_poses=max(1, min(int(max_persons), 4)),
        min_pose_detection_confidence=0.5, min_pose_presence_confidence=0.5, min_tracking_confidence=0.5)
    tracker = Tracker(max(1, min(int(max_persons), 4)))
    frames, i, t0, last_report = [], 0, time.time(), 0.0
    labels = {int(k): v for k, v in (role_labels or {}).items()}
    with vision.PoseLandmarker.create_from_options(opts) as lm:
        while True:
            ok, img = cap.read()
            if not ok:
                break
            if i % max(1, sample_every_n):
                i += 1
                continue
            if should_cancel and should_cancel():
                raise Cancelled()
            h, w = img.shape[:2]
            if w > max_width:
                img = cv2.resize(img, (max_width, int(h * max_width / w)))
            ts = i / fps
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int(ts * 1000))
            people = [person_keypoints(p) for p in (res.pose_landmarks or [])]
            persons = []
            for pid, kp in tracker.assign(ts, people):
                p = {"person_id": pid, "keypoints": kp}
                if labels.get(pid):
                    p["label"] = labels[pid]
                persons.append(p)
            frames.append({"frame_num": i, "timestamp_sec": round(ts, 4), "persons": persons,
                           "keypoints": persons[0]["keypoints"] if persons else {}})
            i += 1
            if on_progress and time.time() - last_report > 1.0:
                last_report = time.time()
                pct = 100.0 * i / total if total else 0.0
                done = max(1e-6, pct / 100)
                eta = (time.time() - t0) * (1 - done) / done if pct > 1 else None
                on_progress(min(99.0, pct), f"Pose estimation on this computer: frame {i}/{total or '?'}", eta)
    cap.release()
    if not frames:
        raise ValueError("no frames could be read from the video")
    return {"fps": fps / max(1, sample_every_n), "source_fps": fps, "frame_count": len(frames),
            "model": MODEL_ID, "sample_every_n": sample_every_n, "frames": frames,
            "local_cpu_estimate": True}
