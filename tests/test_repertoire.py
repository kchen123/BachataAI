"""My Repertoire: SRS math, suggestions, library rules, ownership, tagging. Offline (FakeDB)."""

import datetime as dt

import numpy as np
import pytest

from test_security import app, db, login, users, video  # noqa: F401  (fixtures)

from core.repertoire import library, srs, stats, suggest

NOW = dt.datetime(2026, 12, 8, 12, tzinfo=dt.timezone.utc)


# ── SRS ──────────────────────────────────────────────────────────────────────

def test_parse_rating():
    assert [srs.parse_rating(x) for x in ("again", "HARD", "good", "easy", 0, "5", 6, "x", None)] == [1, 3, 4, 5, 0, 5, None, None, None]


def test_sm2_progression_good():
    s1 = srs.schedule(4, 1, 2.5, 0, NOW)
    assert s1["interval_days"] == 1 and s1["ease"] == 2.5
    s2 = srs.schedule(4, s1["interval_days"], s1["ease"], 1, NOW)
    assert s2["interval_days"] == 3
    s3 = srs.schedule(4, s2["interval_days"], s2["ease"], 2, NOW)
    assert s3["interval_days"] == 7.5
    assert s3["next_review_at"] == NOW + dt.timedelta(days=7.5)


def test_sm2_easy_hard_again():
    easy = srs.schedule(5, 10, 2.5, 3, NOW)
    assert easy["ease"] == 2.6 and easy["interval_days"] == round(10 * 2.6 * 1.3, 2)
    hard = srs.schedule(3, 10, 2.5, 3, NOW)
    assert hard["interval_days"] == 12 and hard["ease"] == 2.36
    again = srs.schedule(1, 30, 2.5, 5, NOW)
    assert again["interval_days"] == 1 and again["ease"] < 2.5


def test_ease_floor_and_interval_cap():
    s = {"interval_days": 1, "ease": 1.3}
    for _ in range(5):
        s = srs.schedule(0, s["interval_days"], s["ease"], 0, NOW)
    assert s["ease"] == srs.MIN_EASE
    assert srs.schedule(5, 170, 3.0, 9, NOW)["interval_days"] == srs.MAX_INTERVAL


def test_due_neglect_streak():
    assert srs.is_due(None, NOW) and srs.is_due(NOW - dt.timedelta(1), NOW) and not srs.is_due(NOW + dt.timedelta(1), NOW)
    assert srs.neglect_message("Hip roll", NOW - dt.timedelta(days=29), None, NOW) == "You haven't danced Hip roll in 4 weeks."
    assert srs.neglect_message("Hip roll", NOW - dt.timedelta(days=5), None, NOW) is None
    assert "haven't practised" in srs.neglect_message("Dip", None, NOW - dt.timedelta(days=15), NOW)
    today = NOW.date()
    days = [today - dt.timedelta(d) for d in (0, 1, 2, 4)]
    assert srs.streak(days, today) == 3
    assert srs.streak(days[1:], today) == 2      # streak still alive if last practice was yesterday
    assert srs.streak([today - dt.timedelta(3)], today) == 0


# ── Library / instances ──────────────────────────────────────────────────────

def test_resolve_kb_and_custom_moves():
    cols, err = library.resolve_move({"move_key": "move.right_turn_follow"})
    assert err is None and cols["move_key"] == "move.right_turn_follow" and cols["name"]
    assert library.resolve_move({"move_key": "move.nope"})[1] == "unknown move"
    assert library.resolve_move({"move_key": "drill.anything"})[1] == "unknown move"
    cols, err = library.resolve_move({"name": "Teacher's Combo #3", "style": "sensual"})
    assert err is None and cols == {"move_key": "custom:teacher-s-combo-3", "name": "Teacher's Combo #3", "style": "sensual"}
    assert library.resolve_move({})[1]
    assert library.resolve_move({"name": "!!!"})[1]


@pytest.mark.parametrize("body,msg", [
    ({}, "start_sec"), ({"start_sec": -1}, "start_sec"), ({"start_sec": float("nan")}, "start_sec"),
    ({"start_sec": 5, "end_sec": 4}, "after"), ({"start_sec": 5, "end_sec": 900}, "10 minutes"),
    ({"start_sec": 5, "source": "robot"}, "source"), ({"start_sec": 5, "confidence": 2}, "confidence"),
])
def test_validate_instance_rejects(body, msg):
    _, err = library.validate_instance(body)
    assert err and msg in err


