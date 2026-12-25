"""PASO AI Coach API (owner only; others get 404). Ported 1:1 from core/api/coach.py (Flask).

GET    /coach[?video=<id>&t=<sec>]                page (Report / Ask / Knowledge): served by the React app
GET    /api/coach/status                          LLM provider status (offline by default)
POST   /api/coach/report/<video_id>[?refresh=1]   grounded coach report (cached per bundle + engine + model)
GET    /api/coach/threads                         the user's conversations
POST   /api/coach/threads                         {video_id?, title?}
GET    /api/coach/threads/<id>                    thread + messages
POST   /api/coach/threads/<id>/messages           {content, t_sec?} → coach answer
DELETE /api/coach/threads/<id>                    delete a conversation (user-initiated)
GET    /api/coach/usage                           the user's own LLM token and cost totals
"""

import json

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from backend.ownership import bad_request, current_user, not_found, owned_or_404, owned_video_or_404
from core.adapters.repository import get_repo
from core.coach import chat, engine
from core.coach import service as svc
from core.llm.gateway import db_usage_sink, get_gateway
from core.musicality.timing import timing_report
from core.shared.db import as_float, clean_text, decode_row

router = APIRouter(tags=["coach"])
MAX_QUESTION = 2000


async def json_body(request: Request) -> dict:
    """Request JSON as a dict, like Flask's get_json(silent=True) or {}."""
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def created(obj) -> JSONResponse:
    return JSONResponse(jsonable_encoder(obj), status_code=201)


def _own_video(video_id: int, user: dict) -> dict:
    v = owned_video_or_404(video_id, user)
    if v["user_id"] != user["id"]:
        raise not_found()  # coaching data is personal: only the owner
    return v


def _analysis(video: dict) -> tuple[dict | None, dict | None, dict | None]:
    """(movement result, compact music, timing report) for an owned video."""
    import backend.routers.movement as mv
    from core.musicality import service as music_svc
    result, _ = mv.movement_for_video(video)
    music = music_svc.music_for_video(get_repo(), video)
    timing = timing_report(result, music) if result is not None and music else None
    return result, music, timing


def _bundle(video: dict) -> tuple[dict, dict | None, dict | None]:
    result, music, timing = _analysis(video)
    return engine.build_bundle(result, music, video, timing), result, music


@router.get("/api/coach/status")
def status(user: dict = Depends(current_user)):
    return get_gateway().status()


@router.post("/api/coach/report/{video_id}")
def report(video_id: int, refresh: str | None = None, user: dict = Depends(current_user)):
    video = _own_video(video_id, user)
    repo = get_repo()
    gw = get_gateway(db_usage_sink(repo))
    model = gw.status()["models"]["standard"] if gw.available else None
    bundle, _, _ = _bundle(video)
    key = engine.bundle_key(bundle, gw.name, model)
    if refresh != "1":
        cached = svc.cached_report(repo, user["id"], video_id, key)
        if cached:
            return {**cached, "served_from_cache": True}
    rep = engine.offline_report(bundle)
    if gw.available and rep.get("available"):
        try:
            res = gw.complete(system=chat.system_prompt(), tier="standard", max_tokens=1200, feature="coach_report",
                              user_id=user["id"], messages=[{"role": "user", "content":
                              "Write a short, encouraging coaching summary (max 120 words) for this analysis. "
                              "Only use facts from the bundle.\n" + json.dumps(bundle, default=str)}])
            rep["narrative"] = {"text": res.text, "provider": res.provider, "model": res.model,
                                "cost_usd": res.cost_usd, "tokens_in": res.tokens_in, "tokens_out": res.tokens_out}
        except Exception as e:  # LLM is optional: keep the grounded report
            rep["narrative_error"] = type(e).__name__
    svc.save_report(repo, user["id"], video_id, key, rep, gw.name, model)
    return {**rep, "served_from_cache": False}


@router.get("/api/coach/threads")
def list_threads(user: dict = Depends(current_user)):
    return {"threads": svc.threads(get_repo(), user["id"])}


@router.post("/api/coach/threads")
def new_thread(user: dict = Depends(current_user), body: dict = Depends(json_body)):
    vid = body.get("video_id")
    if vid not in (None, ""):
        try:
            vid = int(vid)
        except (TypeError, ValueError):
            return bad_request("video_id must be an integer")
        video = _own_video(vid, user)
        title = body.get("title") or f"About: {video.get('title')}"
    else:
        vid, title = None, body.get("title")
    return created(svc.create_thread(get_repo(), user["id"], vid, title))


@router.get("/api/coach/threads/{tid}")
def get_thread(tid: int, user: dict = Depends(current_user)):
    t = owned_or_404(svc.T_THREADS, tid, user)
    return {"thread": decode_row(t), "messages": svc.messages(get_repo(), tid)}


@router.delete("/api/coach/threads/{tid}")
def del_thread(tid: int, user: dict = Depends(current_user)):
    owned_or_404(svc.T_THREADS, tid, user)
    svc.delete_thread(get_repo(), tid)
    return {"deleted": tid}


@router.post("/api/coach/threads/{tid}/messages")
def ask(tid: int, user: dict = Depends(current_user), body: dict = Depends(json_body)):
    thread = owned_or_404(svc.T_THREADS, tid, user)
    q = clean_text(body.get("content"), MAX_QUESTION)
    if not q:
        return bad_request("ask a question")
    t_sec = as_float(body.get("t_sec"), 0, 6 * 3600) if body.get("t_sec") not in (None, "") else None
    repo = get_repo()
    history = svc.messages(repo, tid)
    bundle, moment = None, None
    if thread.get("video_id"):
        video = repo.get("bachata.videos", thread["video_id"])
        if video and video["user_id"] == user["id"]:
            bundle, result, music = _bundle(video)
            if t_sec is not None:
                moment = engine.moment_facts(result, music, t_sec)
    user_msg = svc.add_message(repo, tid, user["id"], "user", q + (f"\n[at {t_sec:.1f} s]" if t_sec is not None else ""))

    gw = get_gateway(db_usage_sink(repo))
    answer = None
    if gw.available:
        try:
            msgs, kb_keys = chat.llm_messages(q, bundle, history, moment)
            res = gw.complete(system=chat.system_prompt(), messages=msgs, tier="standard", max_tokens=1500,
                              feature="coach_chat", user_id=user["id"])
            if res.text:
                answer = svc.add_message(repo, tid, user["id"], "assistant", res.text, provider=res.provider, model=res.model,
                                         tokens_in=res.tokens_in, tokens_out=res.tokens_out, cost_usd=res.cost_usd,
                                         grounding={"bundle": bool(bundle), "moment": moment, "kb": kb_keys,
                                                    "video_id": thread.get("video_id")})
        except Exception as e:  # includes LLMUnavailable: fall back to the grounded offline coach
            print(f"coach llm fallback: {type(e).__name__}")
    if answer is None:
        off = chat.offline_answer(q, bundle, t_sec, moment)
        g = dict(off["grounding"], intent=off["intent"], video_id=thread.get("video_id"), moment=moment)
        answer = svc.add_message(repo, tid, user["id"], "assistant", off["content"], provider="offline", grounding=g)
    if len(history) == 0 and not thread.get("video_id"):
        svc.touch_thread(repo, tid, q[:60])
    else:
        svc.touch_thread(repo, tid)
    return created({"question": user_msg, "answer": answer})


@router.get("/api/coach/usage")
def usage(user: dict = Depends(current_user)):
    return svc.usage_totals(get_repo(), user["id"])
