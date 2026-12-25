"""PASO Arena: Jack & Jill practice and competition preparation (owner-only).

GET    /arena                               page
GET    /api/arena/sessions                  the user's sessions
POST   /api/arena/sessions                  {kind, title?, level?, role?, settings{mode}, competition_name?, competition_date?}
GET    /api/arena/sessions/<id>             session + runs
PATCH  /api/arena/sessions/<id>             {title?, status?, plan_done?[], refresh_focus?}
DELETE /api/arena/sessions/<id>             delete session and its runs (user-initiated)
POST   /api/arena/sessions/<id>/rounds      draw the next round {mode?, seed?}
PATCH  /api/arena/runs/<id>                 {video_id?, self_scores?, notes?}
POST   /api/arena/runs/<id>/score           practice rubric from the linked video {dancer?}
GET    /api/arena/sessions/<id>/summary     consistency across scored runs
GET    /api/arena/sessions/<id>/plan        week-by-week competition plan
"""

import datetime as dt
import secrets

from flask import Blueprint, abort, jsonify, render_template, request

from core.adapters.repository import get_repo
from core.adapters.videos import VideosAdapter
from core.api.media import _owned_video_or_404
from core.arena import draw, plan, rubric, service
from core.shared.db import clean_text, to_jsonb
from core.shared.web import current_user, owned_or_404

arena_bp = Blueprint("arena", __name__)


def _session(sid, user):
    return service.session_row(owned_or_404(service.T_SESSIONS, sid, user))


def _run(rid, user):
    return service.run_row(owned_or_404(service.T_RUNS, rid, user))


def _own_video(video_id, user):
    video = _owned_video_or_404(video_id)
    if video["user_id"] != user["id"]:
        abort(404)
    return video


def _focus_skills(repo, user) -> list[str]:
    """Weakest skills on the user's most recent analysed video (default focus if none)."""
    from core.api.movement import movement_for_video
    from core.insights.profile import skill_profile, weakest
    from core.musicality.service import music_for_video
    from core.musicality.timing import timing_report
    vids = sorted((v for v in VideosAdapter(repo).select(user_id=user["id"]) if v.get("has_pose")),
                  key=lambda v: str(v.get("created_at") or ""), reverse=True)
    for v in vids[:3]:
        try:
            result, _ = movement_for_video(v)
            if not result or not result.get("dancers"):
                continue
            music = music_for_video(repo, v)
            t = timing_report(result, music)["dancers"][0] if music else None
            weak = weakest(skill_profile(result, 0, t), 3)
            if weak:
                return weak
        except Exception as e:  # focus is a convenience; never block session creation
            print(f"arena focus skipped ({type(e).__name__})")
    return list(plan.DEFAULT_FOCUS)


@arena_bp.route("/arena")
def page():
    return render_template("arena.html", user=current_user())


@arena_bp.route("/api/arena/sessions", methods=["GET"])
def list_sessions():
    user = current_user()
    return jsonify({"sessions": service.list_sessions(get_repo(), user["id"])})


@arena_bp.route("/api/arena/sessions", methods=["POST"])
def create_session():
    user = current_user()
    data, err = service.validate_session(request.get_json(silent=True) or {})
    if err:
        return jsonify({"error": err}), 400
    repo = get_repo()
    if data["kind"] == "competition":
        data["settings"]["focus_skills"] = _focus_skills(repo, user)
        data["settings"]["plan_done"] = []
    return jsonify(service.create_session(repo, user["id"], data)), 201


@arena_bp.route("/api/arena/sessions/<int:sid>", methods=["GET"])
def get_session(sid):
    user = current_user()
    s = _session(sid, user)
    s["runs"] = service.runs_for(get_repo(), sid)
    return jsonify(s)


@arena_bp.route("/api/arena/sessions/<int:sid>", methods=["PATCH"])
def edit_session(sid):
    user = current_user()
    s = _session(sid, user)
    body = request.get_json(silent=True) or {}
    repo = get_repo()
    cols = {}
    if "title" in body:
        cols["title"] = clean_text(body["title"], 120) or s["title"]
    if "status" in body:
        if body["status"] not in ("active", "done", "archived"):
            return jsonify({"error": "unknown status"}), 400
        cols["status"] = body["status"]
    if cols:
        repo.update(service.T_SESSIONS, sid, cols)
        s = _session(sid, user)
    patch = {}
    if "plan_done" in body:
        if not isinstance(body["plan_done"], list) or not all(isinstance(i, int) for i in body["plan_done"]):
            return jsonify({"error": "plan_done must be a list of week indexes"}), 400
        patch["plan_done"] = sorted(set(i for i in body["plan_done"] if 0 <= i < plan.MAX_WEEKS))
    if body.get("refresh_focus"):
        patch["focus_skills"] = _focus_skills(repo, user)
    if patch:
        s = service.update_settings(repo, s, patch)
    return jsonify(s)


@arena_bp.route("/api/arena/sessions/<int:sid>", methods=["DELETE"])
def delete_session(sid):
    user = current_user()
    _session(sid, user)
    repo = get_repo()
    for r in repo.select(service.T_RUNS, {"session_id": sid}):
        repo.delete(service.T_RUNS, r["id"])
    repo.delete(service.T_SESSIONS, sid)
    return jsonify({"deleted": sid})


