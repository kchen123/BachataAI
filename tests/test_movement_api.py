"""Movement API: ownership, formats, export, caching — offline (FakeDB, no GCS, no GPU)."""

import json

import pytest

from test_security import app, db, login, users, video  # noqa: F401  (pytest fixtures)

from core.movement.schema import to_pose_json
from core.movement.storage import MemoryCache
from core.movement.synthetic import basic_couple


@pytest.fixture
def pose_bytes():
    seq, _ = basic_couple(duration=4)
    return json.dumps(to_pose_json(seq)).encode()


@pytest.fixture
def api(app, monkeypatch, pose_bytes):  # noqa: F811
    import backend.routers.movement as mv
    cache = MemoryCache()
    monkeypatch.setattr(mv, "_pose_bytes", lambda vid: pose_bytes)
    monkeypatch.setattr(mv, "GCSCache", lambda bucket: cache)
    monkeypatch.setattr(mv, "_gcs", lambda: type("C", (), {"bucket": lambda self, n: None})())

    def no_gpu(*a, **k):
        raise AssertionError("movement analysis must not call the GPU service")
    monkeypatch.setattr("requests.post", no_gpu)
    return app.test_client()


def test_owner_gets_versioned_analysis(api, users, video):  # noqa: F811
    login(api, users["alice"])
    r = api.get(f"/api/videos/{video['id']}/movement?aspect=1.7778")
    assert r.status_code == 200
    body = r.get_json()
    assert body["schema"] == "paso.movement.v1"
    assert body["input"]["aspect_known"] is True
    assert len(body["dancers"]) == 2 and body["dancers"][0]["series"]
    assert r.headers["Cache-Control"] == "private, no-store"


def test_second_request_served_from_cache(api, users, video):  # noqa: F811
    login(api, users["alice"])
    first = api.get(f"/api/videos/{video['id']}/movement?aspect=1.7778").get_json()
    second = api.get(f"/api/videos/{video['id']}/movement?aspect=1.7778").get_json()
    assert first["processing"]["served_from_cache"] is False
    assert second["processing"]["served_from_cache"] is True


def test_other_user_gets_404(api, users, video):  # noqa: F811
    login(api, users["bob"])
    assert api.get(f"/api/videos/{video['id']}/movement").status_code == 404


def test_admin_can_view(api, users, video):  # noqa: F811
    login(api, users["admin"])
    assert api.get(f"/api/videos/{video['id']}/movement").status_code == 200


def test_anonymous_cannot_view(api, video):  # noqa: F811
    r = api.get(f"/api/videos/{video['id']}/movement")
    assert r.status_code in (302, 401, 403, 404)


def test_summary_only_llm_and_download(api, users, video):  # noqa: F811
    login(api, users["alice"])
    s = api.get(f"/api/videos/{video['id']}/movement?series=0").get_json()
    assert all("series" not in d for d in s["dancers"]) and all("summary" in d for d in s["dancers"])
    llm = api.get(f"/api/videos/{video['id']}/movement?format=llm").get_json()
    assert "instructions_for_model" in llm and llm["caveats"]
    d = api.get(f"/api/videos/{video['id']}/movement?download=1")
    assert "attachment" in d.headers["Content-Disposition"]


def test_no_pose_data_returns_404(app, users, video, monkeypatch):  # noqa: F811
    import backend.routers.movement as mv
    monkeypatch.setattr(mv, "_pose_bytes", lambda vid: None)
    c = app.test_client()
    login(c, users["alice"])
    assert c.get(f"/api/videos/{video['id']}/movement").status_code == 404


def test_bad_aspect_ignored(api, users, video):  # noqa: F811
    login(api, users["alice"])
    body = api.get(f"/api/videos/{video['id']}/movement?aspect=abc").get_json()
    assert body["input"]["aspect_known"] is False
