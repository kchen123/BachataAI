"""Regression: move search (find-similar / compute-features) must respect video ownership.

Before the fix, any logged-in user could search from someone else's video and the
candidate set included every user's videos (leaking titles and timestamps).
Offline: FakeDB, no GCS, no GPU.
"""

import pytest

from test_security import BUCKET_PREFIX, app, db, login, users, video  # noqa: F401  (fixtures)


@pytest.fixture
def lib(db, users, video):  # noqa: F811
    bob_vid = db.insert("bachata.videos", title="bob private", user_id=users["bob"]["id"], folder_id=None,
                        gcs_url=BUCKET_PREFIX + "b.mp4", has_pose=True, has_features=True)
    alice_other = db.insert("bachata.videos", title="alice other", user_id=users["alice"]["id"], folder_id=None,
                            gcs_url=BUCKET_PREFIX + "a2.mp4", has_pose=True, has_features=True)
    db.t("bachata.videos")[video["id"]]["has_features"] = True
    return {"bob": bob_vid, "alice_other": alice_other}


@pytest.fixture
def searched(monkeypatch):
    seen = {}
    monkeypatch.setattr("core.pose_features.load_features_from_gcs",
                        lambda vid: {"features": [[0.0]], "timestamps": [0.0]})

    def fake_find(**kw):
        seen["candidates"] = list(kw["candidate_video_ids"])
        return [{"video_id": c, "start_sec": 0, "end_sec": 1, "distance": 0.1} for c in kw["candidate_video_ids"]]
    monkeypatch.setattr("core.pose_matching.find_matches", fake_find)
    return seen


def _search(client, vid):
    return client.post(f"/api/videos/{vid}/find-similar", json={"start_sec": 0, "end_sec": 2})


def test_user_searches_only_own_library(app, users, video, lib, searched):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    r = _search(c, video["id"])
    assert r.status_code == 200
    assert searched["candidates"] == [lib["alice_other"]["id"]]
    assert all(m["title"] != "bob private" for m in r.get_json()["matches"])
    # Matches link through the authorised media routes, never the storage URL
    assert [m["gcs_url"] for m in r.get_json()["matches"]] == [f"/media/video/{lib['alice_other']['id']}"]
    assert BUCKET_PREFIX not in r.get_data(as_text=True)


def test_cannot_search_from_another_users_video(app, users, lib, searched):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    assert _search(c, lib["bob"]["id"]).status_code == 404
    assert "candidates" not in searched


def test_admin_keeps_cross_library_search(app, users, video, lib, searched):  # noqa: F811
    c = app.test_client()
    login(c, users["admin"])
    assert _search(c, video["id"]).status_code == 200
    assert set(searched["candidates"]) == {lib["bob"]["id"], lib["alice_other"]["id"]}


def test_cannot_compute_features_for_another_users_video(app, users, lib):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    assert c.post(f"/api/videos/{lib['bob']['id']}/compute-features").status_code == 404
