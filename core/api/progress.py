"""My Progress API (owner-only; admins see only their own progress here).

GET    /progress                         page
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

from flask import Blueprint, abort, jsonify, render_template, request

from core.adapters.repository import get_repo
from core.api.media import _owned_video_or_404
from core.insights.profile import SKILL_LABELS
from core.progress import service as ps
from core.progress import trends
from core.shared.web import current_user, owned_or_404

progress_bp = Blueprint("progress", __name__)


def _today() -> dt.date:
    return dt.date.today()


def _role():
    r = request.args.get("role")
    return r if r in ("lead", "follow") else None


def _goal_view(g: dict, pts_by_skill: dict) -> dict:
    return {**g, **trends.goal_progress(g, pts_by_skill.get(g["skill_key"], []), _today()),
            "skill_label": SKILL_LABELS.get(g["skill_key"], g["skill_key"])}


@progress_bp.route("/progress")
def page():
    return render_template("progress.html", user=current_user(), skill_labels=SKILL_LABELS)


@progress_bp.route("/api/progress/sync", methods=["POST"])
def sync():
    user = current_user()
    return jsonify(ps.sync_user(get_repo(), user["id"]))


@progress_bp.route("/api/progress/overview")
def overview():
    user = current_user()
    repo = get_repo()
    pts = ps.points(repo, user["id"], _role())
    per_skill = {k: trends.series(pts, k) for k in SKILL_LABELS}
    latest = pts[-1] if pts else None
    return jsonify({
        "skills": [{"key": k, "label": SKILL_LABELS[k], "trend": trends.trend(per_skill[k]),
                    "series": per_skill[k][-40:]} for k in SKILL_LABELS],
        "latest": {"video_id": latest["video_id"], "title": latest["title"], "date": latest["date"],
                   "dancer": latest["dancer"], "profile": latest["profile"]} if latest else None,
        "videos_tracked": len(pts),
        "practice": trends.practice_stats(ps.practice_sessions(repo, user["id"]), _today()),
        "goals": [_goal_view(g, per_skill) for g in ps.goals(repo, user["id"])],
        "note": "Skill scores are estimates from 2D video with stated formulas. Compare yourself over time.",
    })


@progress_bp.route("/api/progress/skills/<skill>")
def skill(skill):
    user = current_user()
    if skill not in SKILL_LABELS:
        abort(404)
    s = trends.series(ps.points(get_repo(), user["id"], _role()), skill)
    return jsonify({"skill": skill, "label": SKILL_LABELS[skill], "series": s, "trend": trends.trend(s)})


@progress_bp.route("/api/progress/videos")
def videos():
    user = current_user()
    out = []
    for p in ps.points(get_repo(), user["id"], _role()):
        out.append({k: p[k] for k in ("video_id", "title", "date", "dancer", "dancers", "music_used")}
                   | {"overall": p["profile"].get("overall"), "role": p["profile"].get("role")})
    return jsonify({"videos": out})


@progress_bp.route("/api/progress/videos/<int:video_id>", methods=["PATCH"])
def set_video_dancer(video_id):
    user = current_user()
    video = _owned_video_or_404(video_id)
    if video["user_id"] != user["id"]:
        abort(404)
    snap = ps.snapshot_for(get_repo(), user["id"], video_id)
    if not snap:
        return jsonify({"error": "sync this video first"}), 404
    try:
        dancer = int((request.get_json(silent=True) or {}).get("dancer"))
        ps.set_dancer(get_repo(), snap, dancer)
    except (TypeError, ValueError):
        return jsonify({"error": "dancer must be one of the dancers in this video"}), 400
    return jsonify({"video_id": video_id, "dancer": dancer})


@progress_bp.route("/api/progress/practice", methods=["GET"])
def practice_list():
    user = current_user()
    rows = ps.practice_sessions(get_repo(), user["id"])
    return jsonify({"sessions": rows[:200], "stats": trends.practice_stats(rows, _today())})


@progress_bp.route("/api/progress/practice", methods=["POST"])
def practice_add():
    user = current_user()
    body = request.get_json(silent=True) or {}
    data, err = ps.validate_practice(body, _today())
    if err:
        return jsonify({"error": err}), 400
    if body.get("video_id"):
        try:
            vid = int(body["video_id"])
        except (TypeError, ValueError):
            return jsonify({"error": "video_id must be a number"}), 400
        video = _owned_video_or_404(vid)
        if video["user_id"] != user["id"]:
            abort(404)
        data["video_id"] = vid
    row = get_repo().add(ps.T_PRACTICE, {**data, "user_id": user["id"]})
    from core.shared.db import decode_row
    return jsonify(decode_row(row)), 201


@progress_bp.route("/api/progress/practice/<int:sid>", methods=["DELETE"])
def practice_delete(sid):
    user = current_user()
    owned_or_404(ps.T_PRACTICE, sid, user)
    get_repo().delete(ps.T_PRACTICE, sid)
    return jsonify({"deleted": sid})


def _per_skill(user_id):
    pts = ps.points(get_repo(), user_id, _role())
    return {k: trends.series(pts, k) for k in SKILL_LABELS}


@progress_bp.route("/api/progress/goals", methods=["GET"])
def goals_list():
    user = current_user()
    per = _per_skill(user["id"])
    return jsonify({"goals": [_goal_view(g, per) for g in ps.goals(get_repo(), user["id"])]})


@progress_bp.route("/api/progress/goals", methods=["POST"])
def goals_add():
    user = current_user()
    data, err = ps.validate_goal(request.get_json(silent=True) or {})
    if err:
        return jsonify({"error": err}), 400
    if len(ps.goals(get_repo(), user["id"])) >= 50:
        return jsonify({"error": "too many goals"}), 400
    from core.shared.db import decode_row
    row = decode_row(get_repo().add(ps.T_GOALS, {**data, "user_id": user["id"], "status": "active"}))
    return jsonify(_goal_view(row, _per_skill(user["id"]))), 201


@progress_bp.route("/api/progress/goals/<int:gid>", methods=["PATCH"])
def goals_edit(gid):
    user = current_user()
    owned_or_404(ps.T_GOALS, gid, user)
    body = request.get_json(silent=True) or {}
    body.pop("skill_key", None)  # a goal's skill doesn't change; create a new goal instead
    data, err = ps.validate_goal(body, partial=True)
    if err:
        return jsonify({"error": err}), 400
    from core.shared.db import decode_row
    row = decode_row(get_repo().update(ps.T_GOALS, gid, data))
    return jsonify(_goal_view(row, _per_skill(user["id"])))


@progress_bp.route("/api/progress/goals/<int:gid>", methods=["DELETE"])
def goals_delete(gid):
    user = current_user()
    owned_or_404(ps.T_GOALS, gid, user)
    get_repo().delete(ps.T_GOALS, gid)
    return jsonify({"deleted": gid})
