"""Regression: video, folder and analysis routes must check ownership (404 for other users).

Before this fix, any logged-in user could rename, move, delete or re-analyse another user's
video, read its pose data and progress, and rename or delete their folders.
"""

import pytest

from test_security import app, db, login, users, video  # noqa: F401  (fixtures)

import core.api.analysis as analysis
import core.api.videos as videos


@pytest.fixture
def folder(db, users):  # noqa: F811
    return db.insert("bachata.folders", name="Alice's folder", user_id=users["alice"]["id"], parent_id=None)


@pytest.fixture
def no_gcs(monkeypatch):
    """Fail loudly if a guarded route reaches storage or the GPU before checking ownership."""
    def boom(*a, **k):
        raise AssertionError("route touched storage/GPU before the ownership check")
    monkeypatch.setattr(analysis, "_gcs", boom)
    monkeypatch.setattr(videos, "_gcs_client", boom)
    monkeypatch.setattr(videos, "generate_thumbnail", boom)
    monkeypatch.setattr(analysis.requests, "post", boom)


VIDEO_ROUTES = [
    ("PATCH", "/api/videos/{v}", {"title": "hacked"}),
    ("PATCH", "/api/videos/{v}/move", {"folder_id": None}),
    ("DELETE", "/api/videos/{v}", None),
    ("POST", "/api/videos/{v}/thumbnail", None),
    ("POST", "/api/videos/{v}/detect", None),
    ("POST", "/api/videos/{v}/analyze", {}),
    ("DELETE", "/api/videos/{v}/analyze", None),
    ("GET", "/api/videos/{v}/progress", None),
    ("GET", "/api/videos/{v}/pose-data", None),
    ("GET", "/api/videos/{v}/role-labels", None),
]


@pytest.mark.parametrize("method,url,body", VIDEO_ROUTES)
def test_other_user_gets_404_on_video_routes(app, db, users, video, no_gcs, method, url, body):  # noqa: F811
    c = app.test_client()
    login(c, users["bob"])
    r = c.open(url.format(v=video["id"]), method=method, json=body)
    assert r.status_code == 404
    v = db.t("bachata.videos")[video["id"]]
    assert v["title"] == video["title"]  # unchanged, not deleted


FOLDER_ROUTES = [
    ("PATCH", "/api/folders/{f}", {"name": "hacked"}),
    ("PATCH", "/api/folders/{f}/move", {"folder_id": None}),
    ("DELETE", "/api/folders/{f}", None),
    ("POST", "/api/folders", {"name": "x", "parent_id": "{f}"}),
    ("POST", "/api/videos", {"title": "x", "folder_id": "{f}"}),
]


@pytest.mark.parametrize("method,url,body", FOLDER_ROUTES)
def test_other_user_gets_404_on_folder_routes(app, db, users, folder, method, url, body):  # noqa: F811
    c = app.test_client()
    login(c, users["bob"])
    if body:
        body = {k: (folder["id"] if v == "{f}" else v) for k, v in body.items()}
    r = c.open(url.format(f=folder["id"]), method=method, json=body)
    assert r.status_code == 404
    assert db.t("bachata.folders")[folder["id"]]["name"] == "Alice's folder"


def test_owner_can_still_rename_and_read_labels(app, db, users, video):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    assert c.patch(f"/api/videos/{video['id']}", json={"title": "Mine"}).status_code == 200
    assert c.get(f"/api/videos/{video['id']}/role-labels").status_code == 200


def test_cannot_move_own_video_into_someone_elses_folder(app, db, users, video):  # noqa: F811
    bobs = db.insert("bachata.folders", name="Bob's", user_id=users["bob"]["id"], parent_id=None)
    c = app.test_client()
    login(c, users["alice"])
    assert c.patch(f"/api/videos/{video['id']}/move", json={"folder_id": bobs["id"]}).status_code == 404
