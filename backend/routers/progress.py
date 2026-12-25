"""My Progress API (owner-only; admins see only their own progress here).
FastAPI port of the former Flask blueprint core/api/progress.py.

GET    /progress                         page (now served by the React app)
POST   /api/progress/sync                capture skill snapshots for analysed videos (≤ 30 per call)
GET    /api/progress/overview?role=      latest profile, per-skill trends, practice stats, goals
GET    /api/progress/skills/<skill>      one skill's series and trend
GET    /api/progress/videos?role=        snapshot per video with the chosen dancer
PATCH  /api/progress/videos/<video_id>   {dancer}: which dancer in this video is you
GET    /api/progress/practice            practice log + heatmap/streak/weekly
POST   /api/progress/practice            {practiced_on?, minutes, focus?, notes?, video_id?}
DELETE /api/progress/practice/<id>
GET    /api/progress/goals               goals with progress
POST   /api/progress/goals               {skill_key, target, deadline?, note?}
PATCH  /api/progress/goals/<id>          {target?, deadline?, status?, note?}
DELETE /api/progress/goals/<id>
"""

import datetime as dt

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from backend.ownership import bad_request, current_user, not_found, owned_or_404, owned_video_or_404
from core.adapters.repository import get_repo
from core.insights.profile import SKILL_LABELS
from core.progress import service as ps
from core.progress import trends
from core.shared.db import decode_row

router = APIRouter(tags=["progress"])


async def _json_body(request: Request) -> dict:
    """Like Flask's get_json(silent=True) or {}: invalid or non-object bodies read as {}."""
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def _today() -> dt.date:
    return dt.date.today()


def _role(role: str | None = None):
    return role if role in ("lead", "follow") else None


def _goal_view(g: dict, pts_by_skill: dict) -> dict:
    return {**g, **trends.goal_progress(g, pts_by_skill.get(g["skill_key"], []), _today()),
            "skill_label": SKILL_LABELS.get(g["skill_key"], g["skill_key"])}


def _own_video_or_404(video_id: int, user: dict) -> dict:
    """Own videos only, also for admins (progress is personal)."""
    video = owned_video_or_404(video_id, user)
    if video["user_id"] != user["id"]:
        raise not_found()
    return video


@router.post("/api/progress/sync")
def sync(user: dict = Depends(current_user)):
    return ps.sync_user(get_repo(), user["id"])


@router.get("/api/progress/overview")
def overview(role: str | None = Depends(_role), user: dict = Depends(current_user)):
    repo = get_repo()
    pts = ps.points(repo, user["id"], role)
    per_skill = {k: trends.series(pts, k) for k in SKILL_LABELS}
    latest = pts[-1] if pts else None
    return {
        "skills": [{"key": k, "label": SKILL_LABELS[k], "trend": trends.trend(per_skill[k]),
                    "series": per_skill[k][-40:]} for k in SKILL_LABELS],
        "latest": {"video_id": latest["video_id"], "title": latest["title"], "date": latest["date"],
                   "dancer": latest["dancer"], "profile": latest["profile"]} if latest else None,
        "videos_tracked": len(pts),
        "practice": trends.practice_stats(ps.practice_sessions(repo, user["id"]), _today()),
        "goals": [_goal_view(g, per_skill) for g in ps.goals(repo, user["id"])],
        "note": "Skill scores are estimates from 2D video with stated formulas. Compare yourself over time.",
    }


@router.get("/api/progress/skills/{skill}")
def skill(skill: str, role: str | None = Depends(_role), user: dict = Depends(current_user)):
    if skill not in SKILL_LABELS:
        raise not_found()
    s = trends.series(ps.points(get_repo(), user["id"], role), skill)
    return {"skill": skill, "label": SKILL_LABELS[skill], "series": s, "trend": trends.trend(s)}