def test_validate_instance_ok_and_link():
    d, err = library.validate_instance({"start_sec": "12.34567", "end_sec": 14, "note": " x "})
    assert err is None and d == {"start_sec": 12.346, "end_sec": 14.0, "source": "manual", "note": "x"}
    assert library.studio_link(7, 12.5, 14.0) == "/studio?open=7&a=12.5&b=14"
    assert library.studio_link(7, 12.5, None) == "/studio?open=7&t=12.5"


def test_stats_coverage():
    rows = [library.enrich({"move_key": "move.basic_side", "status": "mastered", "style": None}),
            library.enrich({"move_key": "custom:x", "status": "learning", "style": "urban"})]
    s = stats.library_stats(rows)
    assert s["total"] == 2 and s["by_status"] == {"mastered": 1, "learning": 1}
    assert s["by_family"]["custom"] == 1 and s["by_style"]["urban"] == 1
    assert s["coverage_by_level"]["beginner"]["in_library"] == 1
    assert sum(c["total"] for c in s["coverage_by_level"].values()) == 24


# ── Suggestions ──────────────────────────────────────────────────────────────

def _synthetic_result():
    from core.movement.pipeline import analyse_sequence
    from core.movement.synthetic import Dancer, generate
    lead = Dancer(x0=0.4, yaw0=np.radians(40), start=0.0, segments=[("basic", 4)])
    follow = Dancer(x0=0.6, yaw0=np.radians(-40), height_scale=0.93, start=0.6,
                    segments=[("basic", 1), ("turn", 1.1, "right"), ("basic", 1), ("pause", 2.0), ("basic", 1)])
    seq, _ = generate([lead, follow], duration=16, fps=30, bpm=130)
    return analyse_sequence(seq)


@pytest.fixture(scope="module")
def synth():
    return _synthetic_result()


def test_suggestions_from_synthetic_turn(synth):
    out = suggest.suggestions(synth)
    turns = [s for s in out if s["move_key"] in ("move.right_turn_follow", "move.left_turn_follow", "move.lead_turn", "move.double_turn")]
    assert turns, out
    assert all(s["source"] == "suggested" and 0 <= s["confidence"] <= 1 and s["end_sec"] > s["start_sec"] for s in out)


def test_suggestion_rules_handcrafted():
    res = {"dancers": [{"index": 0, "role": "lead"}, {"index": 1, "role": "follow"}],
           "events": [
               {"type": "turn", "t": 5.0, "t_end": 6.0, "dancer": 1, "confidence": 0.9, "data": {"rotation_deg": 360, "direction": "left"}},
               {"type": "turn", "t": 9.0, "t_end": 10.5, "dancer": 1, "confidence": 0.9, "data": {"rotation_deg": 720, "direction": "right"}},
               {"type": "turn", "t": 12.0, "t_end": 13.0, "dancer": 0, "confidence": 0.8, "data": {"rotation_deg": 360}},
               {"type": "pause", "t": 20.0, "t_end": 22.0, "dancer": 1, "confidence": 0.8, "data": {}},
               {"type": "pause", "t": 25.0, "t_end": 25.5, "dancer": 1, "confidence": 0.8, "data": {}},
           ] + [{"type": "step", "t": 30 + 0.46 * i, "dancer": 0, "confidence": 0.9, "data": {}} for i in range(10)]}
    keys = [(s["move_key"], s["start_sec"]) for s in suggest.suggestions(res)]
    assert ("move.left_turn_follow", 4.6) in keys
    assert ("move.double_turn", 8.6) in keys
    assert ("move.lead_turn", 11.6) in keys
    assert ("move.hip_roll", 20.0) in keys and not any(k == "move.hip_roll" and t == 25.0 for k, t in keys)
    assert ("move.basic_side", 30.0) in keys
    # an existing overlapping tag of the same move hides the suggestion
    left = suggest.suggestions(res, existing=[{"move_key": "move.left_turn_follow", "start_sec": 5.0, "end_sec": 5.8}])
    assert not any(s["move_key"] == "move.left_turn_follow" for s in left)


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def client(app):  # noqa: F811
    return app.test_client()


