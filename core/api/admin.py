"""Admin dashboard routes – admin only."""

import json
import requests
from flask import Blueprint, render_template, jsonify, request, redirect, session
from core.adapters.repository import get_repo
from core.adapters.users import UsersAdapter
from core.adapters.videos import VideosAdapter
from core.adapters.analyses import AnalysesAdapter
from core.adapters.tiers import TiersAdapter, UserTiersAdapter
from core.adapters.storage import BUCKET_NAME, _get_client as _gcs
from core.api._helpers import serialize, require_admin, pose_auth_headers, POSE_SERVICE_URL, \
    public_user, SENSITIVE_USER_FIELDS
from core.api.media import media_view

admin_bp = Blueprint("admin", __name__)


# ── Page route ───────────────────────────────────────────────────────────────

@admin_bp.route("/control")
def control():
    denied = require_admin()
    if denied:
        return denied

    repo = get_repo()
    users = UsersAdapter(repo).select()
    videos = VideosAdapter(repo).select()
    analyses = AnalysesAdapter(repo).select()
    tiers = TiersAdapter(repo).select()
    ut_adapter = UserTiersAdapter(repo)
    tier_map = {t["id"]: t["name"] for t in tiers}

    for u in users:
        ut = ut_adapter.get_by_user(u["id"])
        u["tier_id"] = ut["tier_id"] if ut else None
        u["tier_name"] = tier_map.get(ut["tier_id"]) if ut else None
        u["video_count"] = sum(1 for v in videos if v["user_id"] == u["id"])
        u["analysis_count"] = sum(1 for a in analyses if a.get("video_id") and
                                  any(v["id"] == a["video_id"] and v["user_id"] == u["id"] for v in videos))

    stats = {
        "users": len(users),
        "videos": len(videos),
        "analyses_done": sum(1 for a in analyses if a.get("status") == "done"),
        "analyses_running": sum(1 for a in analyses if a.get("status") == "running"),
        "analyses_error": sum(1 for a in analyses if a.get("status") == "error"),
    }

    for u in users:
        for f in SENSITIVE_USER_FIELDS:
            u.pop(f, None)

    users_json = [public_user(u) for u in users]
    tiers_json = [serialize(t) for t in tiers]

    # Videos with pose data for analysis tab
    analyzed_videos = [serialize(media_view(v)) for v in videos if v.get("has_pose")]

    return render_template("control.html", users=users, users_json=users_json,
                           stats=stats, tiers=tiers, tiers_json=tiers_json,
                           analyzed_videos_json=analyzed_videos)


@admin_bp.route("/testing")
def testing():
    denied = require_admin()
    if denied:
        return denied
    return render_template("testing.html")


@admin_bp.route("/admin")
def admin_redirect():
    return redirect("/control")


# ── API routes ───────────────────────────────────────────────────────────────

@admin_bp.route("/api/admin/users", methods=["GET"])
def list_users():
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    repo = get_repo()
    users = UsersAdapter(repo).select()
    return jsonify([public_user(u) for u in users])


@admin_bp.route("/api/admin/users", methods=["POST"])
def create_user():
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    data = request.json
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()
    if not username or not password:
        return jsonify({"error": "username and password required"}), 400
    repo = get_repo()
    users = UsersAdapter(repo)
    if users.get_by_username(username):
        return jsonify({"error": "username already exists"}), 409
    user = users.create(
        username=username,
        password=password,
        display_name=data.get("display_name") or username,
        email=data.get("email"),
        role=data.get("role", "user") if data.get("role") in ("admin", "user") else "user",
    )
    # Tier assignment
    if data.get("tier_id"):
        UserTiersAdapter(repo).add(user_id=user["id"], tier_id=data["tier_id"])
    return jsonify(public_user(user)), 201


@admin_bp.route("/api/admin/users/<int:user_id>", methods=["PATCH"])
def update_user(user_id):
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403

    data = request.json
    repo = get_repo()
    users = UsersAdapter(repo)
    user = users.get(user_id)
    if not user:
        return jsonify({"error": "not found"}), 404

    # Allowed profile fields
    profile = {}
    for key in ("username", "display_name", "email", "role"):
        if key in data:
            profile[key] = data[key]
    if "role" in profile and profile["role"] not in ("admin", "user"):
        return jsonify({"error": "invalid role"}), 400
    if profile:
        users.update_profile(user_id, profile)

    # Password reset
    if data.get("password"):
        users.set_password(user_id, data["password"])

    # Tier assignment
    if "tier_id" in data:
        ut_adapter = UserTiersAdapter(repo)
        existing = ut_adapter.get_by_user(user_id)
        tier_id = data["tier_id"]
        if tier_id:
            if existing:
                ut_adapter.update(existing["id"], tier_id=tier_id)
            else:
                ut_adapter.add(user_id=user_id, tier_id=tier_id)
        elif existing:
            ut_adapter.delete(existing["id"])

    updated = users.get(user_id)
    return jsonify(public_user(updated))


