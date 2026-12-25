"""PASO Pulse API.

GET    /pulse                               page
GET    /api/pulse/items?kind=&tag=&q=&upcoming=1&saved=1
POST   /api/pulse/items/<id>/save           save for later
DELETE /api/pulse/items/<id>/save
GET    /api/pulse/scene                     tempo/sections summary of the user's analysed songs
GET    /api/pulse/digest?polish=1           weekly digest (deterministic; optional LLM polish)
GET    /api/admin/pulse/items               admin: all items incl. drafts/archived
POST   /api/admin/pulse/items               admin: create
PATCH  /api/admin/pulse/items/<id>          admin: edit
DELETE /api/admin/pulse/items/<id>          admin: delete
POST   /api/admin/pulse/seed-tips           admin: add evergreen tips from PASO's own knowledge base (labelled)
"""

import datetime as dt

from flask import Blueprint, abort, jsonify, render_template, request

from core.adapters.repository import get_repo
from core.api._helpers import require_admin
from core.pulse import feed
from core.pulse import service as svc
from core.shared.web import current_user, is_admin

pulse_bp = Blueprint("pulse", __name__)


def _today():
    return dt.date.today()


def _forbidden():
    return jsonify({"error": "forbidden"}), 403


def _scene(repo, user_id):
    from core.musicality.service import list_for_user
    return feed.scene(list_for_user(repo, user_id))


@pulse_bp.route("/pulse")
def page():
    user = current_user()
    return render_template("pulse.html", user=user, is_admin=is_admin(user), kinds=feed.KINDS)


@pulse_bp.route("/api/pulse/items")
def items():
    user = current_user()
    repo = get_repo()
    a = request.args
    kind = a.get("kind") if a.get("kind") in feed.KINDS else None
    published = svc.all_items(repo)
    saved = svc.saved_ids(repo, user["id"])
    rows = feed.filter_items(published, kind=kind, tag=a.get("tag") or None, q=(a.get("q") or "")[:100],
                             upcoming=a.get("upcoming") == "1", saved_ids=saved if a.get("saved") == "1" else None,
                             today=_today())
    rng = _scene(repo, user["id"]).get("practice_range")
    out = [{**r, "saved": r["id"] in saved, "in_practice_range": feed.in_range(r, rng)} for r in rows[:300]]
    return jsonify({"items": out, "tags": feed.tag_counts(published), "practice_range": rng})


def _published_or_404(item_id):
    it = svc.get_item(get_repo(), item_id)
    if not it or it.get("status") != "published":
        abort(404)
    return it


@pulse_bp.route("/api/pulse/items/<int:item_id>/save", methods=["POST"])
def save(item_id):
    user = current_user()
    _published_or_404(item_id)
    svc.save(get_repo(), user["id"], item_id)
    return jsonify({"id": item_id, "saved": True})


@pulse_bp.route("/api/pulse/items/<int:item_id>/save", methods=["DELETE"])
def unsave(item_id):
    user = current_user()
    svc.unsave(get_repo(), user["id"], item_id)
    return jsonify({"id": item_id, "saved": False})


@pulse_bp.route("/api/pulse/scene")
def scene():
    user = current_user()
    return jsonify(_scene(get_repo(), user["id"]))


@pulse_bp.route("/api/pulse/digest")
def digest():
    user = current_user()
    repo = get_repo()
    gw = None
    if request.args.get("polish") == "1":
        from core.llm.gateway import db_usage_sink, get_gateway
        gw = get_gateway(db_usage_sink(repo))
    return jsonify(svc.digest_for(repo, user["id"], _today(), gw))


# ── Admin ────────────────────────────────────────────────────────────────────

@pulse_bp.route("/api/admin/pulse/items", methods=["GET"])
def admin_list():
    if require_admin() is not None:
        return _forbidden()
    rows = svc.all_items(get_repo(), include_unpublished=True)
    return jsonify({"items": sorted(rows, key=lambda r: r["id"], reverse=True)})


@pulse_bp.route("/api/admin/pulse/items", methods=["POST"])
def admin_create():
    if require_admin() is not None:
        return _forbidden()
    user = current_user()
    data, err = feed.validate_item(request.get_json(silent=True) or {})
    if err:
        return jsonify({"error": err}), 400
    return jsonify(svc.create_item(get_repo(), data, user["id"])), 201


@pulse_bp.route("/api/admin/pulse/items/<int:item_id>", methods=["PATCH"])
def admin_update(item_id):
    if require_admin() is not None:
        return _forbidden()
    repo = get_repo()
    cur = svc.get_item(repo, item_id)
    if not cur:
        abort(404)
    body = request.get_json(silent=True) or {}
    data, err = feed.validate_item(body, partial=True)
    if err:
        return jsonify({"error": err}), 400
    if data.get("kind", cur["kind"]) == "event" and not data.get("event_date", cur.get("event_date")):
        return jsonify({"error": "events need an event_date"}), 400
    if not data:
        return jsonify(cur)
    return jsonify(svc.update_item(repo, item_id, data))


@pulse_bp.route("/api/admin/pulse/items/<int:item_id>", methods=["DELETE"])
def admin_delete(item_id):
    if require_admin() is not None:
        return _forbidden()
    repo = get_repo()
    if not svc.get_item(repo, item_id):
        abort(404)
    for s in repo.select(svc.T_SAVES, {"item_id": item_id}):
        repo.delete(svc.T_SAVES, s["id"])
    repo.delete(svc.T_ITEMS, item_id)
    return jsonify({"deleted": item_id})


@pulse_bp.route("/api/admin/pulse/seed-tips", methods=["POST"])
def admin_seed_tips():
    if require_admin() is not None:
        return _forbidden()
    from core.knowledge import base
    repo = get_repo()
    user = current_user()
    entries = base.all_entries("musicality") + base.all_entries("technique")
    new = feed.starter_tips(entries, svc.all_items(repo, include_unpublished=True))
    for d in new:
        svc.create_item(repo, d, user["id"])
    return jsonify({"added": len(new)})
