"""Movement intelligence API (M1).

GET /api/videos/<id>/movement            → versioned movement analysis (JSON)
    ?aspect=<w/h>   video aspect ratio (the player knows it; pose JSON doesn't store it)
    ?series=0       summaries/events only (smaller)
    ?format=llm     compact caveated context for the LLM / coaching modules
    ?download=1     as a file attachment (export for development and evaluation)

Owner or admin only (404 otherwise). Computed from the stored pose JSON — never re-runs
GPU inference — and cached in the existing bucket keyed by pose content + config + versions.

`movement_for_video(video, aspect=None)` is shared with the other feature routers (Coach,
Progress, Arena, Academy, Repertoire, Studio compare, Musicality timing). Callers should look it
up on this module at call time (`import backend.routers.movement as mv; mv.movement_for_video(...)`
or a function-local `from backend.routers.movement import movement_for_video`) so tests can patch it.
"""

import json
import time

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response

from backend.ownership import current_user, owned_video_or_404
from core.adapters.analyses import AnalysesAdapter
from core.adapters.repository import get_repo
from core.adapters.storage import BUCKET_NAME, _get_client as _gcs
from core.movement.integration import llm_context
from core.movement.pipeline import analyse
from core.movement.schema import merged_config
from core.movement.storage import GCSCache, cached_analysis

router = APIRouter(tags=["movement"])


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


@router.get("/api/videos/{video_id}/movement")
def api_movement(video_id: int, aspect: str | None = None, series: str | None = None,
                 format: str | None = None, download: str | None = None,
                 user: dict = Depends(current_user)):
    video = owned_video_or_404(video_id, user)
    result, _ = movement_for_video(video, _parse_aspect(aspect))
    if result is None:
        return JSONResponse({"error": "no pose data"}, status_code=404)

    if format == "llm":
        body = llm_context(result)
    else:
        body = result
        if series == "0":
            body = {k: v for k, v in result.items()}
            body["dancers"] = [{k: v for k, v in d.items() if k != "series"} for d in result["dancers"]]
            body["pairs"] = [{k: v for k, v in p.items() if k != "series"} for p in result["pairs"]]
    headers = {"Cache-Control": "private, no-store"}
    if download == "1":
        name = f"paso_movement_video{video_id}{'_llm' if format == 'llm' else ''}.json"
        headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return Response(json.dumps(body, separators=(",", ":"), allow_nan=False),
                    media_type="application/json", headers=headers)
