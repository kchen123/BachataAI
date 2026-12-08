"""Flask application factory."""

import os
import sys
import secrets
from datetime import timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flask import Flask, g, session, request, redirect, url_for, jsonify
from flask_cors import CORS
from core.adapters.repository import get_repo
from core.api.auth import auth_bp
from core.api.videos import videos_bp
from core.api.analysis import analysis_bp
from core.api.poc import poc_bp
from core.api.admin import admin_bp
from core.api.media import media_bp


def _on_cloud_run() -> bool:
    return bool(os.environ.get("K_SERVICE"))


def _load_secret_key() -> str:
    """Session signing key. Required in production (from Secret Manager via env).

    Locally, falls back to a random per-process key (sessions reset on restart).
    """
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    if _on_cloud_run():
        raise RuntimeError("SECRET_KEY must be set in production (mount it from Secret Manager).")
    print("WARNING: SECRET_KEY not set; using a random development key.")
    return secrets.token_urlsafe(64)


def _run_migrations():
    """Auto-create schema and tables on startup."""
    from core.adapters.repository import Repository
    migrations_dir = Path(__file__).resolve().parent.parent / "migrations"
    with Repository() as repo:
        for sql_file in sorted(migrations_dir.glob("*.sql")):
            try:
                repo.execute(sql_file.read_text())
            except Exception as e:
                print(f"Migration {sql_file.name}: {e}")
    print("DB migrations complete.")


def _seed_admin():
    """Bootstrap an admin only when explicitly requested, plus starter folders.

    No default credentials: an admin is created only if none exists AND
    PASO_BOOTSTRAP_ADMIN_PASSWORD is set (e.g. for a fresh local database).
    """
    from core.adapters.repository import Repository
    from core.adapters.users import UsersAdapter
    from core.adapters.folders import FoldersAdapter
    with Repository() as repo:
        users = UsersAdapter(repo)
        user = users.get_by_username("admin")
        if not user:
            bootstrap_pw = os.environ.get("PASO_BOOTSTRAP_ADMIN_PASSWORD")
            if not bootstrap_pw:
                return
            user = users.create("admin", bootstrap_pw, display_name="Admin", role="admin")
            print("Bootstrapped admin user from PASO_BOOTSTRAP_ADMIN_PASSWORD.")

        fa = FoldersAdapter(repo)
        existing = fa.list_root(user["id"])
        if not existing:
            for name in ["Musicality", "Isolation", "Footwork", "Sensual", "Basics", "Turns"]:
                fa.create(name, user["id"])
            print("Seeded default folders.")


def create_app(init_db: bool = True):
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = _load_secret_key()
    app.config.update(
        MAX_CONTENT_LENGTH=2 * 1024 * 1024 * 1024,  # 2GB
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=_on_cloud_run(),
        PERMANENT_SESSION_LIFETIME=timedelta(days=14),
    )
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    if init_db:
        _run_migrations()
        _seed_admin()

    app.register_blueprint(auth_bp)
    app.register_blueprint(videos_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(poc_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(media_bp)

    @app.context_processor
    def inject_user_tier():
        if session.get("logged_in") and session.get("user_id"):
            from core.adapters.users import UsersAdapter
            from core.adapters.tiers import UserTiersAdapter, TiersAdapter
            repo = get_repo()
            user = UsersAdapter(repo).get(session["user_id"])
            if user:
                ut = UserTiersAdapter(repo).get_by_user(user["id"])
                tier_name = None
                if ut:
                    tier = TiersAdapter(repo).get(ut["tier_id"])
                    tier_name = tier["name"] if tier else None
                return {"is_admin": user.get("role") == "admin", "user_tier": tier_name, "user": user}
        return {"is_admin": False, "user_tier": None, "user": None}

    @app.before_request
    def require_login():
        allowed = ("auth.login", "auth.logout",
                   "videos.home",
                   "static")
        if request.endpoint and request.endpoint in allowed:
            return

        # Session auth (web)
        if session.get("logged_in"):
            return

        # Unauthenticated
        if request.path.startswith("/api/"):
            return jsonify({"error": "unauthorized"}), 401
        return redirect(url_for("auth.login", next=request.path))

    @app.teardown_appcontext
    def close_request_repo(exc):
        repo = g.pop("repo", None)
        if repo is not None:
            repo.close()

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(debug=True, host="0.0.0.0", port=5002)
