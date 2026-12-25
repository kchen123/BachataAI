"""Studio (professional player) API.

GET    /api/studio/library                 all of the user's videos (id, title, pose) for pickers
GET    /api/studio/videos/<id>             one owned video (authorised media URLs) for deep links
GET    /api/videos/<id>/markers            timeline markers and notes (owner/admin)
POST   /api/videos/<id>/markers            add a marker  {t_sec, t_end_sec?, kind?, label?, note?}
PATCH  /api/markers/<id>                   edit (marker owner only)
DELETE /api/markers/<id>                   delete (marker owner only)
GET    /api/studio/compare-metrics?a=&b=&dancer_a=&dancer_b=   DTW movement comparison of two videos

The /studio/compare page is now a React route (served by the SPA); it uses the APIs above.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.helpers import serialize
from backend.ownership import current_user, media_view, not_found, owned_or_404, owned_video_or_404
from core.adapters.repository import get_repo
from core.adapters.videos import VideosAdapter
from core.studio import markers as mk

router = APIRouter(tags=["studio"])
T_MARKERS = "bachata.studio_markers"


async def json_body(request: Request) -> dict:
    """Request JSON as a dict, like Flask's get_json(silent=True) or {}."""
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def _int_arg(raw: str | None, default: int | None = None) -> int | None:
    """Like Flask's request.args.get(key, type=int): invalid values fall back to the default."""
    try:
        return int(raw) if raw is not None else default
    except ValueError:
        return default


def _video_card(v: dict) -> dict:
    mv = media_view(v)
    return {"id": v["id"], "title": v.get("title"), "folder_id": v.get("folder_id"),
            "has_pose": bool(v.get("has_pose")), "duration_sec": v.get("duration_sec"),
            "url": mv.get("gcs_url"), "thumbnail_url": mv.get("thumbnail_url"),
            "created_at": serialize({"c": v.get("created_at")})["c"]}


@router.get("/api/studio/library")
def library(pose: str | None = None, user: dict = Depends(current_user)):
    rows = VideosAdapter(get_repo()).select(user_id=user["id"])
    rows.sort(key=lambda v: str(v.get("created_at") or ""), reverse=True)
    if pose == "1":
        rows = [v for v in rows if v.get("has_pose")]
    return {"videos": [_video_card(v) for v in rows]}


@router.get("/api/studio/videos/{video_id}")
def one_video(video_id: int, user: dict = Depends(current_user)):
    return _video_card(owned_video_or_404(video_id, user))


@router.get("/api/videos/{video_id}/markers")
def list_markers(video_id: int, user: dict = Depends(current_user)):
    owned_video_or_404(video_id, user)
    rows = get_repo().select(T_MARKERS, {"video_id": video_id})
    return {"markers": [mk.to_public(r) for r in mk.sort_markers(rows)]}


@router.post("/api/videos/{video_id}/markers", status_code=201)
def add_marker(video_id: int, user: dict = Depends(current_user), body: dict = Depends(json_body)):
    video = owned_video_or_404(video_id, user)
    if video["user_id"] != user["id"]:
        raise not_found()  # admins may view, but markers belong to the video's owner
    data, err = mk.validate(body)
    if err:
        return JSONResponse({"error": err}, status_code=400)
    repo = get_repo()
    if len(repo.select(T_MARKERS, {"video_id": video_id})) >= mk.MAX_PER_VIDEO:
        return JSONResponse({"error": "too many markers on this video"}, status_code=400)
    row = repo.add(T_MARKERS, {**data, "video_id": video_id, "user_id": user["id"]})
    return mk.to_public(row)


@router.patch("/api/markers/{marker_id}")
def edit_marker(marker_id: int, user: dict = Depends(current_user), body: dict = Depends(json_body)):
    owned_or_404(T_MARKERS, marker_id, user)
    data, err = mk.validate(body, partial=True)
    if err:
        return JSONResponse({"error": err}, status_code=400)
    return mk.to_public(get_repo().update(T_MARKERS, marker_id, data))


@router.delete("/api/markers/{marker_id}")
def delete_marker(marker_id: int, user: dict = Depends(current_user)):
    owned_or_404(T_MARKERS, marker_id, user)
    get_repo().delete(T_MARKERS, marker_id)
    return {"deleted": marker_id}


@router.get("/api/studio/compare-metrics")
def compare_metrics(a: str | None = None, b: str | None = None, dancer_a: str | None = None,
                    dancer_b: str | None = None, user: dict = Depends(current_user)):
    """DTW-aligned movement comparison of two of the user's analysed videos (e.g. instructor
    reference vs your attempt). Uses stored pose only; image-plane measurements."""
    import backend.routers.movement as mv
    from core.movement.integration import compare_dancers

    va = owned_video_or_404(_int_arg(a) or 0, user)
    vb = owned_video_or_404(_int_arg(b) or 0, user)
    ra, _ = mv.movement_for_video(va)
    rb, _ = mv.movement_for_video(vb)
    if ra is None or rb is None:
        return JSONResponse({"error": "both videos need a finished pose analysis (Analyze in Studio)"},
                            status_code=400)
    da = max(0, min(_int_arg(dancer_a, 0), len(ra["dancers"]) - 1))
    db_ = max(0, min(_int_arg(dancer_b, 0), len(rb["dancers"]) - 1))
    out = compare_dancers(ra, rb, da, db_)
    out.update({
        "a": {"video_id": va["id"], "dancer": da, "dancers": len(ra["dancers"]),
              "reliability": ra["dancers"][da]["quality"]["reliability"] if ra["dancers"] else None,
              "summary": ra["dancers"][da].get("summary", {}) if ra["dancers"] else {}},
        "b": {"video_id": vb["id"], "dancer": db_, "dancers": len(rb["dancers"]),
              "reliability": rb["dancers"][db_]["quality"]["reliability"] if rb["dancers"] else None,
              "summary": rb["dancers"][db_].get("summary", {}) if rb["dancers"] else {}},
    })
    return out
