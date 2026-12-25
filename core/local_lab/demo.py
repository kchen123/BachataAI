"""Synthetic demo assets: rendered stick-figure couple (clearly captioned SYNTHETIC) and its pose."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

W, H, FPS, DUR, BPM = 960, 540, 30, 16.0, 130.0


def build_demo_files(work: Path) -> tuple[Path, Path, float, float]:
    import cv2

    from core.movement.schema import LAYOUTS, to_pose_json
    from core.movement.synthetic import Dancer, generate

    out = Path(work) / "demo_assets"
    out.mkdir(parents=True, exist_ok=True)
    pose_path, video_path = out / "synthetic_demo.pose.json", out / "synthetic_demo.webm"
    lead = Dancer(x0=-0.5, yaw0=np.radians(40), segments=[("basic", 2), ("pause", 1.0), ("basic", 1)])
    follow = Dancer(x0=0.5, yaw0=np.radians(-40), height_scale=0.93, start=0.6,
                    segments=[("basic", 1), ("turn", 1.1, "right"), ("basic", 1), ("pause", 0.6), ("basic", 1)])
    seq, _ = generate([lead, follow], duration=DUR, fps=FPS, bpm=BPM, aspect=W / H, noise=0.0015, seed=7)
    pj = to_pose_json(seq)
    for f in pj["frames"]:
        for p in f["persons"]:
            p["label"] = "lead" if p["person_id"] == 0 else "follow"
    pj["frame_count"] = len(pj["frames"])
    pj["synthetic"] = True
    pose_path.write_text(json.dumps(pj))
    if not video_path.exists():
        ix = {n: i for i, n in enumerate(LAYOUTS["coco17"])}
        bones = [("left_shoulder", "right_shoulder"), ("left_hip", "right_hip"), ("left_shoulder", "left_hip"),
                 ("right_shoulder", "right_hip"), ("left_shoulder", "left_elbow"), ("left_elbow", "left_wrist"),
                 ("right_shoulder", "right_elbow"), ("right_elbow", "right_wrist"), ("left_hip", "left_knee"),
                 ("left_knee", "left_ankle"), ("right_hip", "right_knee"), ("right_knee", "right_ankle")]
        vw = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"VP80"), FPS, (W, H))
        for t in range(seq.n_frames):
            img = np.full((H, W, 3), (58, 52, 48), np.uint8)
            cv2.rectangle(img, (0, int(0.93 * H)), (W, H), (40, 60, 80), -1)
            for j, col in ((0, (120, 200, 230)), (1, (200, 150, 230))):
                def P(n):
                    return int(seq.xy[t, j, ix[n], 0] / seq.aspect * W), int(seq.xy[t, j, ix[n], 1] * H)
                for a, b in bones:
                    cv2.line(img, P(a), P(b), col, 9, cv2.LINE_AA)
                cv2.circle(img, P("nose"), 16, col, -1, cv2.LINE_AA)
            cv2.putText(img, f"SYNTHETIC DEMO - not real dancing  t={t / FPS:5.2f}s", (12, 28),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 200, 255), 2)
            vw.write(img)
        vw.release()
    return video_path, pose_path, DUR, BPM
