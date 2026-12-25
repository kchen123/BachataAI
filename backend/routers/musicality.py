"""Musicality API.

GET    /musicality                                 page (now a React route served by the SPA)
POST   /api/musicality/analyse?sr=&video_id=&title=   body: mono int16 PCM (application/octet-stream),
                                                   decoded and downsampled in the browser. Only the
                                                   analysis result is stored, never the audio.
GET    /api/musicality/songs                       the user's analysed songs
GET    /api/musicality/<id>                        full result (counts corrected)
PATCH  /api/musicality/<id>                        {title?, count_offset?, one_beat_index?}
DELETE /api/musicality/<id>                        remove an analysis (user-initiated)
GET    /api/videos/<id>/musicality[?compact=1]     latest analysis for a video (owner/admin)
GET    /api/videos/<id>/timing                     dancer step-to-beat timing (needs pose + musicality)
"""

import time

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from backend.ownership import current_user, not_found, owned_or_404, owned_video_or_404
from core.adapters.repository import get_repo
from core.musicality import audio, service
from core.musicality.timing import timing_report
from core.shared.db import clean_text

router = APIRouter(tags=["musicality"])
MAX_AUDIO_BYTES = 2 * audio.TARGET_SR * audio.MAX_SECONDS + 1024  # int16 mono at the target rate


def _err(msg: str, code: int) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=code)


def _int_arg(raw: str | None) -> int | None:
    """Like Flask's request.args.get(key, type=int): None when missing or invalid."""
    try:
        return int(raw) if raw is not None else None
    except ValueError:
        return None


async def json_body(request: Request) -> dict:
    """Request JSON as a dict, like Flask's get_json(silent=True) or {}."""
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def _own_video_for_analysis(video_id: int, user: dict) -> dict:
    video = owned_video_or_404(video_id, user)
    if video["user_id"] != user["id"]:
        raise not_found()  # admins may read, but a song analysis belongs to the video's owner
    return video


def _analyse(user: dict, sr: int, video: dict | None, raw: bytes, title_arg: str | None):
    pcm16 = audio.pcm_from_bytes(raw)
    if len(pcm16) < sr * audio.MIN_SECONDS:
        return _err(f"audio too short (need at least {audio.MIN_SECONDS} s)", 400)
    repo = get_repo()
    h = audio.audio_hash_bytes(raw, sr)
    cached = service.find_by_hash(repo, user["id"], h)
    if cached and (cached.get("video_id") == (video["id"] if video else None)):
        return {**service.full_for(cached), "served_from_cache": True}
    t0 = time.perf_counter()
    if cached:
        result = cached["result"]
    else:
        try:
            result = audio.analyse_audio(pcm16, sr)
        except ValueError as e:
            return _err(str(e), 400)
    result = dict(result)
    result["processing_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    title = clean_text(title_arg, 200) or (video.get("title") if video else "Untitled song")
    row = service.save(repo, user["id"], video["id"] if video else None, "video" if video else "file", title, h, result)
    return JSONResponse({**service.full_for(row), "served_from_cache": bool(cached)}, status_code=201)


@router.post("/api/musicality/analyse")
async def analyse(request: Request, user: dict = Depends(current_user)):
    q = request.query_params
    sr = _int_arg(q.get("sr")) or audio.TARGET_SR
    if not 4000 <= sr <= 48000:
        return _err("unsupported sample rate", 400)
    try:
        length = int(request.headers.get("content-length") or 0)
    except ValueError:
        length = 0
    if length > MAX_AUDIO_BYTES * max(1, sr / audio.TARGET_SR):
        return _err("audio too long (15 minutes maximum)", 413)
    video_id = _int_arg(q.get("video_id"))
    video = await run_in_threadpool(_own_video_for_analysis, video_id, user) if video_id else None
    raw = await request.body()
    return await run_in_threadpool(_analyse, user, sr, video, raw, q.get("title"))


@router.get("/api/musicality/songs")
def songs(user: dict = Depends(current_user)):
    return {"songs": service.list_for_user(get_repo(), user["id"])}


@router.get("/api/musicality/{aid}")
def one(aid: int, user: dict = Depends(current_user)):
    row = service.decode(owned_or_404(service.T, aid, user))
    return service.full_for(row)


@router.patch("/api/musicality/{aid}")
def edit(aid: int, user: dict = Depends(current_user), body: dict = Depends(json_body)):
    row = service.decode(owned_or_404(service.T, aid, user))
    data = {}
    if "title" in body:
        data["title"] = clean_text(body.get("title"), 200)
    if "one_beat_index" in body:
        try:
            idx = int(body["one_beat_index"])
        except (TypeError, ValueError):
            return _err("one_beat_index must be an integer", 400)
        n = len((row.get("result") or {}).get("beats") or [])
        if not 0 <= idx < max(1, n):
            return _err("beat index out of range", 400)
        data["count_offset"] = (idx - int(row["result"].get("one_index", 0))) % 8
    elif "count_offset" in body:
        try:
            data["count_offset"] = int(body["count_offset"]) % 8
        except (TypeError, ValueError):
            return _err("count_offset must be an integer", 400)
    if not data:
        return _err("nothing to change", 400)
    updated = service.decode(get_repo().update(service.T, aid, data))
    return service.full_for(updated)


@router.delete("/api/musicality/{aid}")
def delete(aid: int, user: dict = Depends(current_user)):
    owned_or_404(service.T, aid, user)
    get_repo().delete(service.T, aid)
    return {"deleted": aid}


@router.get("/api/videos/{video_id}/musicality")
def for_video(video_id: int, compact: str | None = None, user: dict = Depends(current_user)):
    video = owned_video_or_404(video_id, user)
    row = service.latest_for_video(get_repo(), video["user_id"], video_id)
    if not row:
        return _err("no musicality analysis for this video", 404)
    if compact == "1":
        return service.compact_for(row)
    return service.full_for(row)


@router.get("/api/videos/{video_id}/timing")
def timing(video_id: int, user: dict = Depends(current_user)):
    import backend.routers.movement as mv

    video = owned_video_or_404(video_id, user)
    music = service.music_for_video(get_repo(), video)
    if not music:
        return _err("analyse this video's song in Musicality first", 404)
    result, _ = mv.movement_for_video(video)
    if result is None:
        return _err("this video needs a pose analysis (Analyze in Studio)", 404)
    report = timing_report(result, music)
    report["video_id"] = video_id
    return report
