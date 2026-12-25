"""My Repertoire API (owner-only personal data). Ported 1:1 from core/api/repertoire.py (Flask).

GET    /repertoire                                   page: served by the React app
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

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from backend.ownership import bad_request, current_user, not_found, owned_or_404, owned_video_or_404
from core.adapters.repository import get_repo
from core.repertoire import library, service, srs, stats, suggest
from core.shared.db import clean_text

router = APIRouter(tags=["repertoire"])


async def json_body(request: Request) -> dict:
    """Request JSON as a dict, like Flask's get_json(silent=True) or {}."""
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def _json(obj, status: int) -> JSONResponse:
    return JSONResponse(jsonable_encoder(obj), status_code=status)


def _own_video_for_write(video_id, user):
    try:
        vid = int(video_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="bad request")
    video = owned_video_or_404(vid, user)
    if video["user_id"] != user["id"]:
        raise not_found()
    return video


@router.get("/api/repertoire/moves")
def list_moves(request: Request, user: dict = Depends(current_user)):
    repo = get_repo()
    args = request.query_params
    rows = [service.public_move(repo, r) for r in service.list_moves(repo, user["id"])]
    for key in ("status", "family"):
        if args.get(key):
            rows = [r for r in rows if r.get(key) == args[key]]
    if args.get("style"):
        rows = [r for r in rows if args["style"] in (r.get("styles") or [])]
    return {"moves": rows}


@router.post("/api/repertoire/moves")
def add_move(user: dict = Depends(current_user), body: dict = Depends(json_body)):
    cols, err = library.resolve_move(body)
    if err:
        return bad_request(err)
    status = body.get("status") or "learning"
    if status not in library.STATUSES:
        return bad_request("status must be learning, comfortable or mastered")
    repo = get_repo()
    row, created = service.add_move(repo, user["id"], cols, status, clean_text(body.get("notes"), 4000))
    if not created:
        return _json({"error": "already in your library", "move": service.public_move(repo, row)}, 409)
    return _json(service.public_move(repo, row), 201)


@router.patch("/api/repertoire/moves/{move_id}")
def edit_move(move_id: int, user: dict = Depends(current_user), body: dict = Depends(json_body)):
    owned_or_404(service.T_MOVES, move_id, user)
    data = {}
    if "status" in body:
        if body["status"] not in library.STATUSES:
            return bad_request("status must be learning, comfortable or mastered")
        data["status"] = body["status"]
    if "notes" in body:
        data["notes"] = clean_text(body.get("notes"), 4000)
    if "name" in body:
        name = clean_text(body.get("name"), 120)
        if not name:
            return bad_request("name cannot be empty")
        data["name"] = name
    if not data:
        return bad_request("nothing to change")
    repo = get_repo()
    return service.public_move(repo, repo.update(service.T_MOVES, move_id, data))


@router.delete("/api/repertoire/moves/{move_id}")
def delete_move(move_id: int, user: dict = Depends(current_user)):
    owned_or_404(service.T_MOVES, move_id, user)
    service.delete_move(get_repo(), move_id)
    return {"deleted": move_id}


@router.post("/api/repertoire/moves/{move_id}/review")
def review(move_id: int, user: dict = Depends(current_user), body: dict = Depends(json_body)):
    move = owned_or_404(service.T_MOVES, move_id, user)
    q = srs.parse_rating(body.get("rating"))
    if q is None:
        return bad_request("rating must be 0-5 or again/hard/good/easy")
    repo = get_repo()
    return service.public_move(repo, service.review(repo, move, q), with_instances=False)


@router.get("/api/repertoire/due")
def due(user: dict = Depends(current_user)):
    repo = get_repo()
    out = service.due_and_neglected(repo, user["id"])
    out["streak_days"] = srs.streak(service.review_dates(repo, user["id"]), service.utcnow().date())
    return out


@router.get("/api/repertoire/moves/{move_id}/instances")
def move_instances(move_id: int, user: dict = Depends(current_user)):
    owned_or_404(service.T_MOVES, move_id, user)
    repo = get_repo()
    return {"instances": [service.public_instance(i) for i in service.instances_for_move(repo, move_id)]}


