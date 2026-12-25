"""FastAPI backend tests that need no database: helpers, login guard, admin guard, CSRF, SPA fallback.

The DB is mocked (local dev points at the production database, so tests never touch it).
"""
import datetime
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend import helpers
from backend.main import create_app
from backend.session import SessionCodec


@pytest.fixture
def client():
    return TestClient(create_app(run_startup=False))


def cookie(user_id=1):
    return {"session": SessionCodec()._serializer.dumps({"logged_in": True, "user_id": user_id, "username": "u"})}


# ── helpers ──────────────────────────────────────────────────────────────────

def test_serialize_converts_dates_and_keeps_the_rest():
    row = {"id": 1, "at": datetime.datetime(2024, 1, 15, 10, 30), "d": datetime.date(2024, 6, 1), "x": None}
    out = helpers.serialize(row)
    assert out["id"] == 1 and out["x"] is None
    assert out["at"].startswith("2024-01-15") and out["d"] == "2024-06-01"
    assert helpers.serialize(None) is None


def test_public_user_strips_passwords():
    user = {"id": 1, "username": "a", "password_hash": "h", "password_plain": "p"}
    assert helpers.public_user(user) == {"id": 1, "username": "a"}


def test_pose_auth_headers_local_is_empty(monkeypatch):
    monkeypatch.setattr(helpers, "POSE_SERVICE_URL", "http://localhost:8080")
    assert helpers.pose_auth_headers() == {}


@patch("google.oauth2.id_token.fetch_id_token", return_value="test-token")
@patch("google.auth.transport.requests.Request")
def test_pose_auth_headers_remote_uses_id_token(_req, _fetch, monkeypatch):
    monkeypatch.setattr(helpers, "POSE_SERVICE_URL", "https://pose.run.app")
    assert helpers.pose_auth_headers() == {"Authorization": "Bearer test-token"}


# ── guards ───────────────────────────────────────────────────────────────────

def test_health_is_public(client):
    assert client.get("/api/health").json() == {"ok": True}


@pytest.mark.parametrize("path", ["/api/library", "/api/videos/list", "/api/app-config", "/api/admin/overview"])
def test_api_needs_login(client, path):
    assert client.get(path).status_code == 401


def test_bad_cookie_is_not_logged_in(client):
    client.cookies.set("session", "forged")
    assert client.get("/api/library").status_code == 401


@patch("backend.deps.get_repo")
@patch("backend.deps.UsersAdapter")
def test_admin_routes_reject_non_admin(ua, _repo, client):
    ua.return_value.get.return_value = {"id": 2, "role": "user"}
    client.cookies.update(cookie(2))
    assert client.get("/api/admin/overview").status_code == 403
    assert client.get("/api/admin/configs").status_code == 403


@patch("backend.routers.admin.get_repo")
@patch("backend.deps.get_repo")
@patch("backend.deps.UsersAdapter")
def test_admin_routes_allow_admin(ua, _deps_repo, admin_repo, client):
    ua.return_value.get.return_value = {"id": 1, "role": "admin"}
    admin_repo.return_value.select.return_value = []
    client.cookies.update(cookie(1))
    r = client.get("/api/admin/configs")
    assert r.status_code == 200 and r.json() == []


@patch("backend.deps.get_repo")
@patch("backend.deps.UsersAdapter")
def test_admin_cannot_delete_self(ua, _repo, client):
    ua.return_value.get.return_value = {"id": 1, "role": "admin"}
    with patch("backend.routers.admin.UsersAdapter") as admin_ua, patch("backend.routers.admin.get_repo"):
        admin_ua.return_value.get.return_value = {"id": 1}
        client.cookies.update(cookie(1))
        r = client.delete("/api/admin/users/1", headers={"Origin": "http://testserver"})
        assert r.status_code == 400
        admin_ua.return_value.delete.assert_not_called()


def test_cross_site_writes_are_blocked(client):
    r = client.post("/api/auth/login", json={"username": "a", "password": "b"},
                    headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


@patch("backend.routers.auth.UsersAdapter")
@patch("backend.routers.auth.get_repo")
def test_login_failure_is_401(_repo, ua, client):
    ua.return_value.verify.return_value = None
    r = client.post("/api/auth/login", json={"username": "a", "password": "wrong"})
    assert r.status_code == 401 and "Invalid" in r.json()["detail"]


def test_me_when_logged_out(client):
    assert client.get("/api/auth/me").json()["logged_in"] is False


# ── ownership ────────────────────────────────────────────────────────────────

@patch("backend.routers.videos.get_repo")
@patch("backend.ownership.get_repo")
@patch("backend.ownership.UsersAdapter")
@patch("backend.ownership.VideosAdapter")
@patch("backend.routers.videos.VideosAdapter")
def test_cannot_touch_another_users_video(va, own_va, own_ua, _own_repo, _repo, client):
    own_ua.return_value.get.return_value = {"id": 1, "role": "user"}
    own_va.return_value.get.return_value = {"id": 9, "user_id": 99}
    client.cookies.update(cookie(1))
    assert client.patch("/api/videos/9", json={"title": "x"}).status_code == 404
    va.return_value.rename.assert_not_called()


# ── SPA ──────────────────────────────────────────────────────────────────────

def test_unknown_api_path_is_json_404(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