@arena_bp.route("/api/arena/sessions/<int:sid>/rounds", methods=["POST"])
def draw_round(sid):
    from core.musicality.service import list_for_user
    user = current_user()
    s = _session(sid, user)
    body = request.get_json(silent=True) or {}
    mode = body.get("mode") or (s.get("settings") or {}).get("mode") or "auto"
    if mode not in service.MODES:
        return jsonify({"error": "mode must be auto, songs or rhythm"}), 400
    seed = body.get("seed")
    seed = int(seed) if isinstance(seed, int) else secrets.randbelow(2**31)
    repo = get_repo()
    runs = service.runs_for(repo, sid)
    if len(runs) >= 50:
        return jsonify({"error": "this session already has 50 rounds"}), 400
    drawn = draw.draw_round(seed, list_for_user(repo, user["id"]), mode=mode, role_pref=s.get("role") or "either",
                            round_no=len(runs) + 1,
                            used_song_ids=[(r.get("song") or {}).get("analysis_id") for r in runs],
                            used_challenges=[(r.get("challenge") or {}).get("key") for r in runs])
    return jsonify(service.add_run(repo, s, user["id"], drawn)), 201


@arena_bp.route("/api/arena/runs/<int:rid>", methods=["PATCH"])
def edit_run(rid):
    user = current_user()
    run = _run(rid, user)
    body = request.get_json(silent=True) or {}
    cols = {}
    if "video_id" in body:
        if body["video_id"] in (None, ""):
            cols["video_id"] = None
        else:
            try:
                vid = int(body["video_id"])
            except (TypeError, ValueError):
                return jsonify({"error": "video_id must be an integer"}), 400
            cols["video_id"] = _own_video(vid, user)["id"]
    if "self_scores" in body:
        cols["self_scores"] = to_jsonb(service.sanitize_self_scores(body["self_scores"]))
    if "notes" in body:
        cols["notes"] = clean_text(body["notes"], 4000)
    if not cols:
        return jsonify({"error": "nothing to change"}), 400
    get_repo().update(service.T_RUNS, run["id"], cols)
    return jsonify(_run(rid, user))


def _pick_dancer(result: dict, role: str | None, requested) -> int:
    n = len(result.get("dancers") or [])
    if isinstance(requested, int) and 0 <= requested < n:
        return requested
    for d in result.get("dancers") or []:
        if role and d.get("role") == role:
            return d["index"]
    return 0


@arena_bp.route("/api/arena/runs/<int:rid>/score", methods=["POST"])
def score_run(rid):
    from core.api.movement import movement_for_video
    from core.insights.profile import skill_profile
    from core.musicality.service import music_for_video
    from core.musicality.timing import timing_report

    user = current_user()
    run = _run(rid, user)
    if not run.get("video_id"):
        return jsonify({"error": "link the video of this run first"}), 400
    video = _own_video(run["video_id"], user)
    result, _ = movement_for_video(video)
    if result is None or not result.get("dancers"):
        return jsonify({"error": "this video needs a pose analysis (Analyze in Studio)"}), 400
    repo = get_repo()
    music = music_for_video(repo, video)
    body = request.get_json(silent=True) or {}
    challenge = run.get("challenge") or {}
    dancer = _pick_dancer(result, challenge.get("role"), body.get("dancer"))
    t = timing_report(result, music)["dancers"][dancer] if music else None
    profile = skill_profile(result, dancer, t)
    selfs = run.get("self_scores") or {}
    rb = rubric.score_run(profile, t, selfs)
    rb["challenge"] = rubric.check_challenge(challenge, result, dancer, t, music, selfs.get("challenge_done"))
    rb["dancer"] = dancer
    rb["video_id"] = video["id"]
    rb["scored_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    repo.update(service.T_RUNS, run["id"], {"rubric": to_jsonb(rb), "total_score": rb["total"]})
    return jsonify(_run(rid, user))


@arena_bp.route("/api/arena/sessions/<int:sid>/summary")
def summary(sid):
    user = current_user()
    _session(sid, user)
    runs = service.runs_for(get_repo(), sid)
    out = rubric.consistency([r.get("rubric") for r in runs])
    out["round_nos"] = [r["round_no"] for r in runs if (r.get("rubric") or {}).get("total") is not None]
    challenges = [(r.get("rubric") or {}).get("challenge", {}).get("status") for r in runs if r.get("rubric")]
    out["challenges"] = {k: challenges.count(k) for k in ("passed", "missed", "self_check", "not_measurable") if k in challenges}
    out["note"] = "Practice estimates. Lower spread means more consistent across rounds."
    return jsonify(out)


@arena_bp.route("/api/arena/sessions/<int:sid>/plan")
def competition_plan(sid):
    from core.knowledge import base as kb
    user = current_user()
    s = _session(sid, user)
    if s.get("kind") != "competition":
        return jsonify({"error": "plans are for competition sessions"}), 400
    settings = s.get("settings") or {}
    focus = settings.get("focus_skills") or list(plan.DEFAULT_FOCUS)
    drills = {k: kb.for_skill(k, ("drill",)) for k in set(focus) | {"musicality", "variety"}}
    drills["random_music"] = [d for d in (kb.get("drill.random_song"), kb.get("drill.break_hits")) if d]
    drills["taper"] = [d for d in (kb.get("drill.random_song"), kb.get("drill.metronome_basic")) if d]
    out = plan.competition_plan(dt.date.today(), s.get("competition_date"), focus, drills,
                                level=s.get("level"), role=s.get("role"), done_weeks=settings.get("plan_done"))
    out["competition_name"] = s.get("competition_name")
    return jsonify(out)
