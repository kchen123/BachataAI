"""Studio Pro API: markers (ownership, validation), library, deep link, compare. Offline (FakeDB)."""

import json

import pytest

from test_security import app, db, login, users, video  # noqa: F401  (fixtures)

from core.studio import markers as mk


# ── Pure logic ───────────────────────────────────────────────────────────────

def test_validate_defaults_and_rounding():
    data, err = mk.validate({"t_sec": "12.34567", "label": "  hip roll  "})
    assert err is None
    assert data == {"t_sec": 12.346, "kind": "note", "label": "hip roll", "note": None}


@pytest.mark.parametrize("body,msg", [
    ({}, "t_sec"), ({"t_sec": -1}, "t_sec"), ({"t_sec": "x"}, "t_sec"), ({"t_sec": float("nan")}, "t_sec"),
    ({"t_sec": 5, "kind": "bogus"}, "kind"), ({"t_sec": 5, "t_end_sec": 4}, "after"),
])
def test_validate_rejects(body, msg):
    _, err = mk.validate(body)
    assert err and msg in err


def test_partial_validation_only_checks_given_fields():
    data, err = mk.validate({"label": "x"}, partial=True)
    assert err is None and data == {"label": "x"}


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def client(app):  # noqa: F811
    return app.test_client()


def test_owner_adds_lists_edits_deletes(client, users, video):  # noqa: F811
    login(client, users["alice"])
    url = f"/api/videos/{video['id']}/markers"
    r = client.post(url, json={"t_sec": 9.5, "label": "late on 5"})
    assert r.status_code == 201
    loop = client.post(url, json={"t_sec": 2, "t_end_sec": 4, "kind": "loop", "label": "turn"}).get_json()
    listed = client.get(url).get_json()["markers"]
    assert [m["t_sec"] for m in listed] == [2, 9.5]  # sorted by time
    assert client.patch(f"/api/markers/{loop['id']}", json={"label": "right turn"}).get_json()["label"] == "right turn"
    assert client.delete(f"/api/markers/{loop['id']}").status_code == 200
    assert len(client.get(url).get_json()["markers"]) == 1


def test_other_user_cannot_see_or_add_markers(client, users, video):  # noqa: F811
    login(client, users["alice"])
    m = client.post(f"/api/videos/{video['id']}/markers", json={"t_sec": 1}).get_json()
    login(client, users["bob"])
    assert client.get(f"/api/videos/{video['id']}/markers").status_code == 404
    assert client.post(f"/api/videos/{video['id']}/markers", json={"t_sec": 1}).status_code == 404
    assert client.patch(f"/api/markers/{m['id']}", json={"label": "x"}).status_code == 404
    assert client.delete(f"/api/markers/{m['id']}").status_code == 404


def test_admin_can_view_but_not_write_someone_elses_markers(client, users, video):  # noqa: F811
    login(client, users["admin"])
    assert client.get(f"/api/videos/{video['id']}/markers").status_code == 200
    assert client.post(f"/api/videos/{video['id']}/markers", json={"t_sec": 1}).status_code == 404


def test_invalid_marker_is_400(client, users, video):  # noqa: F811
    login(client, users["alice"])
    assert client.post(f"/api/videos/{video['id']}/markers", json={"t_sec": 3, "t_end_sec": 1}).status_code == 400


def test_library_is_scoped_and_hides_storage_urls(client, db, users, video):  # noqa: F811
    db.insert("bachata.videos", title="bob's", user_id=users["bob"]["id"], gcs_url="https://storage.googleapis.com/x/y.mp4")
    login(client, users["alice"])
    vids = client.get("/api/studio/library").get_json()["videos"]
    assert [v["id"] for v in vids] == [video["id"]]
    assert "storage.googleapis.com" not in json.dumps(vids)
    assert vids[0]["url"] == f"/media/video/{video['id']}"


def test_deep_link_video_lookup_checks_ownership(client, users, video):  # noqa: F811
    login(client, users["bob"])
    assert client.get(f"/api/studio/videos/{video['id']}").status_code == 404
    login(client, users["alice"])
    assert client.get(f"/api/studio/videos/{video['id']}").get_json()["title"] == "practice"


def test_compare_metrics_checks_ownership(client, users, video):  # noqa: F811
    # The /studio/compare page is a React route now; its data API enforces ownership.
    login(client, users["alice"])
    r = client.get(f"/api/studio/compare-metrics?a={video['id']}&b={video['id']}")
    assert r.status_code == 400 and "pose analysis" in r.get_json()["error"]  # no stored pose in FakeDB
    login(client, users["bob"])
    assert client.get(f"/api/studio/compare-metrics?a={video['id']}&b={video['id']}").status_code == 404


def test_compare_metrics_uses_stored_pose_only(client, users, video, db, monkeypatch):  # noqa: F811
    from core.movement.schema import to_pose_json
    from core.movement.storage import MemoryCache
    from core.movement.synthetic import basic_couple
    import backend.routers.movement as mv

    seq, _ = basic_couple(duration=4)
    pose = json.dumps(to_pose_json(seq)).encode()
    cache = MemoryCache()
    monkeypatch.setattr(mv, "_pose_bytes", lambda vid: pose)
    monkeypatch.setattr(mv, "GCSCache", lambda bucket: cache)
    monkeypatch.setattr(mv, "_gcs", lambda: type("C", (), {"bucket": lambda self, n: None})())
    monkeypatch.setattr("requests.post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no GPU")))
    other = db.insert("bachata.videos", title="ref", user_id=users["alice"]["id"], has_pose=True)
    login(client, users["alice"])
    r = client.get(f"/api/studio/compare-metrics?a={video['id']}&b={other['id']}&dancer_b=1")
    assert r.status_code == 200
    body = r.get_json()
    assert body["metrics"] and body["dtw_distance"] is not None and body["b"]["dancer"] == 1


def test_studio_apis_require_login(client, video):  # noqa: F811
    # The /studio page is a React route now; the player's APIs must stay behind the login.
    assert client.get("/api/studio/library").status_code == 401
    assert client.get(f"/api/videos/{video['id']}/markers").status_code == 401
    assert client.post(f"/api/videos/{video['id']}/markers", json={"t_sec": 1}).status_code == 401