@router.post("/api/repertoire/moves/{move_id}/instances")
def add_move_instance(move_id: int, user: dict = Depends(current_user), body: dict = Depends(json_body)):
    move = owned_or_404(service.T_MOVES, move_id, user)
    video = _own_video_for_write(body.get("video_id"), user)
    data, err = library.validate_instance(body)
    if err:
        return bad_request(err)
    row = service.add_instance(get_repo(), user["id"], move, video["id"], data)
    return _json(service.public_instance(row), 201)


@router.post("/api/repertoire/instances")
def add_instance(user: dict = Depends(current_user), body: dict = Depends(json_body)):
    """Tag a moment of a video with a move; adds the move to the library if needed."""
    video = _own_video_for_write(body.get("video_id"), user)
    data, err = library.validate_instance(body)
    if err:
        return bad_request(err)
    repo = get_repo()
    created = False
    if body.get("repertoire_move_id"):
        try:
            move = owned_or_404(service.T_MOVES, int(body["repertoire_move_id"]), user)
        except (TypeError, ValueError):
            return bad_request("invalid repertoire_move_id")
    else:
        cols, err = library.resolve_move(body)
        if err:
            return bad_request(err)
        move, created = service.add_move(repo, user["id"], cols)
    row = service.add_instance(repo, user["id"], move, video["id"], data)
    out = service.public_instance(row)
    out["move"] = {"id": move["id"], "name": move["name"], "move_key": move["move_key"], "added_to_library": created}
    return _json(out, 201)


@router.delete("/api/repertoire/instances/{inst_id}")
def delete_instance(inst_id: int, user: dict = Depends(current_user)):
    owned_or_404(service.T_INST, inst_id, user)
    get_repo().delete(service.T_INST, inst_id)
    return {"deleted": inst_id}


@router.get("/api/repertoire/videos/{video_id}/tags")
def video_tags(video_id: int, user: dict = Depends(current_user)):
    _own_video_for_write(video_id, user)
    repo = get_repo()
    names = {m["id"]: m for m in service.list_moves(repo, user["id"])}
    out = []
    for i in service.instances_for_video(repo, user["id"], video_id):
        p = service.public_instance(i)
        m = names.get(i["repertoire_move_id"])
        p["move_name"], p["move_key"] = (m["name"], m["move_key"]) if m else (None, None)
        out.append(p)
    return {"tags": out}


@router.get("/api/repertoire/videos/{video_id}/suggestions")
def video_suggestions(video_id: int, user: dict = Depends(current_user)):
    import backend.routers.movement as mv
    from core.knowledge import base as kb

    video = _own_video_for_write(video_id, user)
    result, _ = mv.movement_for_video(video)
    if result is None:
        return {"suggestions": [], "note": "This video needs a pose analysis (Analyze in Studio) before PASO can suggest moves."}
    repo = get_repo()
    moves = {m["id"]: m for m in service.list_moves(repo, user["id"])}
    existing = [{"move_key": moves[i["repertoire_move_id"]]["move_key"], "start_sec": i["start_sec"], "end_sec": i.get("end_sec")}
                for i in service.instances_for_video(repo, user["id"], video_id) if i["repertoire_move_id"] in moves]
    sugg = suggest.suggestions(result, existing)
    for s in sugg:
        e = kb.get(s["move_key"])
        s["move_name"] = e["title"] if e else s["move_key"]
    return {"suggestions": sugg,
            "note": "Suggestions are guesses from detected turns, pauses and step runs. Confirm only what is right."}


@router.get("/api/repertoire/stats")
def repertoire_stats(user: dict = Depends(current_user)):
    repo = get_repo()
    moves = [service.public_move(repo, r, with_instances=False) for r in service.list_moves(repo, user["id"])]
    out = stats.library_stats(moves)
    out["tagged_moments"] = len(repo.select(service.T_INST, {"user_id": user["id"]}))
    out["reviews"] = len(service.review_dates(repo, user["id"]))
    out["streak_days"] = srs.streak(service.review_dates(repo, user["id"]), service.utcnow().date())
    return out
