"""Musicality API and page.

GET    /musicality                                 page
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

from flask import Blueprint, abort, jsonify, render_template, request

from core.adapters.repository import get_repo
from core.api.media import _owned_video_or_404
from core.musicality import audio, service
from core.musicality.timing import timing_report
from core.shared.db import clean_text
from core.shared.web import current_user, owned_or_404

musicality_bp = Blueprint("musicality", __name__)
MAX_AUDIO_BYTES = 2 * audio.TARGET_SR * audio.MAX_SECONDS + 1024  # int16 mono at the target rate


@musicality_bp.route("/musicality")
def page():
    return render_template("musicality.html", user=current_user())


@musicality_bp.route("/api/musicality/analyse", methods=["POST"])
def analyse():
    user = current_user()
    sr = request.args.get("sr", type=int) or audio.TARGET_SR
    if not 4000 <= sr <= 48000:
        return jsonify({"error": "unsupported sample rate"}), 400
    if (request.content_length or 0) > MAX_AUDIO_BYTES * max(1, sr / audio.TARGET_SR):
        return jsonify({"error": "audio too long (15 minutes maximum)"}), 413
    video_id = request.args.get("video_id", type=int)
    video = None
    if video_id:
        video = _owned_video_or_404(video_id)
        if video["user_id"] != user["id"]:
            abort(404)
    raw = request.get_data(cache=False)
    pcm16 = audio.pcm_from_bytes(raw)
    if len(pcm16) < sr * audio.MIN_SECONDS:
        return jsonify({"error": f"audio too short (need at least {audio.MIN_SECONDS} s)"}), 400
    repo = get_repo()
    h = audio.audio_hash_bytes(raw, sr)
    cached = service.find_by_hash(repo, user["id"], h)
    if cached and (cached.get("video_id") == (video["id"] if video else None)):
        return jsonify({**service.full_for(cached), "served_from_cache": True})
    t0 = time.perf_counter()
    if cached:
        result = cached["result"]
    else:
        try:
            result = audio.analyse_audio(pcm16, sr)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
    result = dict(result)
    result["processing_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    title = clean_text(request.args.get("title"), 200) or (video.get("title") if video else "Untitled song")
    row = service.save(repo, user["id"], video["id"] if video else None, "video" if video else "file", title, h, result)
    return jsonify({**service.full_for(row), "served_from_cache": bool(cached)}), 201


@musicality_bp.route("/api/musicality/songs")
def songs():
    user = current_user()
    return jsonify({"songs": service.list_for_user(get_repo(), user["id"])})


@musicality_bp.route("/api/musicality/<int:aid>", methods=["GET"])
def one(aid):
    user = current_user()
    row = service.decode(owned_or_404(service.T, aid, user))
    return jsonify(service.full_for(row))


@musicality_bp.route("/api/musicality/<int:aid>", methods=["PATCH"])
def edit(aid):
    user = current_user()
    row = service.decode(owned_or_404(service.T, aid, user))
    body = request.get_json(silent=True) or {}
    data = {}
    if "title" in body:
        data["title"] = clean_text(body.get("title"), 200)
    if "one_beat_index" in body:
        try:
            idx = int(body["one_beat_index"])
        except (TypeError, ValueError):
            return jsonify({"error": "one_beat_index must be an integer"}), 400
        n = len((row.get("result") or {}).get("beats") or [])
        if not 0 <= idx < max(1, n):
            return jsonify({"error": "beat index out of range"}), 400
        data["count_offset"] = (idx - int(row["result"].get("one_index", 0))) % 8
    elif "count_offset" in body:
        try:
            data["count_offset"] = int(body["count_offset"]) % 8
        except (TypeError, ValueError):
            return jsonify({"error": "count_offset must be an integer"}), 400
    if not data:
        return jsonify({"error": "nothing to change"}), 400
    updated = service.decode(get_repo().update(service.T, aid, data))
    return jsonify(service.full_for(updated))


@musicality_bp.route("/api/musicality/<int:aid>", methods=["DELETE"])
def delete(aid):
    user = current_user()
    owned_or_404(service.T, aid, user)
    get_repo().delete(service.T, aid)
    return jsonify({"deleted": aid})


@musicality_bp.route("/api/videos/<int:video_id>/musicality")
def for_video(video_id):
    video = _owned_video_or_404(video_id)
    row = service.latest_for_video(get_repo(), video["user_id"], video_id)
    if not row:
        return jsonify({"error": "no musicality analysis for this video"}), 404
    if request.args.get("compact") == "1":
        return jsonify(service.compact_for(row))
    return jsonify(service.full_for(row))


@musicality_bp.route("/api/videos/<int:video_id>/timing")
def timing(video_id):
    from core.api.movement import movement_for_video

    video = _owned_video_or_404(video_id)
    music = service.music_for_video(get_repo(), video)
    if not music:
        return jsonify({"error": "analyse this video's song in Musicality first"}), 404
    result, _ = movement_for_video(video)
    if result is None:
        return jsonify({"error": "this video needs a pose analysis (Analyze in Studio)"}), 404
    report = timing_report(result, music)
    report["video_id"] = video_id
    return jsonify(report)
