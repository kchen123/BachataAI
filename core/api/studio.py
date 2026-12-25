"""Studio (professional player) API.

GET    /api/studio/library                 all of the user's videos (id, title, pose) for pickers
GET    /api/studio/videos/<id>             one owned video (authorised media URLs) for deep links
GET    /api/videos/<id>/markers            timeline markers and notes (owner/admin)
POST   /api/videos/<id>/markers            add a marker  {t_sec, t_end_sec?, kind?, label?, note?}
PATCH  /api/markers/<id>                   edit (marker owner only)
DELETE /api/markers/<id>                   delete (marker owner only)
GET    /studio/compare?a=<id>&b=<id>       side-by-side / overlay comparison page
"""

from flask import Blueprint, abort, jsonify, render_template, request

from core.adapters.repository import get_repo
from core.adapters.videos import VideosAdapter
from core.api._helpers import serialize
from core.api.media import _owned_video_or_404, media_view
from core.shared.web import current_user, owned_or_404
from core.studio import markers as mk

studio_bp = Blueprint("studio", __name__)
T_MARKERS = "bachata.studio_markers"


def _video_card(v: dict) -> dict:
    mv = media_view(v)
    return {"id": v["id"], "title": v.get("title"), "folder_id": v.get("folder_id"),
            "has_pose": bool(v.get("has_pose")), "duration_sec": v.get("duration_sec"),
            "url": mv.get("gcs_url"), "thumbnail_url": mv.get("thumbnail_url"),
            "created_at": serialize({"c": v.get("created_at")})["c"]}


@studio_bp.route("/api/studio/library")
def library():
    user = current_user()
    rows = VideosAdapter(get_repo()).select(user_id=user["id"])
    rows.sort(key=lambda v: str(v.get("created_at") or ""), reverse=True)
    if request.args.get("pose") == "1":
        rows = [v for v in rows if v.get("has_pose")]
    return jsonify({"videos": [_video_card(v) for v in rows]})


@studio_bp.route("/api/studio/videos/<int:video_id>")
def one_video(video_id):
    return jsonify(_video_card(_owned_video_or_404(video_id)))


@studio_bp.route("/api/videos/<int:video_id>/markers", methods=["GET"])
def list_markers(video_id):
    _owned_video_or_404(video_id)
    rows = get_repo().select(T_MARKERS, {"video_id": video_id})
    return jsonify({"markers": [mk.to_public(r) for r in mk.sort_markers(rows)]})


@studio_bp.route("/api/videos/<int:video_id>/markers", methods=["POST"])
def add_marker(video_id):
    video = _owned_video_or_404(video_id)
    user = current_user()
    if video["user_id"] != user["id"]:
        abort(404)  # admins may view, but markers belong to the video's owner
    data, err = mk.validate(request.get_json(silent=True) or {})
    if err:
        return jsonify({"error": err}), 400
    repo = get_repo()
    if len(repo.select(T_MARKERS, {"video_id": video_id})) >= mk.MAX_PER_VIDEO:
        return jsonify({"error": "too many markers on this video"}), 400
    row = repo.add(T_MARKERS, {**data, "video_id": video_id, "user_id": user["id"]})
    return jsonify(mk.to_public(row)), 201


@studio_bp.route("/api/markers/<int:marker_id>", methods=["PATCH"])
def edit_marker(marker_id):
    user = current_user()
    owned_or_404(T_MARKERS, marker_id, user)
    data, err = mk.validate(request.get_json(silent=True) or {}, partial=True)
    if err:
        return jsonify({"error": err}), 400
    return jsonify(mk.to_public(get_repo().update(T_MARKERS, marker_id, data)))


@studio_bp.route("/api/markers/<int:marker_id>", methods=["DELETE"])
def delete_marker(marker_id):
    user = current_user()
    owned_or_404(T_MARKERS, marker_id, user)
    get_repo().delete(T_MARKERS, marker_id)
    return jsonify({"deleted": marker_id})


@studio_bp.route("/studio/compare")
def compare_page():
    user = current_user()
    ids = []
    for key in ("a", "b"):
        raw = request.args.get(key, type=int)
        ids.append(_video_card(_owned_video_or_404(raw)) if raw else None)
    return render_template("studio_compare.html", a=ids[0], b=ids[1], user=user)


@studio_bp.route("/api/studio/compare-metrics")
def compare_metrics():
    """DTW-aligned movement comparison of two of the user's analysed videos (e.g. instructor
    reference vs your attempt). Uses stored pose only; image-plane measurements."""
    from core.api.movement import movement_for_video
    from core.movement.integration import compare_dancers

    current_user()
    va = _owned_video_or_404(request.args.get("a", type=int) or 0)
    vb = _owned_video_or_404(request.args.get("b", type=int) or 0)
    ra, _ = movement_for_video(va)
    rb, _ = movement_for_video(vb)
    if ra is None or rb is None:
        return jsonify({"error": "both videos need a finished pose analysis (Analyze in Studio)"}), 400
    da = max(0, min(request.args.get("dancer_a", 0, type=int), len(ra["dancers"]) - 1))
    db_ = max(0, min(request.args.get("dancer_b", 0, type=int), len(rb["dancers"]) - 1))
    out = compare_dancers(ra, rb, da, db_)
    out.update({
        "a": {"video_id": va["id"], "dancer": da, "dancers": len(ra["dancers"]),
              "reliability": ra["dancers"][da]["quality"]["reliability"] if ra["dancers"] else None,
              "summary": ra["dancers"][da].get("summary", {}) if ra["dancers"] else {}},
        "b": {"video_id": vb["id"], "dancer": db_, "dancers": len(rb["dancers"]),
              "reliability": rb["dancers"][db_]["quality"]["reliability"] if rb["dancers"] else None,
              "summary": rb["dancers"][db_].get("summary", {}) if rb["dancers"] else {}},
    })
    return jsonify(out)
