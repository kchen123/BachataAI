"""My Repertoire API and page (owner-only personal data).

GET    /repertoire                                   page
GET    /api/repertoire/moves                         library (?status=&family=&style=)
POST   /api/repertoire/moves                         {move_key} (knowledge base) or {name, style?} (custom)
PATCH  /api/repertoire/moves/<id>                    {status?, notes?, name?}
DELETE /api/repertoire/moves/<id>                    remove from library (with its tags and reviews)
POST   /api/repertoire/moves/<id>/review             {rating: 0-5 | again/hard/good/easy}
GET    /api/repertoire/due                           due reviews + "haven't danced X" prompts
GET    /api/repertoire/moves/<id>/instances          tagged moments of a move
POST   /api/repertoire/moves/<id>/instances          {video_id, start_sec, end_sec?, note?}
POST   /api/repertoire/instances                     {move_key | repertoire_move_id, video_id, start_sec, end_sec?,
                                                      source?, confidence?, note?}  (Studio "Tag move"; adds the
                                                      move to the library from the knowledge base if needed)
DELETE /api/repertoire/instances/<id>
GET    /api/repertoire/videos/<video_id>/tags
GET    /api/repertoire/videos/<video_id>/suggestions suggested moves from the movement analysis (not saved)
GET    /api/repertoire/stats
"""

from flask import Blueprint, abort, jsonify, render_template, request

from core.adapters.repository import get_repo
from core.api.media import _owned_video_or_404
from core.repertoire import library, service, srs, stats, suggest
from core.shared.db import clean_text
from core.shared.web import current_user, owned_or_404

repertoire_bp = Blueprint("repertoire", __name__)


def _own_video_for_write(video_id, user):
    try:
        vid = int(video_id)
    except (TypeError, ValueError):
        abort(400)
    video = _owned_video_or_404(vid)
    if video["user_id"] != user["id"]:
        abort(404)
    return video


@repertoire_bp.route("/repertoire")
def page():
    return render_template("repertoire.html", user=current_user())


@repertoire_bp.route("/api/repertoire/moves", methods=["GET"])
def list_moves():
    user = current_user()
    repo = get_repo()
    rows = [service.public_move(repo, r) for r in service.list_moves(repo, user["id"])]
    for key in ("status", "family"):
        if request.args.get(key):
            rows = [r for r in rows if r.get(key) == request.args[key]]
    if request.args.get("style"):
        rows = [r for r in rows if request.args["style"] in (r.get("styles") or [])]
    return jsonify({"moves": rows})


@repertoire_bp.route("/api/repertoire/moves", methods=["POST"])
def add_move():
    user = current_user()
    body = request.get_json(silent=True) or {}
    cols, err = library.resolve_move(body)
    if err:
        return jsonify({"error": err}), 400
    status = body.get("status") or "learning"
    if status not in library.STATUSES:
        return jsonify({"error": "status must be learning, comfortable or mastered"}), 400
    repo = get_repo()
    row, created = service.add_move(repo, user["id"], cols, status, clean_text(body.get("notes"), 4000))
    if not created:
        return jsonify({"error": "already in your library", "move": service.public_move(repo, row)}), 409
    return jsonify(service.public_move(repo, row)), 201


@repertoire_bp.route("/api/repertoire/moves/<int:move_id>", methods=["PATCH"])
def edit_move(move_id):
    user = current_user()
    owned_or_404(service.T_MOVES, move_id, user)
    body = request.get_json(silent=True) or {}
    data = {}
    if "status" in body:
        if body["status"] not in library.STATUSES:
            return jsonify({"error": "status must be learning, comfortable or mastered"}), 400
        data["status"] = body["status"]
    if "notes" in body:
        data["notes"] = clean_text(body.get("notes"), 4000)
    if "name" in body:
        name = clean_text(body.get("name"), 120)
        if not name:
            return jsonify({"error": "name cannot be empty"}), 400
        data["name"] = name
    if not data:
        return jsonify({"error": "nothing to change"}), 400
    repo = get_repo()
    return jsonify(service.public_move(repo, repo.update(service.T_MOVES, move_id, data)))


@repertoire_bp.route("/api/repertoire/moves/<int:move_id>", methods=["DELETE"])
def delete_move(move_id):
    user = current_user()
    owned_or_404(service.T_MOVES, move_id, user)
    service.delete_move(get_repo(), move_id)
    return jsonify({"deleted": move_id})


@repertoire_bp.route("/api/repertoire/moves/<int:move_id>/review", methods=["POST"])
def review(move_id):
    user = current_user()
    move = owned_or_404(service.T_MOVES, move_id, user)
    q = srs.parse_rating((request.get_json(silent=True) or {}).get("rating"))
    if q is None:
        return jsonify({"error": "rating must be 0-5 or again/hard/good/easy"}), 400
    repo = get_repo()
    return jsonify(service.public_move(repo, service.review(repo, move, q), with_instances=False))


