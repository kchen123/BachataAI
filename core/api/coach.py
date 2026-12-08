"""PASO AI Coach API and page (owner only; others get 404).

GET    /coach[?video=<id>&t=<sec>]                page (Report / Ask / Knowledge)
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

from flask import Blueprint, abort, jsonify, render_template, request

from core.adapters.repository import get_repo
from core.api.media import _owned_video_or_404
from core.coach import chat, engine
from core.coach import service as svc
from core.llm.gateway import db_usage_sink, get_gateway
from core.musicality.timing import timing_report
from core.shared.db import as_float, clean_text, decode_row
from core.shared.web import current_user, owned_or_404

coach_bp = Blueprint("coach", __name__)
MAX_QUESTION = 2000


def _own_video(video_id: int, user: dict) -> dict:
    v = _owned_video_or_404(video_id)
    if v["user_id"] != user["id"]:
        abort(404)  # coaching data is personal: only the owner
    return v


def _analysis(video: dict) -> tuple[dict | None, dict | None, dict | None]:
    """(movement result, compact music, timing report) for an owned video."""
    import core.api.movement as mv
    from core.musicality import service as music_svc
    result, _ = mv.movement_for_video(video)
    music = music_svc.music_for_video(get_repo(), video)
    timing = timing_report(result, music) if result is not None and music else None
    return result, music, timing


def _bundle(video: dict) -> tuple[dict, dict | None, dict | None]:
    result, music, timing = _analysis(video)
    return engine.build_bundle(result, music, video, timing), result, music


@coach_bp.route("/coach")
def page():
    user = current_user()
    return render_template("coach.html", user=user, preset_video=request.args.get("video", type=int),
                           preset_t=as_float(request.args.get("t"), 0, 6 * 3600))


@coach_bp.route("/api/coach/status")
def status():
    current_user()
    return jsonify(get_gateway().status())


@coach_bp.route("/api/coach/report/<int:video_id>", methods=["POST"])
def report(video_id):
    user = current_user()
    video = _own_video(video_id, user)
    repo = get_repo()
    gw = get_gateway(db_usage_sink(repo))
    model = gw.status()["models"]["standard"] if gw.available else None
    bundle, _, _ = _bundle(video)
    key = engine.bundle_key(bundle, gw.name, model)
    if request.args.get("refresh") != "1":
        cached = svc.cached_report(repo, user["id"], video_id, key)
        if cached:
            return jsonify({**cached, "served_from_cache": True})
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
    return jsonify({**rep, "served_from_cache": False})


@coach_bp.route("/api/coach/threads", methods=["GET"])
def list_threads():
    user = current_user()
    return jsonify({"threads": svc.threads(get_repo(), user["id"])})


@coach_bp.route("/api/coach/threads", methods=["POST"])
def new_thread():
    user = current_user()
    body = request.get_json(silent=True) or {}
    vid = body.get("video_id")
    if vid not in (None, ""):
        try:
            vid = int(vid)
        except (TypeError, ValueError):
            return jsonify({"error": "video_id must be an integer"}), 400
        video = _own_video(vid, user)
        title = body.get("title") or f"About: {video.get('title')}"
    else:
        vid, title = None, body.get("title")
    return jsonify(svc.create_thread(get_repo(), user["id"], vid, title)), 201


@coach_bp.route("/api/coach/threads/<int:tid>", methods=["GET"])
def get_thread(tid):
    user = current_user()
    t = owned_or_404(svc.T_THREADS, tid, user)
    return jsonify({"thread": decode_row(t), "messages": svc.messages(get_repo(), tid)})


@coach_bp.route("/api/coach/threads/<int:tid>", methods=["DELETE"])
def del_thread(tid):
    user = current_user()
    owned_or_404(svc.T_THREADS, tid, user)
    svc.delete_thread(get_repo(), tid)
    return jsonify({"deleted": tid})


@coach_bp.route("/api/coach/threads/<int:tid>/messages", methods=["POST"])
def ask(tid):
    user = current_user()
    thread = owned_or_404(svc.T_THREADS, tid, user)
    body = request.get_json(silent=True) or {}
    q = clean_text(body.get("content"), MAX_QUESTION)
    if not q:
        return jsonify({"error": "ask a question"}), 400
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
        except Exception as e:  # includes LLMUnavailable;  # fall back to the grounded offline coach
            print(f"coach llm fallback: {type(e).__name__}")
    if answer is None:
        off = chat.offline_answer(q, bundle, t_sec, moment)
        g = dict(off["grounding"], intent=off["intent"], video_id=thread.get("video_id"), moment=moment)
        answer = svc.add_message(repo, tid, user["id"], "assistant", off["content"], provider="offline", grounding=g)
    if len(history) == 0 and not thread.get("video_id"):
        svc.touch_thread(repo, tid, q[:60])
    else:
        svc.touch_thread(repo, tid)
    return jsonify({"question": user_msg, "answer": answer}), 201


@coach_bp.route("/api/coach/usage")
def usage():
    user = current_user()
    return jsonify(svc.usage_totals(get_repo(), user["id"]))