def test_requires_login(client):
    assert client.get("/api/repertoire/moves").status_code == 401


def test_page_renders(client, users):  # noqa: F811
    login(client, users["alice"])
    # /repertoire is a React page now; its "Practice today" panel comes from /api/repertoire/due
    r = client.get("/api/repertoire/due")
    assert r.status_code == 200 and "streak_days" in r.get_json()


def test_add_move_unique_and_custom(client, users, db):  # noqa: F811
    login(client, users["alice"])
    r = client.post("/api/repertoire/moves", json={"move_key": "move.hip_roll"})
    assert r.status_code == 201 and r.get_json()["family"] == "body_movement"
    r2 = client.post("/api/repertoire/moves", json={"move_key": "move.hip_roll"})
    assert r2.status_code == 409 and r2.get_json()["move"]["id"] == r.get_json()["id"]
    assert len(db.t("bachata.repertoire_moves")) == 1
    r3 = client.post("/api/repertoire/moves", json={"name": "My combo"})
    assert r3.status_code == 201 and r3.get_json()["custom"] is True
    assert client.post("/api/repertoire/moves", json={"move_key": "move.bogus"}).status_code == 400
    # bob can add the same move independently
    login(client, users["bob"])
    assert client.post("/api/repertoire/moves", json={"move_key": "move.hip_roll"}).status_code == 201
    assert len(client.get("/api/repertoire/moves").get_json()["moves"]) == 1


def test_patch_review_and_due(client, users, db):  # noqa: F811
    login(client, users["alice"])
    mid = client.post("/api/repertoire/moves", json={"move_key": "move.basic_side"}).get_json()["id"]
    assert [m["id"] for m in client.get("/api/repertoire/due").get_json()["due"]] == [mid]
    r = client.patch(f"/api/repertoire/moves/{mid}", json={"status": "comfortable", "notes": "lead with the frame"})
    assert r.status_code == 200 and r.get_json()["status"] == "comfortable"
    assert client.patch(f"/api/repertoire/moves/{mid}", json={"status": "expert"}).status_code == 400
    assert client.post(f"/api/repertoire/moves/{mid}/review", json={"rating": "nope"}).status_code == 400
    r = client.post(f"/api/repertoire/moves/{mid}/review", json={"rating": "good"})
    assert r.status_code == 200 and r.get_json()["practice_count"] == 1 and r.get_json()["due"] is False
    assert client.get("/api/repertoire/due").get_json()["due"] == []
    assert len(db.t("bachata.repertoire_reviews")) == 1
    s = client.get("/api/repertoire/stats").get_json()
    assert s["total"] == 1 and s["reviews"] == 1 and s["streak_days"] == 1


def test_other_users_moves_are_404(client, users):  # noqa: F811
    login(client, users["alice"])
    mid = client.post("/api/repertoire/moves", json={"move_key": "move.basic_side"}).get_json()["id"]
    for who in ("bob", "admin"):
        login(client, users[who])
        assert client.patch(f"/api/repertoire/moves/{mid}", json={"status": "mastered"}).status_code == 404
        assert client.post(f"/api/repertoire/moves/{mid}/review", json={"rating": 4}).status_code == 404
        assert client.get(f"/api/repertoire/moves/{mid}/instances").status_code == 404
        assert client.delete(f"/api/repertoire/moves/{mid}").status_code == 404


def test_tag_instance_auto_creates_from_kb(client, users, video, db):  # noqa: F811
    login(client, users["alice"])
    r = client.post("/api/repertoire/instances", json={"video_id": video["id"], "move_key": "move.right_turn_follow",
                                                        "start_sec": 12.5, "end_sec": 14.0})
    assert r.status_code == 201, r.get_json()
    d = r.get_json()
    assert d["move"]["added_to_library"] is True and d["studio_url"] == f"/studio?open={video['id']}&a=12.5&b=14"
    r2 = client.post("/api/repertoire/instances", json={"video_id": video["id"], "move_key": "move.right_turn_follow", "start_sec": 30})
    assert r2.get_json()["move"]["added_to_library"] is False
    assert len(db.t("bachata.repertoire_moves")) == 1 and len(db.t("bachata.move_instances")) == 2
    tags = client.get(f"/api/repertoire/videos/{video['id']}/tags").get_json()["tags"]
    assert [t["start_sec"] for t in tags] == [12.5, 30] and tags[0]["move_key"] == "move.right_turn_follow"
    mid = d["move"]["id"]
    assert len(client.get(f"/api/repertoire/moves/{mid}/instances").get_json()["instances"]) == 2
    # removing the move removes its tags
    assert client.delete(f"/api/repertoire/moves/{mid}").status_code == 200
    assert db.t("bachata.move_instances") == {} or len(db.t("bachata.move_instances")) == 0


