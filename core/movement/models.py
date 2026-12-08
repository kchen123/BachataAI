"""Pose model adapter interface and candidate-model registry.

PASO must not depend on one pose model. Every model is wrapped by an adapter that
emits the same `PoseSequence` (named keypoint layout, isotropic coordinates,
confidence in [0,1]), so tracking, metrics and every downstream module are
model-agnostic. The production model is unchanged (YOLO26x-Pose in pose-service);
switching requires approval and a licence check (see docs/M1_MOVEMENT_INTELLIGENCE.md).

Licence notes are summaries for triage, NOT legal advice; code and weights are
licensed separately, and weights inherit terms from their training datasets.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Protocol

import numpy as np

from core.movement.schema import COCO17, LAYOUTS, PoseSequence, from_pose_json

# MediaPipe BlazePose 33 → our names (foot_index ≈ big toe region)
BLAZEPOSE33 = [
    "nose", "left_eye_inner", "left_eye", "left_eye_outer", "right_eye_inner", "right_eye", "right_eye_outer",
    "left_ear", "right_ear", "mouth_left", "mouth_right", "left_shoulder", "right_shoulder", "left_elbow",
    "right_elbow", "left_wrist", "right_wrist", "left_pinky", "right_pinky", "left_index", "right_index",
    "left_thumb", "right_thumb", "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
    "left_heel", "right_heel", "left_big_toe", "right_big_toe",
]


@dataclass(frozen=True)
class ModelInfo:
    id: str
    family: str
    layout: str                 # native keypoint layout
    keypoints: int
    feet: bool                  # heel/toe landmarks
    hands: bool                 # finger landmarks
    multi_person: bool
    approach: str               # "top-down" | "bottom-up/one-stage" | "single-person"
    code_licence: str
    weights_licence: str
    commercial_status: str      # "ok" | "review" | "blocked" | "paid"
    gpu: str
    notes: str = ""
    status: str = "candidate"   # "production" | "candidate" | "rejected"


REGISTRY: dict[str, ModelInfo] = {m.id: m for m in [
    ModelInfo("yolo26x-pose", "Ultralytics YOLO", "coco17", 17, False, False, True, "bottom-up/one-stage",
              "AGPL-3.0 (or Ultralytics Enterprise licence)", "AGPL-3.0 (or Enterprise)", "paid",
              "L4 GPU (current Cloud Run service)",
              "Current production model. AGPL network-use obligations apply to a hosted service unless an "
              "Enterprise licence is bought. No heel/toe landmarks.", status="production"),
    ModelInfo("rtmpose-halpe26", "MMPose RTMPose", "halpe26", 26, True, False, True, "top-down (needs detector)",
              "Apache-2.0", "Apache-2.0 release; training data (Halpe/COCO/AIC etc.) has mixed terms",
              "review", "Light; real-time on L4, runs on CPU for small models",
              "Adds heels and toes: unlocks foot orientation and better step detection."),
    ModelInfo("rtmw-wholebody", "MMPose RTMW", "coco_wholebody", 133, True, True, True, "top-down (needs detector)",
              "Apache-2.0", "Apache-2.0 release; COCO-WholeBody/UBody etc. training data terms to check",
              "review", "Medium (x-l variants need GPU)",
              "Body + feet + hands + face. Hands help leads' hand signals/connection framing (visual only)."),
    ModelInfo("rtmo", "MMPose RTMO", "coco17", 17, False, False, True, "bottom-up/one-stage",
              "Apache-2.0", "Apache-2.0 release; training data terms to check", "review", "Medium",
              "One-stage: cost doesn't grow with people count; reported better in crowded/overlapping scenes."),
    ModelInfo("mediapipe-pose", "Google MediaPipe BlazePose", "blazepose33", 33, True, False, False, "single-person",
              "Apache-2.0", "Apache-2.0 (model card)", "ok", "CPU-capable",
              "Heels and foot index, 3D world landmarks. Designed for one person: weak for close partner work."),
    ModelInfo("dwpose", "DWPose", "coco_wholebody", 133, True, True, True, "top-down (needs detector)",
              "Apache-2.0", "Distilled from RTMW-style teachers; dataset terms to check", "review", "Medium", ""),
    ModelInfo("vitpose", "ViTPose", "coco17", 17, False, False, True, "top-down (needs detector)",
              "Apache-2.0", "Dataset terms to check", "review", "Heavy for large variants", ""),
    ModelInfo("sapiens", "Meta Sapiens", "sapiens308", 308, True, True, True, "top-down",
              "CC BY-NC 4.0", "CC BY-NC 4.0", "blocked", "Heavy", "Non-commercial only.", status="rejected"),
    ModelInfo("openpose", "CMU OpenPose", "body25", 25, True, True, True, "bottom-up",
              "Academic non-commercial (commercial licence is paid)", "same", "paid", "Heavy", "", status="rejected"),
]}


def model_info(model_id: str) -> ModelInfo:
    return REGISTRY[model_id]


class PoseModelAdapter(Protocol):
    """Interface every pose backend implements (in the GPU service or locally)."""

    info: ModelInfo

    def infer(self, frames: Iterable[np.ndarray], timestamps: Iterable[float], aspect: float) -> PoseSequence:
        """Run the model on decoded frames and return a PoseSequence in the model's layout."""
        ...


class StoredPoseJsonAdapter:
    """Adapter for pose JSON already produced by the pose service (no inference)."""

    def __init__(self, model_id: str = "yolo26x-pose"):
        self.info = REGISTRY[model_id]

    def load(self, pose_json: dict, aspect: float | None = None) -> PoseSequence:
        seq = from_pose_json(pose_json, aspect=aspect)
        seq.source = {**seq.source, "model": self.info.id}
        return seq


def remap(seq: PoseSequence, src_names: list[str], dst_layout: str) -> PoseSequence:
    """Re-express a sequence from a model-specific layout in one of PASO's layouts.

    Keypoints the source doesn't have stay missing; extras are dropped.
    """
    dst = LAYOUTS[dst_layout]
    T, P = seq.n_frames, seq.n_persons
    xy = np.full((T, P, len(dst), 2), np.nan)
    conf = np.zeros((T, P, len(dst)))
    src_idx = {n: i for i, n in enumerate(src_names)}
    for k, name in enumerate(dst):
        i = src_idx.get(name)
        if i is not None and i < seq.xy.shape[2]:
            xy[:, :, k] = seq.xy[:, :, i]
            conf[:, :, k] = seq.conf[:, :, i]
    out = seq.copy()
    out.layout, out.xy, out.conf = dst_layout, xy, conf
    return out


def blazepose_to_paso(seq_blaze: PoseSequence) -> PoseSequence:
    """MediaPipe 33 → Halpe-26 names (heels and toes kept; hand points dropped)."""
    return remap(seq_blaze, BLAZEPOSE33, "halpe26")


def coverage_table() -> list[dict]:
    """Landmark coverage of each model against what PASO's metrics need."""
    rows = []
    for m in REGISTRY.values():
        rows.append({
            "model": m.id, "keypoints": m.keypoints, "feet": m.feet, "hands": m.hands,
            "multi_person": m.multi_person, "commercial": m.commercial_status, "status": m.status,
            "unlocks": [x for x, ok in (("foot_orientation", m.feet), ("hand_detail", m.hands)) if ok],
        })
    return rows


assert len(COCO17) == 17  # layout sanity