@admin_bp.route("/api/admin/users/<int:user_id>", methods=["DELETE"])
def delete_user(user_id):
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    repo = get_repo()
    users = UsersAdapter(repo)
    user = users.get(user_id)
    if not user:
        return jsonify({"error": "not found"}), 404
    # Prevent self-delete
    if user_id == session.get("user_id"):
        return jsonify({"error": "cannot delete yourself"}), 400
    users.delete(user_id)
    return "", 204


# ── Tier API routes ──────────────────────────────────────────────────────────

@admin_bp.route("/api/admin/tiers", methods=["POST"])
def create_tier():
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    data = request.json
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name required"}), 400
    repo = get_repo()
    tier = TiersAdapter(repo).add(
        name=name,
        month_rev=data.get("month_rev", 0),
        year_rev=data.get("year_rev", 0),
    )
    return jsonify(serialize(tier)), 201


@admin_bp.route("/api/admin/tiers/<int:tier_id>", methods=["PATCH"])
def update_tier(tier_id):
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    data = request.json
    repo = get_repo()
    ta = TiersAdapter(repo)
    tier = ta.get(tier_id)
    if not tier:
        return jsonify({"error": "not found"}), 404
    fields = {}
    for key in ("name", "month_rev", "year_rev"):
        if key in data:
            fields[key] = data[key]
    if fields:
        ta.update(tier_id, **fields)
    updated = ta.get(tier_id)
    return jsonify(serialize(updated))


@admin_bp.route("/api/admin/tiers/<int:tier_id>", methods=["DELETE"])
def delete_tier(tier_id):
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    repo = get_repo()
    TiersAdapter(repo).delete(tier_id)
    return "", 204


# ── Global Configs API (DB-backed) ─────────────────────────────────────────

CONFIGS_TABLE = "bachata.global_configs"


@admin_bp.route("/api/admin/configs", methods=["GET"])
def list_configs():
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    repo = get_repo()
    rows = repo.select(CONFIGS_TABLE, order_by="key")
    result = []
    for r in rows:
        val = r["value"]
        if isinstance(val, str):
            val = json.loads(val)
        result.append({
            "key": r["key"],
            "value": val,
            "updated_at": str(r["updated_at"]) if r.get("updated_at") else None,
        })
    return jsonify(result)


@admin_bp.route("/api/admin/configs/<key>", methods=["GET"])
def get_config(key):
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    repo = get_repo()
    rows = repo.select(CONFIGS_TABLE, key=key)
    if not rows:
        return jsonify({"error": "not found"}), 404
    val = rows[0]["value"]
    if isinstance(val, str):
        val = json.loads(val)
    return jsonify(val)


@admin_bp.route("/api/admin/configs/<key>", methods=["PUT"])
def save_config(key):
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    data = request.json
    if data is None:
        return jsonify({"error": "empty body"}), 400
    repo = get_repo()
    cur = repo.conn.cursor()
    cur.execute("""
        INSERT INTO bachata.global_configs (key, value, updated_at)
        VALUES (%s, %s, NOW())
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
    """, (key, json.dumps(data)))
    repo.conn.commit()

    # If pose_config changed, also sync to GCS and hot-reload GPU
    if key == "pose_config":
        try:
            blob = _gcs().bucket(BUCKET_NAME).blob("config/pose_config.json")
            blob.upload_from_string(json.dumps(data, indent=2), content_type="application/json")
            requests.post(
                f"{POSE_SERVICE_URL}/reload-config",
                headers=pose_auth_headers(),
                timeout=10,
            )
        except Exception:
            pass

    return jsonify({"status": "saved"})


@admin_bp.route("/api/admin/configs/<key>", methods=["DELETE"])
def delete_config(key):
    denied = require_admin()
    if denied:
        return jsonify({"error": "forbidden"}), 403
    repo = get_repo()
    cur = repo.conn.cursor()
    cur.execute("DELETE FROM bachata.global_configs WHERE key = %s", (key,))
    repo.conn.commit()
    return "", 204


# Legacy endpoints — redirect to new config API
@admin_bp.route("/api/admin/pose-config", methods=["GET"])
def get_pose_config():
    return get_config("pose_config")

@admin_bp.route("/api/admin/pose-config", methods=["PUT"])
def save_pose_config():
    return save_config("pose_config")

@admin_bp.route("/api/admin/app-config", methods=["GET"])
def get_app_config():
    return get_config("app_config")

@admin_bp.route("/api/admin/app-config", methods=["PUT"])
def save_app_config():
    return save_config("app_config")
