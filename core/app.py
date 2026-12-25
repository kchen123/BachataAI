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
from core.api.movement import movement_bp
from core.api.testing_lab import testing_bp

# Founder-testing feature modules: (module, blueprint attribute).
FEATURE_BLUEPRINTS = [
    ("core.api.studio", "studio_bp"),
    ("core.api.musicality", "musicality_bp"),
    ("core.api.knowledge", "knowledge_bp"),
    ("core.api.coach", "coach_bp"),
    ("core.api.repertoire", "repertoire_bp"),
    ("core.api.arena", "arena_bp"),
    ("core.api.pulse", "pulse_bp"),
    ("core.api.progress", "progress_bp"),
    ("core.api.academy", "academy_bp"),
]


def _register_features(app):
    import importlib
    for module, attr in FEATURE_BLUEPRINTS:
        app.register_blueprint(getattr(importlib.import_module(module), attr))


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


# Highest migration number approved to run automatically on boot. Later migrations
# (new feature tables) are skipped until a release is approved: raise this number in
# that release, or set PASO_APPLY_MIGRATIONS_THROUGH for a deliberate, approved run.
# This protects production, because the local dev config also points at Cloud SQL.
APPROVED_MIGRATIONS_THROUGH = 29


def _migration_number(path: Path) -> int | None:
    head = path.name.split("_", 1)[0]
    return int(head) if head.isdigit() else None


def migrations_to_run(migrations_dir: Path, approved_through: int | None = None) -> tuple[list[Path], list[Path]]:
    """(to_run, held_back) in filename order."""
    if approved_through is None:
        env = os.environ.get("PASO_APPLY_MIGRATIONS_THROUGH", "")
        approved_through = int(env) if env.isdigit() else APPROVED_MIGRATIONS_THROUGH
    run, held = [], []
    for f in sorted(migrations_dir.glob("*.sql")):
        n = _migration_number(f)
        (held if n is not None and n > approved_through else run).append(f)
    return run, held


def _run_migrations():
    """Auto-create schema and tables on startup (approved migrations only)."""
    from core.adapters.repository import Repository
    migrations_dir = Path(__file__).resolve().parent.parent / "migrations"
    to_run, held = migrations_to_run(migrations_dir)
    if held:
        print(f"Migrations held back pending release approval: {', '.join(f.name for f in held)}")
    with Repository() as repo:
        for sql_file in to_run:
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
    app.register_blueprint(movement_bp)
    app.register_blueprint(testing_bp)
    _register_features(app)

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
