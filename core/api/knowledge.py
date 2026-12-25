"""Knowledge base API (read-only, any logged-in user).

GET /api/knowledge/search?q=&category=&skill=&limit=
GET /api/knowledge/entry/<key>          entry + related drills and errors
GET /api/knowledge/moves                the move taxonomy (Repertoire, Coach, Academy)
"""

from flask import Blueprint, jsonify, request

from core.knowledge import base as kb

knowledge_bp = Blueprint("knowledge", __name__)


@knowledge_bp.route("/api/knowledge/search")
def search():
    cat = request.args.get("category") or None
    if cat and cat not in kb.CATEGORIES:
        return jsonify({"error": "unknown category"}), 400
    limit = max(1, min(request.args.get("limit", 8, type=int), 100))
    res = kb.search(request.args.get("q", ""), category=cat, limit=limit, skill=request.args.get("skill") or None)
    return jsonify({"results": res, "version": kb.version()})


@knowledge_bp.route("/api/knowledge/entry/<path:key>")
def entry(key):
    e = kb.get(key)
    if not e:
        return jsonify({"error": "not found"}), 404
    return jsonify({"entry": e, "related": kb.related(key)})


@knowledge_bp.route("/api/knowledge/moves")
def moves():
    return jsonify({"moves": kb.moves(), "version": kb.version()})