def test_instance_validation_and_video_ownership(client, users, video, db):  # noqa: F811
    login(client, users["alice"])
    assert client.post("/api/repertoire/instances", json={"video_id": video["id"], "move_key": "move.hip_roll",
                                                          "start_sec": 5, "end_sec": 3}).status_code == 400
    assert client.post("/api/repertoire/instances", json={"video_id": video["id"], "start_sec": 5}).status_code == 400
    assert client.post("/api/repertoire/instances", json={"video_id": "x", "move_key": "move.hip_roll", "start_sec": 5}).status_code == 400
    assert client.post("/api/repertoire/instances", json={"video_id": 9999, "move_key": "move.hip_roll", "start_sec": 5}).status_code == 404
    iid = client.post("/api/repertoire/instances", json={"video_id": video["id"], "move_key": "move.hip_roll",
                                                         "start_sec": 5, "source": "suggested", "confidence": 0.3}).get_json()["id"]
    for who in ("bob", "admin"):   # admin may view videos but cannot write someone else's tags
        login(client, users[who])
        assert client.post("/api/repertoire/instances", json={"video_id": video["id"], "move_key": "move.hip_roll",
                                                              "start_sec": 5}).status_code == 404
        assert client.get(f"/api/repertoire/videos/{video['id']}/tags").status_code == 404
        assert client.get(f"/api/repertoire/videos/{video['id']}/suggestions").status_code == 404
        assert client.delete(f"/api/repertoire/instances/{iid}").status_code == 404
    # bob can't attach alice's video to his own move either
    bmid = client.post("/api/repertoire/moves", json={"move_key": "move.hip_roll"}).get_json()["id"]
    assert client.post(f"/api/repertoire/moves/{bmid}/instances", json={"video_id": video["id"], "start_sec": 1}).status_code == 404
    # nor use someone else's library entry
    login(client, users["alice"])
    assert client.post("/api/repertoire/instances", json={"video_id": video["id"], "repertoire_move_id": bmid,
                                                          "start_sec": 1}).status_code == 404
    assert client.delete(f"/api/repertoire/instances/{iid}").status_code == 200


def test_suggestions_endpoint(client, users, video, monkeypatch):  # noqa: F811
    import backend.routers.movement as mv
    res = {"dancers": [{"index": 0, "role": "follow"}],
           "events": [{"type": "turn", "t": 5.0, "t_end": 6.0, "dancer": 0, "confidence": 0.9,
                       "data": {"rotation_deg": 360, "direction": "right"}}]}
    monkeypatch.setattr(mv, "movement_for_video", lambda v, aspect=None: (res, True))
    login(client, users["alice"])
    d = client.get(f"/api/repertoire/videos/{video['id']}/suggestions").get_json()
    assert [s["move_key"] for s in d["suggestions"]] == ["move.right_turn_follow"] and d["suggestions"][0]["move_name"]
    # once confirmed, it is not suggested again
    s = d["suggestions"][0]
    client.post("/api/repertoire/instances", json={"video_id": video["id"], "move_key": s["move_key"], "start_sec": s["start_sec"],
                                                   "end_sec": s["end_sec"], "source": "suggested", "confidence": s["confidence"]})
    assert client.get(f"/api/repertoire/videos/{video['id']}/suggestions").get_json()["suggestions"] == []
    monkeypatch.setattr(mv, "movement_for_video", lambda v, aspect=None: (None, False))
    d = client.get(f"/api/repertoire/videos/{video['id']}/suggestions").get_json()
    assert d["suggestions"] == [] and "pose analysis" in d["note"]