@router.get("/api/progress/videos")
def videos(role: str | None = Depends(_role), user: dict = Depends(current_user)):
    out = []
    for p in ps.points(get_repo(), user["id"], role):
        out.append({k: p[k] for k in ("video_id", "title", "date", "dancer", "dancers", "music_used")}
                   | {"overall": p["profile"].get("overall"), "role": p["profile"].get("role")})
    return {"videos": out}


@router.patch("/api/progress/videos/{video_id}")
def set_video_dancer(video_id: int, body: dict = Depends(_json_body), user: dict = Depends(current_user)):
    _own_video_or_404(video_id, user)
    snap = ps.snapshot_for(get_repo(), user["id"], video_id)
    if not snap:
        return bad_request("sync this video first", 404)
    try:
        dancer = int(body.get("dancer"))
        ps.set_dancer(get_repo(), snap, dancer)
    except (TypeError, ValueError):
        return bad_request("dancer must be one of the dancers in this video")
    return {"video_id": video_id, "dancer": dancer}


@router.get("/api/progress/practice")
def practice_list(user: dict = Depends(current_user)):
    rows = ps.practice_sessions(get_repo(), user["id"])
    return {"sessions": rows[:200], "stats": trends.practice_stats(rows, _today())}


@router.post("/api/progress/practice")
def practice_add(body: dict = Depends(_json_body), user: dict = Depends(current_user)):
    data, err = ps.validate_practice(body, _today())
    if err:
        return bad_request(err)
    if body.get("video_id"):
        try:
            vid = int(body["video_id"])
        except (TypeError, ValueError):
            return bad_request("video_id must be a number")
        _own_video_or_404(vid, user)
        data["video_id"] = vid
    row = get_repo().add(ps.T_PRACTICE, {**data, "user_id": user["id"]})
    return JSONResponse(jsonable_encoder(decode_row(row)), status_code=201)


@router.delete("/api/progress/practice/{sid}")
def practice_delete(sid: int, user: dict = Depends(current_user)):
    owned_or_404(ps.T_PRACTICE, sid, user)
    get_repo().delete(ps.T_PRACTICE, sid)
    return {"deleted": sid}


def _per_skill(user_id, role):
    pts = ps.points(get_repo(), user_id, role)
    return {k: trends.series(pts, k) for k in SKILL_LABELS}


@router.get("/api/progress/goals")
def goals_list(role: str | None = Depends(_role), user: dict = Depends(current_user)):
    per = _per_skill(user["id"], role)
    return {"goals": [_goal_view(g, per) for g in ps.goals(get_repo(), user["id"])]}


@router.post("/api/progress/goals")
def goals_add(body: dict = Depends(_json_body), role: str | None = Depends(_role),
              user: dict = Depends(current_user)):
    data, err = ps.validate_goal(body)
    if err:
        return bad_request(err)
    if len(ps.goals(get_repo(), user["id"])) >= 50:
        return bad_request("too many goals")
    row = decode_row(get_repo().add(ps.T_GOALS, {**data, "user_id": user["id"], "status": "active"}))
    return JSONResponse(jsonable_encoder(_goal_view(row, _per_skill(user["id"], role))), status_code=201)


@router.patch("/api/progress/goals/{gid}")
def goals_edit(gid: int, body: dict = Depends(_json_body), role: str | None = Depends(_role),
               user: dict = Depends(current_user)):
    owned_or_404(ps.T_GOALS, gid, user)
    body.pop("skill_key", None)  # a goal's skill doesn't change; create a new goal instead
    data, err = ps.validate_goal(body, partial=True)
    if err:
        return bad_request(err)
    row = decode_row(get_repo().update(ps.T_GOALS, gid, data))
    return _goal_view(row, _per_skill(user["id"], role))


@router.delete("/api/progress/goals/{gid}")
def goals_delete(gid: int, user: dict = Depends(current_user)):
    owned_or_404(ps.T_GOALS, gid, user)
    get_repo().delete(ps.T_GOALS, gid)
    return {"deleted": gid}
