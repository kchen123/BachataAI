"""Security regression tests for the minimum safeguards (Dec 2026).

Runs fully offline: the database is replaced by an in-memory fake, and storage
signing is patched. No production resources, credentials or network are used.
"""

import itertools
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from werkzeug.security import generate_password_hash, check_password_hash

from core.adapters import repository as repo_mod

ROOT = Path(__file__).resolve().parent.parent
BUCKET_PREFIX = "https://storage.googleapis.com/bachataai-videos/"


# ── In-memory fake of the generic Repository operations ──────────────────────

class FakeDB:
    def __init__(self):
        self.tables: dict[str, dict[int, dict]] = {}
        self._ids = itertools.count(1)

    def t(self, name):
        return self.tables.setdefault(name, {})

    def insert(self, table, **row):
        row.setdefault("id", next(self._ids))
        self.t(table)[row["id"]] = dict(row)
        return dict(row)


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    monkeypatch.setattr(repo_mod.DatabaseAdapter, "get_conn", classmethod(lambda cls: MagicMock()))
    monkeypatch.setattr(repo_mod.DatabaseAdapter, "put_conn", classmethod(lambda cls, c: None))

    def add(self, table, data):
        return fake.insert(table, **data)

    def get(self, table, id):
        r = fake.t(table).get(id)
        return dict(r) if r else None

    def select(self, table, filters=None, order_by=None, limit=None, offset=None):
        rows = []
        for r in fake.t(table).values():
            ok = True
            for k, v in (filters or {}).items():
                if isinstance(v, (list, tuple)):
                    ok = ok and r.get(k) in v
                else:
                    ok = ok and r.get(k) == v
            if ok:
                rows.append(dict(r))
        rows = rows[offset or 0:]
        return rows[:limit] if limit else rows

    def update(self, table, id, data):
        r = fake.t(table).get(id)
        if r is None:
            return None
        r.update(data)
        return dict(r)

    def delete(self, table, id):
        return fake.t(table).pop(id, None) is not None

    def execute(self, sql, params=None, fetch=None):
        return [] if fetch in ("all", "all_dicts") else None

    for name, fn in dict(add=add, get=get, select=select, update=update,
                         delete=delete, execute=execute).items():
        monkeypatch.setattr(repo_mod.Repository, name, fn)
    return fake


SPA_SHELL = "<!doctype html><html><body><div id=\"root\"></div></body></html>"


@pytest.fixture
def app(db, monkeypatch, tmp_path):
    monkeypatch.delenv("K_SERVICE", raising=False)
    import backend.main as main
    from backend.spa import build_router
    from flask_compat import CompatApp
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(SPA_SHELL, encoding="utf-8")
    monkeypatch.setattr(main, "spa_router", lambda: build_router(dist))
    return CompatApp(main.create_app(run_startup=False))


@pytest.fixture
def users(db):
    admin = db.insert("bachata.users", username="boss", role="admin",
                      password_hash=generate_password_hash("x" * 16), password_plain=None)
    alice = db.insert("bachata.users", username="alice", role="user",
                      password_hash=generate_password_hash("y" * 16), password_plain=None)
    bob = db.insert("bachata.users", username="bob", role="user",
                    password_hash=generate_password_hash("z" * 16), password_plain=None)
    return {"admin": admin, "alice": alice, "bob": bob}


@pytest.fixture
def video(db, users):
    return db.insert("bachata.videos", title="practice", user_id=users["alice"]["id"],
                     folder_id=None, filename="abc.mp4", gcs_url=BUCKET_PREFIX + "abc.mp4",
                     thumbnail_url=BUCKET_PREFIX + "thumbs/abc.jpg", has_pose=True, body_focus=None)


def login(client, user):
    with client.session_transaction() as s:
        s["logged_in"] = True
        s["user_id"] = user["id"]
        s["username"] = user["username"]


# ── Session signing key ──────────────────────────────────────────────────────

def _python(code: str, **env) -> subprocess.CompletedProcess:
    """Run code in a fresh interpreter (module-level settings are read at import time)."""
    e = {k: v for k, v in os.environ.items() if k not in ("K_SERVICE", "SECRET_KEY")}
    e.update(env)
    return subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=e,
                          capture_output=True, text=True, timeout=120)


def test_secret_key_comes_from_environment(monkeypatch):
    from core import security
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    assert security.load_secret_key() == "test-only-key"
    assert security.load_secret_key() != "bachata-dev-key"


def test_local_key_is_random_per_process_with_warning(monkeypatch, capsys):
    from core import security
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("K_SERVICE", raising=False)
    a, b = security.load_secret_key(), security.load_secret_key()
    assert a != b and len(a) >= 64 and a != "bachata-dev-key"
    assert "WARNING: SECRET_KEY not set" in capsys.readouterr().out