@repertoire_bp.route("/api/repertoire/due")
def due():
    user = current_user()
    repo = get_repo()
    out = service.due_and_neglected(repo, user["id"])
    out["streak_days"] = srs.streak(service.review_dates(repo, user["id"]), service.utcnow().date())
    return jsonify(out)


@repertoire_bp.route("/api/repertoire/moves/<int:move_id>/instances", methods=["GET"])
def move_instances(move_id):
    user = current_user()
    owned_or_404(service.T_MOVES, move_id, user)
    repo = get_repo()
    return jsonify({"instances": [service.public_instance(i) for i in service.instances_for_move(repo, move_id)]})


@repertoire_bp.route("/api/repertoire/moves/<int:move_id>/instances", methods=["POST"])
def add_move_instance(move_id):
    user = current_user()
    move = owned_or_404(service.T_MOVES, move_id, user)
    body = request.get_json(silent=True) or {}
    video = _own_video_for_write(body.get("video_id"), user)
    data, err = library.validate_instance(body)
    if err:
        return jsonify({"error": err}), 400
    row = service.add_instance(get_repo(), user["id"], move, video["id"], data)
    return jsonify(service.public_instance(row)), 201


@repertoire_bp.route("/api/repertoire/instances", methods=["POST"])
def add_instance():
    """Tag a moment of a video with a move; adds the move to the library if needed."""
    user = current_user()
    body = request.get_json(silent=True) or {}
    video = _own_video_for_write(body.get("video_id"), user)
    data, err = library.validate_instance(body)
    if err:
        return jsonify({"error": err}), 400
    repo = get_repo()
    created = False
    if body.get("repertoire_move_id"):
        try:
            move = owned_or_404(service.T_MOVES, int(body["repertoire_move_id"]), user)
        except (TypeError, ValueError):
            return jsonify({"error": "invalid repertoire_move_id"}), 400
    else:
        cols, err = library.resolve_move(body)
        if err:
            return jsonify({"error": err}), 400
        move, created = service.add_move(repo, user["id"], cols)
    row = service.add_instance(repo, user["id"], move, video["id"], data)
    out = service.public_instance(row)
    out["move"] = {"id": move["id"], "name": move["name"], "move_key": move["move_key"], "added_to_library": created}
    return jsonify(out), 201


@repertoire_bp.route("/api/repertoire/instances/<int:inst_id>", methods=["DELETE"])
def delete_instance(inst_id):
    user = current_user()
    owned_or_404(service.T_INST, inst_id, user)
    get_repo().delete(service.T_INST, inst_id)
    return jsonify({"deleted": inst_id})


@repertoire_bp.route("/api/repertoire/videos/<int:video_id>/tags")
def video_tags(video_id):
    user = current_user()
    _own_video_for_write(video_id, user)
    repo = get_repo()
    names = {m["id"]: m for m in service.list_moves(repo, user["id"])}
    out = []
    for i in service.instances_for_video(repo, user["id"], video_id):
        p = service.public_instance(i)
        m = names.get(i["repertoire_move_id"])
        p["move_name"], p["move_key"] = (m["name"], m["move_key"]) if m else (None, None)
        out.append(p)
    return jsonify({"tags": out})


@repertoire_bp.route("/api/repertoire/videos/<int:video_id>/suggestions")
def video_suggestions(video_id):
    from core.api.movement import movement_for_video
    from core.knowledge import base as kb

    user = current_user()
    video = _own_video_for_write(video_id, user)
    result, _ = movement_for_video(video)
    if result is None:
        return jsonify({"suggestions": [], "note": "This video needs a pose analysis (Analyze in Studio) before PASO can suggest moves."})
    repo = get_repo()
    moves = {m["id"]: m for m in service.list_moves(repo, user["id"])}
    existing = [{"move_key": moves[i["repertoire_move_id"]]["move_key"], "start_sec": i["start_sec"], "end_sec": i.get("end_sec")}
                for i in service.instances_for_video(repo, user["id"], video_id) if i["repertoire_move_id"] in moves]
    sugg = suggest.suggestions(result, existing)
    for s in sugg:
        e = kb.get(s["move_key"])
        s["move_name"] = e["title"] if e else s["move_key"]
    return jsonify({"suggestions": sugg,
                    "note": "Suggestions are guesses from detected turns, pauses and step runs. Confirm only what is right."})


@repertoire_bp.route("/api/repertoire/stats")
def repertoire_stats():
    user = current_user()
    repo = get_repo()
    moves = [service.public_move(repo, r, with_instances=False) for r in service.list_moves(repo, user["id"])]
    out = stats.library_stats(moves)
    out["tagged_moments"] = len(repo.select(service.T_INST, {"user_id": user["id"]}))
    out["reviews"] = len(service.review_dates(repo, user["id"]))
    out["streak_days"] = srs.streak(service.review_dates(repo, user["id"]), service.utcnow().date())
    return jsonify(out)
