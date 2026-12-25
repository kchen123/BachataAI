"""Security regression tests for the minimum safeguards (Dec 2026).

Runs fully offline: the database is replaced by an in-memory fake, and storage
signing is patched. No production resources, credentials or network are used.
"""

import itertools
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


@pytest.fixture
def app(db, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    from core.app import create_app
    a = create_app(init_db=False)
    a.config["TESTING"] = True
    return a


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

def test_secret_key_comes_from_environment(app):
    assert app.secret_key == "test-only-key"
    assert app.secret_key != "bachata-dev-key"


def test_secret_key_required_in_production(db, monkeypatch):
    monkeypatch.setenv("K_SERVICE", "bachataai")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    from core.app import create_app
    with pytest.raises(RuntimeError):
        create_app(init_db=False)


def test_hardcoded_key_removed_from_source():
    assert "bachata-dev-key" not in (ROOT / "core" / "app.py").read_text(encoding="utf-8")


def test_secure_cookie_settings(app):
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_cookie_secure_on_cloud_run(db, monkeypatch):
    monkeypatch.setenv("K_SERVICE", "bachataai")
    monkeypatch.setenv("SECRET_KEY", "k")
    from core.app import create_app
    assert create_app(init_db=False).config["SESSION_COOKIE_SECURE"] is True


# ── Default admin credentials ────────────────────────────────────────────────

def test_no_default_admin_is_seeded(db, monkeypatch):
    monkeypatch.delenv("PASO_BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    from core.app import _seed_admin
    _seed_admin()
    assert db.t("bachata.users") == {}


def test_bootstrap_admin_only_with_explicit_password(db, monkeypatch):
    monkeypatch.setenv("PASO_BOOTSTRAP_ADMIN_PASSWORD", "a-long-bootstrap-pass")
    from core.app import _seed_admin
    _seed_admin()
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


def test_admin_pages_redirect_non_admin(app, users):
    c = app.test_client()
    login(c, users["alice"])
    existing = {r.rule for r in app.url_map.iter_rules()}
    for url in [u for u in ("/control", "/testing") if u in existing]:
        r = c.get(url)
        assert r.status_code == 302 and r.headers["Location"].endswith("/studio")


def test_admin_redirect_route_works(app, users):
    c = app.test_client()
    login(c, users["admin"])
    r = c.get("/admin")
    assert r.status_code == 302 and r.headers["Location"].endswith("/control")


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
    db.t("bachata.users")[users["bob"]["id"]]["password_plain"] = "leaked-legacy-value"
    c = app.test_client()
    login(c, users["admin"])
    html = c.get("/control").get_data(as_text=True)
    assert "leaked-legacy-value" not in html
    # The template's JS still references the (now absent) field name; no data key may be embedded.
    assert '"password_plain":' not in html and '"password_hash":' not in html
    assert "pbkdf2:" not in html and "scrypt:" not in html


# ── Private media access ─────────────────────────────────────────────────────

def test_media_requires_login(app, video):
    r = app.test_client().get(f"/media/video/{video['id']}")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_owner_gets_short_lived_signed_redirect(app, users, video):
    c = app.test_client()
    login(c, users["alice"])
    with patch("core.api.media.signed_url", return_value="https://signed.example/v?sig=1") as sign:
        r = c.get(f"/media/video/{video['id']}")
    assert r.status_code == 302
    assert r.headers["Location"] == "https://signed.example/v?sig=1"
    assert r.headers["Cache-Control"].startswith("private")
    sign.assert_called_once_with("abc.mp4")


def test_thumbnail_goes_through_ownership_check(app, users, video):
    c = app.test_client()
    login(c, users["alice"])
    with patch("core.api.media.signed_url", return_value="https://signed.example/t") as sign:
        assert c.get(f"/media/thumb/{video['id']}").status_code == 302
    sign.assert_called_once_with("thumbs/abc.jpg")


def test_other_user_cannot_get_media(app, users, video):
    c = app.test_client()
    login(c, users["bob"])
    with patch("core.api.media.signed_url", return_value="https://signed.example/v") as sign:
        assert c.get(f"/media/video/{video['id']}").status_code == 404
        assert c.get(f"/media/thumb/{video['id']}").status_code == 404
    sign.assert_not_called()


def test_admin_can_get_any_media(app, users, video):
    c = app.test_client()
    login(c, users["admin"])
    with patch("core.api.media.signed_url", return_value="https://signed.example/v"):
        assert c.get(f"/media/video/{video['id']}").status_code == 302


def test_anime_results_admin_only(app, users):
    c = app.test_client()
    login(c, users["alice"])
    assert c.get("/media/anime/abc123").status_code == 404
    login(c, users["admin"])
    with patch("core.api.media.signed_url", return_value="https://signed.example/a") as sign:
        assert c.get("/media/anime/abc123").status_code == 302
    sign.assert_called_once_with("anime/abc123.mp4")
    assert c.get("/media/anime/..%2Fsecret").status_code == 404


def test_studio_pages_and_api_never_expose_storage_urls(app, users, video):
    c = app.test_client()
    login(c, users["alice"])
    listing = c.get("/api/videos/list").get_json()["videos"]
    assert listing[0]["gcs_url"] == f"/media/video/{video['id']}"
    assert listing[0]["thumbnail_url"] == f"/media/thumb/{video['id']}"
    html = c.get("/studio").get_data(as_text=True)
    assert "storage.googleapis.com" not in html
    assert f"/media/video/{video['id']}" in html


def test_control_analysed_videos_use_authorised_urls(app, users, video):
    c = app.test_client()
    login(c, users["admin"])
    html = c.get("/control").get_data(as_text=True)
    assert BUCKET_PREFIX not in html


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