def test_secret_key_required_in_production(monkeypatch):
    from core import security
    monkeypatch.setenv("K_SERVICE", "bachataai")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        security.load_secret_key()
    # And the server refuses to start at all (import time), not just this helper.
    r = _python("import core.security", K_SERVICE="bachataai")
    assert r.returncode != 0 and "SECRET_KEY" in r.stderr


def test_hardcoded_key_removed_from_source():
    for f in [ROOT / "core" / "security.py", ROOT / "core" / "startup.py", *(ROOT / "backend").rglob("*.py")]:
        assert "bachata-dev-key" not in f.read_text(encoding="utf-8"), f.name


def test_secure_cookie_settings(app, users):
    c = app.test_client()
    r = c.post("/api/auth/login", json={"username": "alice", "password": "y" * 16})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "secure" not in cookie.replace("samesite", "")  # plain http locally


def test_cookie_secure_on_cloud_run(monkeypatch):
    r = _python("import core.security as s; print(s.SESSION_COOKIE_SECURE)", K_SERVICE="bachataai", SECRET_KEY="k")
    assert r.returncode == 0 and r.stdout.strip() == "True", r.stderr
    from starlette.responses import Response
    from backend.session import SessionCodec
    from core import security
    monkeypatch.setattr(security, "SESSION_COOKIE_SECURE", True)
    resp = Response()
    SessionCodec("k").save(resp, {"logged_in": True, "user_id": 1})
    cookie = resp.headers["set-cookie"].lower()
    assert "; secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie


# ── Default admin credentials ────────────────────────────────────────────────

