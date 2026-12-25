"""Movement intelligence API (M1).

GET /api/videos/<id>/movement            → versioned movement analysis (JSON)
    ?aspect=<w/h>   video aspect ratio (the player knows it; pose JSON doesn't store it)
    ?series=0       summaries/events only (smaller)
    ?format=llm     compact caveated context for the LLM / coaching modules
    ?download=1     as a file attachment (export for development and evaluation)

Owner or admin only (404 otherwise). Computed from the stored pose JSON — never re-runs
GPU inference — and cached in the existing bucket keyed by pose content + config + versions.
"""

import json
import time

from flask import Blueprint, Response, jsonify, request

from core.adapters.analyses import AnalysesAdapter
from core.adapters.repository import get_repo
from core.adapters.storage import BUCKET_NAME, _get_client as _gcs
from core.api.media import _owned_video_or_404
from core.movement.integration import llm_context
from core.movement.pipeline import analyse
from core.movement.schema import merged_config
from core.movement.storage import GCSCache, cached_analysis

movement_bp = Blueprint("movement", __name__)


def _pose_bytes(video_id: int) -> bytes | None:
    analysis = AnalysesAdapter(get_repo()).get_by_video(video_id)
    if not analysis or analysis.get("status") != "done":
        return None
    summary = analysis.get("summary")
    if isinstance(summary, str):
        summary = json.loads(summary)
    path = (summary or {}).get("pose_gcs_path")
    if not path:
        return None
    try:
        return _gcs().bucket(BUCKET_NAME).blob(path).download_as_bytes()
    except Exception:
        return None


def _roles(video: dict) -> dict | None:
    rl = video.get("role_labels")
    if isinstance(rl, str):
        try:
            rl = json.loads(rl)
        except ValueError:
            rl = None
    return rl or None


def _parse_aspect(raw: str | None) -> float | None:
    try:
        a = float(raw) if raw else None
    except ValueError:
        return None
    return round(a, 3) if a and 0.2 < a < 5 else None


def movement_for_video(video: dict, aspect: float | None = None) -> tuple[dict | None, bool]:
    """Movement analysis for an (already authorised) video: (result, served_from_cache).

    Shared by the movement API and the feature modules (Coach, Progress, Arena, Academy,
    Compare). Computed from stored pose JSON only; never calls the GPU service.
    Returns (None, False) when the video has no finished pose analysis.
    """
    pose = _pose_bytes(video["id"])
    if pose is None:
        return None, False
    roles = _roles(video)
    cfg = merged_config(None)
    t0 = time.perf_counter()

    def compute():
        return analyse(json.loads(pose), aspect=aspect, config=cfg, roles=roles, include_series=True)

    try:
        cache = GCSCache(_gcs().bucket(BUCKET_NAME))
    except Exception:
        cache = None
    result, hit = cached_analysis(cache, pose, compute, cfg, extra={"aspect": aspect, "roles": roles})
    result.setdefault("processing", {})["served_from_cache"] = hit
    result["processing"]["request_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    result["video_id"] = video["id"]
    return result, hit


@movement_bp.route("/api/videos/<int:video_id>/movement", methods=["GET"])
def api_movement(video_id):
    video = _owned_video_or_404(video_id)
    result, _ = movement_for_video(video, _parse_aspect(request.args.get("aspect")))
    if result is None:
        return jsonify({"error": "no pose data"}), 404

    fmt = request.args.get("format")
    if fmt == "llm":
        body = llm_context(result)
    else:
        body = result
        if request.args.get("series") == "0":
            body = {k: v for k, v in result.items()}
            body["dancers"] = [{k: v for k, v in d.items() if k != "series"} for d in result["dancers"]]
            body["pairs"] = [{k: v for k, v in p.items() if k != "series"} for p in result["pairs"]]
    resp = Response(json.dumps(body, separators=(",", ":"), allow_nan=False), mimetype="application/json")
    resp.headers["Cache-Control"] = "private, no-store"
    if request.args.get("download") == "1":
        name = f"paso_movement_video{video_id}{'_llm' if fmt == 'llm' else ''}.json"
        resp.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return resp
