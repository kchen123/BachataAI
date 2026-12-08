"""Testing page API: movement-intelligence demo and real-clip validation tools (admin only).

GET  /api/testing/movement/scenarios          synthetic scenario list
POST /api/testing/movement/demo               {scenario, params} → synthetic pose + analysis + ground truth
POST /api/testing/movement/analyse            {pose, aspect?, annotations?} → analysis (+ accuracy vs annotations)
POST /api/testing/movement/benchmark-clip     {name, pose, meta} → save into benchmarks/clips (local dev only)

Nothing here reads or writes production storage or the database. Imported pose files are
analysed in memory; only the explicit benchmark-clip call writes, and only to the local
git-ignored benchmarks/clips folder, never on Cloud Run.
"""

import json
import os
import re
from pathlib import Path

from flask import Blueprint, jsonify, request

from core.api._helpers import require_admin
from core.movement import demo
from core.movement.benchmark import _annotations_to_truth, accuracy_vs_truth
from core.movement.integration import llm_context
from core.movement.pipeline import analyse

testing_bp = Blueprint("testing_lab", __name__)

MAX_POSE_BYTES = 80 * 1024 * 1024
CLIPS_DIR = Path(__file__).resolve().parents[2] / "benchmarks" / "clips"


def _forbidden():
    return jsonify({"error": "forbidden"}), 403


def _aspect(v):
    try:
        a = float(v)
    except (TypeError, ValueError):
        return None
    return a if 0.2 < a < 5 else None


@testing_bp.route("/api/testing/movement/scenarios")
def scenarios():
    if require_admin() is not None:
        return _forbidden()
    return jsonify({"scenarios": demo.scenario_list(), "defaults": demo.DEFAULTS, "limits": demo.LIMITS})


@testing_bp.route("/api/testing/movement/demo", methods=["POST"])
def run_demo():
    if require_admin() is not None:
        return _forbidden()
    body = request.get_json(silent=True) or {}
    scenario = body.get("scenario", "basic")
    if scenario not in demo.SCENARIOS:
        return jsonify({"error": "unknown scenario"}), 400
    out = demo.build(scenario, body.get("params") or {})
    out["llm"] = llm_context(out["analysis"])
    return jsonify(out)


@testing_bp.route("/api/testing/movement/analyse", methods=["POST"])
def analyse_import():
    if require_admin() is not None:
        return _forbidden()
    if (request.content_length or 0) > MAX_POSE_BYTES:
        return jsonify({"error": "pose file too large"}), 413
    body = request.get_json(silent=True) or {}
    pose = body.get("pose")
    if not isinstance(pose, dict) or not isinstance(pose.get("frames"), list) or not pose["frames"]:
        return jsonify({"error": "expected pose JSON with a non-empty 'frames' list"}), 400
    try:
        result = analyse(pose, aspect=_aspect(body.get("aspect")), roles=body.get("roles") or None)
    except Exception as e:  # malformed input: report the type only
        return jsonify({"error": f"could not analyse pose file ({type(e).__name__})"}), 400
    out = {"synthetic": False, "analysis": result, "llm": llm_context(result)}
    truth = _annotations_to_truth(body.get("annotations"), len(result["dancers"]))
    if truth:
        end = result["input"]["timestamps"].get("duration_sec") or 0
        t0 = pose["frames"][0].get("timestamp_sec", 0) or 0
        out["accuracy_vs_annotations"] = accuracy_vs_truth(result, truth, t0 + end + 1.0)
        out["accuracy_note"] = ("Compared with your annotations (tolerance ±120 ms). This is real-world "
                                "validation for this clip only.")
    return jsonify(out)


@testing_bp.route("/api/testing/movement/benchmark-clip", methods=["POST"])
def save_benchmark_clip():
    if require_admin() is not None:
        return _forbidden()
    if os.environ.get("K_SERVICE"):
        return jsonify({"error": "saving benchmark clips is only available when running locally"}), 403
    if (request.content_length or 0) > MAX_POSE_BYTES:
        return jsonify({"error": "pose file too large"}), 413
    body = request.get_json(silent=True) or {}
    name = str(body.get("name") or "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name):
        return jsonify({"error": "name must be 1-64 letters, digits, - or _"}), 400
    meta = body.get("meta") or {}
    if meta.get("authorised") is not True:
        return jsonify({"error": "confirm you are authorised to use this footage"}), 400
    pose = body.get("pose")
    if not isinstance(pose, dict) or not isinstance(pose.get("frames"), list):
        return jsonify({"error": "invalid pose JSON"}), 400
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    pose_path, meta_path = CLIPS_DIR / f"{name}.pose.json", CLIPS_DIR / f"{name}.meta.json"
    if (pose_path.exists() or meta_path.exists()) and not body.get("overwrite"):
        return jsonify({"error": "a clip with this name already exists"}), 409
    keep = {k: meta[k] for k in ("authorised", "aspect", "description", "gpu_seconds", "annotations", "source") if k in meta}
    pose_path.write_text(json.dumps(pose), encoding="utf-8")
    meta_path.write_text(json.dumps(keep, indent=1), encoding="utf-8")
    return jsonify({"saved": [str(pose_path.relative_to(CLIPS_DIR.parents[1])), str(meta_path.relative_to(CLIPS_DIR.parents[1]))]})