def test_no_default_admin_is_seeded(db, monkeypatch):
    monkeypatch.delenv("PASO_BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    from core.startup import seed_admin
    seed_admin()
    assert db.t("bachata.users") == {}


def test_bootstrap_admin_only_with_explicit_password(db, monkeypatch):
    monkeypatch.setenv("PASO_BOOTSTRAP_ADMIN_PASSWORD", "a-long-bootstrap-pass")
    from core.startup import seed_admin
    seed_admin()
    (admin,) = db.t("bachata.users").values()
    assert admin["role"] == "admin"
    assert check_password_hash(admin["password_hash"], "a-long-bootstrap-pass")
    assert not admin.get("password_plain")


def test_migrations_never_write_plaintext_passwords():
    for f in (ROOT / "migrations").glob("*.sql"):
        sql = f.read_text(encoding="utf-8").lower()
        assert "set password_plain = '" not in sql, f.name
    assert "password_plain = null" in (ROOT / "migrations" / "020_clear_password_plain.sql").read_text().lower()


# ── Privilege escalation ─────────────────────────────────────────────────────

def test_account_update_cannot_change_role(app, db, users):
    c = app.test_client()
    login(c, users["alice"])
    r = c.patch("/api/account", json={"role": "admin", "display_name": "Alice D"})
    assert r.status_code == 200
    stored = db.t("bachata.users")[users["alice"]["id"]]
    assert stored["role"] == "user"
    assert stored["display_name"] == "Alice D"
    assert "password_hash" not in r.get_json()
    assert "password_hash" not in json.dumps(r.get_json())


def test_account_role_only_request_is_rejected(app, db, users):
    c = app.test_client()
    login(c, users["alice"])
    assert c.patch("/api/account", json={"role": "admin"}).status_code == 400
    assert db.t("bachata.users")[users["alice"]["id"]]["role"] == "user"


@pytest.mark.parametrize("method,url", [
    ("get", "/api/admin/jobs"),
    ("delete", "/api/admin/jobs/1"),
    ("post", "/api/admin/jobs/cleanup"),
    ("post", "/api/admin/compute-all-features"),
    ("get", "/api/admin/users"),
    ("post", "/api/admin/users"),
    ("patch", "/api/admin/users/1"),
    ("delete", "/api/admin/users/1"),
    ("get", "/api/admin/configs"),
    ("put", "/api/admin/configs/app_config"),
])
def test_admin_endpoints_reject_non_admin(app, users, method, url):
    c = app.test_client()
    login(c, users["alice"])
    r = getattr(c, method)(url, json={})
    assert r.status_code == 403


def test_admin_pages_give_non_admin_no_data(app, users):
    # Pages are React now: /control and /testing serve only the static app shell; every piece
    # of admin data comes from /api/admin/* (403 above). The shell itself carries no data.
    c = app.test_client()
    login(c, users["alice"])
    for url in ("/control", "/testing"):
        r = c.get(url)
        assert r.status_code == 200 and r.get_data(as_text=True) == SPA_SHELL
    assert c.get("/api/admin/overview").status_code == 403
    assert c.get("/api/poc/progress/abc").status_code == 403


def test_admin_redirect_route_works(app, users):
    # /admin is redirected to /control by the React router (client side); the server serves the shell.
    c = app.test_client()
    login(c, users["admin"])
    assert c.get("/admin").status_code == 200
    routes = (ROOT / "frontend" / "src" / "main.tsx").read_text(encoding="utf-8")
    assert re.search(r'path="/admin"[^>]*Navigate to="/control"', routes)


def test_admin_cannot_create_unknown_role(app, db, users):
    c = app.test_client()
    login(c, users["admin"])
    r = c.post("/api/admin/users", json={"username": "kev", "password": "p" * 16, "role": "superuser"})
    assert r.status_code == 201
    assert r.get_json()["role"] == "user"


# ── Plaintext password exposure ──────────────────────────────────────────────

def test_admin_user_list_hides_credentials(app, users):
    c = app.test_client()
    login(c, users["admin"])
    body = c.get("/api/admin/users").get_json()
    assert len(body) == 3
    for u in body:
        assert "password_hash" not in u and "password_plain" not in u


def test_admin_created_user_has_no_plaintext(app, db, users):
    c = app.test_client()
    login(c, users["admin"])
    r = c.post("/api/admin/users", json={"username": "kev", "password": "p" * 16})
    assert r.status_code == 201
    assert "password_hash" not in r.get_json()
    stored = next(u for u in db.t("bachata.users").values() if u["username"] == "kev")
    assert not stored.get("password_plain")
    assert check_password_hash(stored["password_hash"], "p" * 16)


def test_admin_password_reset_stores_hash_only(app, db, users):
    db.t("bachata.users")[users["bob"]["id"]]["password_plain"] = "legacy"
    c = app.test_client()
    login(c, users["admin"])
    r = c.patch(f"/api/admin/users/{users['bob']['id']}", json={"password": "n" * 16})
    assert r.status_code == 200
    stored = db.t("bachata.users")[users["bob"]["id"]]
    assert stored["password_plain"] is None
    assert check_password_hash(stored["password_hash"], "n" * 16)


def test_control_page_does_not_embed_credentials(app, db, users):
    # The Control page's data (formerly embedded in its HTML) is /api/admin/overview.
    db.t("bachata.users")[users["bob"]["id"]]["password_plain"] = "leaked-legacy-value"
    c = app.test_client()
    login(c, users["admin"])
    for url in ("/api/admin/overview", "/api/admin/users"):
        text = c.get(url).get_data(as_text=True)
        assert "leaked-legacy-value" not in text
        assert '"password_plain":' not in text and '"password_hash":' not in text
        assert "pbkdf2:" not in text and "scrypt:" not in text
    assert "leaked-legacy-value" not in c.get("/control").get_data(as_text=True)


def test_admin_update_rejects_unknown_role(app, db, users):
    c = app.test_client()
    login(c, users["admin"])
    r = c.patch(f"/api/admin/users/{users['bob']['id']}", json={"role": "superuser"})
    assert r.status_code == 400
    assert db.t("bachata.users")[users["bob"]["id"]]["role"] == "user"


# ── Private media access ─────────────────────────────────────────────────────

def test_media_requires_login(app, video):
    with patch("core.adapters.storage.signed_url", return_value="https://signed.example/v") as sign:
        for url in (f"/media/video/{video['id']}", f"/media/thumb/{video['id']}", "/media/anime/abc123"):
            r = app.test_client().get(url)
            assert r.status_code == 401 and "location" not in r.headers
    sign.assert_not_called()


def test_owner_gets_short_lived_signed_redirect(app, users, video):
    c = app.test_client()
    login(c, users["alice"])
    with patch("core.adapters.storage.signed_url", return_value="https://signed.example/v?sig=1") as sign:
        r = c.get(f"/media/video/{video['id']}")
    assert r.status_code == 302
    assert r.headers["Location"] == "https://signed.example/v?sig=1"
    assert r.headers["Cache-Control"].startswith("private")
    sign.assert_called_once_with("abc.mp4")


def test_thumbnail_goes_through_ownership_check(app, users, video):
    c = app.test_client()
    login(c, users["alice"])
    with patch("core.adapters.storage.signed_url", return_value="https://signed.example/t") as sign:
        assert c.get(f"/media/thumb/{video['id']}").status_code == 302
    sign.assert_called_once_with("thumbs/abc.jpg")


def test_other_user_cannot_get_media(app, users, video):
    c = app.test_client()
    login(c, users["bob"])
    with patch("core.adapters.storage.signed_url", return_value="https://signed.example/v") as sign:
        assert c.get(f"/media/video/{video['id']}").status_code == 404
        assert c.get(f"/media/thumb/{video['id']}").status_code == 404
    sign.assert_not_called()


def test_admin_can_get_any_media(app, users, video):
    c = app.test_client()
    login(c, users["admin"])
    with patch("core.adapters.storage.signed_url", return_value="https://signed.example/v"):
        assert c.get(f"/media/video/{video['id']}").status_code == 302


def test_anime_results_admin_only(app, users):
    c = app.test_client()
    login(c, users["alice"])
    assert c.get("/media/anime/abc123").status_code == 404
    login(c, users["admin"])
    with patch("core.adapters.storage.signed_url", return_value="https://signed.example/a") as sign:
        assert c.get("/media/anime/abc123").status_code == 302
    sign.assert_called_once_with("anime/abc123.mp4")
    assert c.get("/media/anime/..%2Fsecret").status_code == 404


def test_studio_pages_and_api_never_expose_storage_urls(app, users, video):
    c = app.test_client()
    login(c, users["alice"])
    listing = c.get("/api/videos/list").get_json()["videos"]
    assert listing[0]["gcs_url"] == f"/media/video/{video['id']}"
    assert listing[0]["thumbnail_url"] == f"/media/thumb/{video['id']}"
    # The Studio page's data (formerly rendered into its HTML) comes from these endpoints.
    for url in ("/api/library", f"/api/videos/{video['id']}", "/studio"):
        assert "storage.googleapis.com" not in c.get(url).get_data(as_text=True), url
    assert f"/media/video/{video['id']}" in c.get("/api/library").get_data(as_text=True)
    renamed = c.patch(f"/api/videos/{video['id']}", json={"title": "new"}).get_data(as_text=True)
    assert "storage.googleapis.com" not in renamed


def test_control_analysed_videos_use_authorised_urls(app, users, video):
    c = app.test_client()
    login(c, users["admin"])
    r = c.get("/api/admin/overview")
    assert BUCKET_PREFIX not in r.get_data(as_text=True)
    (v,) = r.get_json()["analyzed_videos"]
    assert v["gcs_url"] == f"/media/video/{video['id']}"
    assert v["thumbnail_url"] == f"/media/thumb/{video['id']}"


def test_thumbnail_endpoint_returns_authorised_url(app, db, users, video, monkeypatch):
    import backend.routers.videos as videos
    monkeypatch.setattr(videos, "generate_thumbnail", lambda url: BUCKET_PREFIX + "thumbs/new.jpg")
    c = app.test_client()
    login(c, users["alice"])
    r = c.post(f"/api/videos/{video['id']}/thumbnail")
    assert r.status_code == 200
    assert r.get_json() == {"thumbnail_url": f"/media/thumb/{video['id']}"}
    assert db.t("bachata.videos")[video["id"]]["thumbnail_url"] == BUCKET_PREFIX + "thumbs/new.jpg"


def test_anime_progress_never_returns_storage_url(app, users, monkeypatch):
    import backend.routers.poc as poc
    blob = MagicMock()
    blob.exists.return_value = True
    blob.download_as_text.return_value = json.dumps(
        {"status": "done", "percent": 100, "result_url": BUCKET_PREFIX + "anime/abc123.mp4"})
    gcs = MagicMock()
    gcs.bucket.return_value.blob.return_value = blob
    monkeypatch.setattr(poc, "_gcs", lambda: gcs)
    c = app.test_client()
    login(c, users["admin"])
    body = c.get("/api/poc/progress/abc123").get_json()
    assert body["result_url"] == "/media/anime/abc123" and body["status"] == "done"


@pytest.mark.parametrize("filename", ["evil.exe", "clip.html", "noext"])
def test_upload_rejects_non_video_types(app, users, filename):
    c = app.test_client()
    login(c, users["alice"])
    with patch("google.auth.default", side_effect=AssertionError("must reject before contacting storage")):
        r = c.post("/api/videos/upload-url", json={"filename": filename})
    assert r.status_code == 400 and "Unsupported format" in r.get_json()["error"]


def test_pose_data_requires_login(app, video):
    assert app.test_client().get(f"/api/videos/{video['id']}/pose-data").status_code == 401


def test_storage_url_parsing():
    from core.adapters.storage import blob_name_from_url
    assert blob_name_from_url(BUCKET_PREFIX + "thumbs/a.jpg") == "thumbs/a.jpg"
    assert blob_name_from_url("https://evil.example/bachataai-videos/a") is None
    assert blob_name_from_url(BUCKET_PREFIX) is None
    assert blob_name_from_url(None) is None


def test_signed_url_failure_returns_none_and_is_not_cached(monkeypatch):
    from core.adapters import storage
    monkeypatch.setattr(storage, "_sign", MagicMock(side_effect=RuntimeError("no signer")))
    assert storage.signed_url("x.mp4") is None
    monkeypatch.setattr(storage, "_sign", MagicMock(return_value="https://signed/x"))
    assert storage.signed_url("x.mp4") == "https://signed/x"
    storage.forget_signed("x.mp4")
