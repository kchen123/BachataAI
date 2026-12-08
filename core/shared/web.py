"""Flask-side helpers shared by feature blueprints (session user, ownership, JSON)."""

from __future__ import annotations

from flask import abort, jsonify, session

from core.adapters.repository import get_repo
from core.adapters.users import UsersAdapter


def current_user() -> dict:
    uid = session.get("user_id")
    user = UsersAdapter(get_repo()).get(uid) if uid else None
    if not user:
        abort(401)
    return user


def is_admin(user: dict) -> bool:
    return user.get("role") == "admin"


def owned_or_404(table: str, row_id: int, user: dict, owner_col: str = "user_id") -> dict:
    """Fetch a row the user owns. Others get 404 (existence is not revealed).
    Admins do not get access to other users' personal feature data through this helper."""
    row = get_repo().get(table, row_id)
    if not row or row.get(owner_col) != user["id"]:
        abort(404)
    return row


def bad_request(msg: str, code: int = 400):
    return jsonify({"error": msg}), code
