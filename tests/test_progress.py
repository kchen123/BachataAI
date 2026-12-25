"""My Progress: pure trends/practice/goals maths, snapshot capture (movement monkeypatched), API ownership. Offline."""

import datetime as dt
from contextlib import nullcontext
import json

import pytest

from test_security import app, db, login, users, video  # noqa: F401  (fixtures)

from core.progress import service as ps
from core.progress import trends

D = dt.date(2026, 12, 8)  # a Tuesday


def _pt(day, score, skill="timing", vid=1):
    return {"date": day, "video_id": vid, "title": f"v{vid}",
            "profile": {"skills": {skill: {"score": score, "available": True, "value": None}}}}


# ── Pure maths ───────────────────────────────────────────────────────────────

def test_series_skips_unavailable_and_sorts():
    pts = [_pt("2026-12-05", 60, vid=2), _pt("2026-11-01", 40, vid=1),
           {"date": "2026-11-20", "video_id": 3, "profile": {"skills": {"timing": {"score": None, "available": False}}}}]
    s = trends.series(pts, "timing")
    assert [p["score"] for p in s] == [40, 60]
    assert trends.series(pts, "turns") == []


def test_trend_safe_with_zero_and_one_point():
    assert trends.trend([])["n"] == 0 and trends.trend([])["per_30_days"] is None
    t = trends.trend(trends.series([_pt("2026-11-01", 55)], "timing"))
    assert t["n"] == 1 and t["latest"] == 55 and t["change"] is None and t["direction"] is None


def test_trend_slope_per_30_days():
    s = trends.series([_pt("2026-11-01", 40, vid=1), _pt("2026-11-16", 45, vid=2), _pt("2026-12-01", 50, vid=3)], "timing")
    t = trends.trend(s)
    assert t["per_30_days"] == pytest.approx(10.0)
    assert t["change"] == 10 and t["best"] == 50 and t["direction"] == "up"
    same_day = trends.series([_pt("2026-11-01", 40, vid=1), _pt("2026-11-01", 30, vid=2)], "timing")
    assert trends.trend(same_day)["per_30_days"] is None and trends.trend(same_day)["direction"] == "down"


def test_practice_stats_streak_heatmap_weekly():
    sessions = [{"practiced_on": "2026-12-08", "minutes": 30}, {"practiced_on": "2026-12-07", "minutes": 20},
                {"practiced_on": "2026-12-06", "minutes": 10}, {"practiced_on": "2026-12-06", "minutes": 5},
                {"practiced_on": "2026-12-01", "minutes": 45}, {"practiced_on": "2025-01-01", "minutes": 99}]
    st = trends.practice_stats(sessions, D)
    assert st["streak_days"] == 3
    assert st["this_week_minutes"] == 50  # Mon 7 + Tue 8
    assert st["weekly"][-2]["minutes"] == 60  # week of 30 Nov: 1st (45) + 6th (15)
    assert dt.date.fromisoformat(st["heatmap"][0]["date"]).weekday() == 0 and st["heatmap"][-1]["date"] == "2026-12-08"
    assert len(st["heatmap"]) <= 12 * 7 + 6
    assert st["days_practised"] == 5 and st["total_minutes"] == 209


def test_streak_counts_from_yesterday_when_today_not_logged():
    st = trends.practice_stats([{"practiced_on": "2026-12-07", "minutes": 20}, {"practiced_on": "2026-12-06", "minutes": 20}], D)
    assert st["streak_days"] == 2
    assert trends.practice_stats([], D)["streak_days"] == 0


def test_goal_progress_math():
    s = trends.series([_pt("2026-11-01", 40, vid=1), _pt("2026-12-01", 55, vid=2)], "timing")
    g = trends.goal_progress({"target": 70, "created_at": "2026-11-10T00:00:00+00:00", "status": "active", "deadline": "2026-12-31"}, s, D)
    assert g["baseline"] == 40 and g["latest"] == 55 and g["progress_pct"] == 50.0
    assert g["computed_status"] == "active" and g["days_left"] == 23
    done = trends.goal_progress({"target": 50, "status": "active"}, s, D)
    assert done["progress_pct"] == 100.0 and done["computed_status"] == "achieved"
    late = trends.goal_progress({"target": 90, "status": "active", "deadline": "2026-12-01"}, s, D)
    assert late["computed_status"] == "overdue"
    none = trends.goal_progress({"target": 90, "status": "active"}, [], D)
    assert none["progress_pct"] is None and none["computed_status"] == "active"


def test_validation():
    assert ps.validate_practice({"minutes": 0}, D)[1]
    assert ps.validate_practice({"minutes": 30, "practiced_on": "2027-05-01"}, D)[1]
    assert ps.validate_practice({"minutes": "x"}, D)[1]
    ok, err = ps.validate_practice({"minutes": "45", "focus": " Timing ", "notes": ""}, D)
    assert not err and ok == {"practiced_on": "2026-12-08", "minutes": 45, "focus": "Timing", "notes": None}
    assert ps.validate_goal({"skill_key": "flying", "target": 50})[1]
    assert ps.validate_goal({"skill_key": "timing", "target": 150})[1]
    assert ps.validate_goal({"status": "bogus"}, partial=True)[1]
    assert ps.validate_goal({"skill_key": "timing", "target": 70, "deadline": "2027-01-31"}) == \
        ({"skill_key": "timing", "target": 70.0, "deadline": "2027-01-31"}, None)


# ── Snapshot capture ─────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def movement_result():
    from core.movement.pipeline import analyse
    from core.movement.schema import to_pose_json
    from core.movement.synthetic import basic_couple
    seq, _ = basic_couple(duration=10, bpm=125)
    return analyse(to_pose_json(seq), aspect=seq.aspect, include_series=True)


@pytest.fixture
def fake_movement(monkeypatch, movement_result):
    import backend.routers.movement as mv
    calls = []

    def fake(v, aspect=None):
        calls.append(v["id"])
        return (movement_result if v.get("has_pose") else None), True
    monkeypatch.setattr(mv, "movement_for_video", fake)
    return calls


def _grid(bpm=125.0):
    from core.musicality import audio
    beat = 60.0 / bpm
    beats = [round(k * beat, 4) for k in range(1, int(10 / beat))]
    return {"bpm": bpm, "beats": beats, "counts": audio.counts_for(len(beats), 0),
            "sections": [{"start": 0, "end": 10, "kind": "derecho"}], "breaks": [], "count_confidence": 0.9}


def test_capture_snapshot_and_upsert(app, db, users, video, fake_movement, monkeypatch):  # noqa: F811
    import core.musicality.service as ms
    with nullcontext():  # FastAPI: get_repo() works outside a request
        from core.adapters.repository import get_repo
        repo = get_repo()
        monkeypatch.setattr(ms, "music_for_video", lambda r, v: None)
        snap = ps.capture_for_video(repo, video)
        m = snap["metrics"]
        assert snap["version"] == "paso.skills.v1" and len(m["dancers"]) == 2 and m["music_used"] is False
        assert m["dancers"][0]["skills"]["timing"]["available"] is False  # no song → no timing score
        # Unchanged: no recompute
        assert ps.capture_for_video(repo, video)["id"] == snap["id"] and fake_movement == [video["id"]]
        # Song analysed later → recaptured in place with timing
        monkeypatch.setattr(ms, "music_for_video", lambda r, v: _grid())
        snap2 = ps.capture_for_video(repo, video)
        assert snap2["id"] == snap["id"] and snap2["metrics"]["music_used"] is True
        assert snap2["metrics"]["dancers"][0]["skills"]["timing"]["available"] is True
        assert len(db.t(ps.T_SNAP)) == 1


def test_sync_limits_and_skips(app, db, users, fake_movement, monkeypatch):  # noqa: F811
    import core.musicality.service as ms
    monkeypatch.setattr(ms, "music_for_video", lambda r, v: None)
    uid = users["alice"]["id"]
    for i in range(4):
        db.insert("bachata.videos", title=f"v{i}", user_id=uid, has_pose=True)
    db.insert("bachata.videos", title="no pose", user_id=uid, has_pose=False)
    db.insert("bachata.videos", title="bob's", user_id=users["bob"]["id"], has_pose=True)
    with nullcontext():  # FastAPI: get_repo() works outside a request
        from core.adapters.repository import get_repo
        r1 = ps.sync_user(get_repo(), uid, limit=3)
        assert len(r1["captured"]) == 3 and r1["remaining"] == 1 and r1["videos_with_pose"] == 4
        r2 = ps.sync_user(get_repo(), uid, limit=3)
        assert len(r2["captured"]) == 1 and r2["up_to_date"] == 3 and r2["remaining"] == 0
    assert all(s["user_id"] == uid for s in db.t(ps.T_SNAP).values())


def test_sync_survives_a_failing_video(app, db, users, video, monkeypatch):  # noqa: F811
    import backend.routers.movement as mv
    import core.musicality.service as ms
    monkeypatch.setattr(ms, "music_for_video", lambda r, v: None)

    def boom(v, aspect=None):
        raise ValueError("corrupt pose file")
    monkeypatch.setattr(mv, "movement_for_video", boom)
    with nullcontext():  # FastAPI: get_repo() works outside a request
        from core.adapters.repository import get_repo
        r = ps.sync_user(get_repo(), users["alice"]["id"])
    assert r["captured"] == [] and r["failed"] == [{"video_id": video["id"], "error": "ValueError"}]


def test_chosen_dancer_role_and_explicit_choice():
    m = {"dancers": [{"dancer": 0, "role": "lead"}, {"dancer": 1, "role": "follow"}]}
    assert ps.chosen_dancer(m) == 0 and ps.chosen_dancer(m, "follow") == 1
    assert ps.chosen_dancer({**m, "dancer": 0, "dancer_set": True}, "follow") == 0


# ── API ──────────────────────────────────────────────────────────────────────

def test_api_sync_overview_and_dancer_choice(app, db, users, video, fake_movement, monkeypatch):  # noqa: F811
    import core.musicality.service as ms
    monkeypatch.setattr(ms, "music_for_video", lambda r, v: None)
    c = app.test_client()
    login(c, users["alice"])
    assert c.get("/api/progress/overview").status_code == 200  # /progress page is the React app now
    r = c.post("/api/progress/sync").get_json()
    assert r["captured"] == [video["id"]]
    ov = c.get("/api/progress/overview").get_json()
    assert ov["videos_tracked"] == 1 and ov["latest"]["dancer"] == 0
    fw = next(s for s in ov["skills"] if s["key"] == "footwork")
    assert fw["trend"]["n"] == 1 and fw["trend"]["per_30_days"] is None
    assert c.get("/api/progress/skills/footwork").get_json()["trend"]["n"] == 1
    assert c.get("/api/progress/skills/nope").status_code == 404
    assert c.patch(f"/api/progress/videos/{video['id']}", json={"dancer": 1}).get_json()["dancer"] == 1
    assert c.get("/api/progress/videos").get_json()["videos"][0]["dancer"] == 1
    assert c.patch(f"/api/progress/videos/{video['id']}", json={"dancer": 7}).status_code == 400
    # the explicit choice survives a later recapture
    monkeypatch.setattr(ms, "music_for_video", lambda r, v: _grid())
    c.post("/api/progress/sync")
    assert c.get("/api/progress/videos").get_json()["videos"][0]["dancer"] == 1


def test_api_ownership(app, db, users, video, fake_movement, monkeypatch):  # noqa: F811
    import core.musicality.service as ms
    monkeypatch.setattr(ms, "music_for_video", lambda r, v: None)
    alice, bob = app.test_client(), app.test_client()
    login(alice, users["alice"])
    login(bob, users["bob"])
    alice.post("/api/progress/sync")
    p = alice.post("/api/progress/practice", json={"minutes": 30}).get_json()
    g = alice.post("/api/progress/goals", json={"skill_key": "timing", "target": 70}).get_json()
    # Bob sees nothing of Alice's and can't touch it
    assert bob.get("/api/progress/overview").get_json()["videos_tracked"] == 0
    assert bob.get("/api/progress/practice").get_json()["sessions"] == []
    assert bob.delete(f"/api/progress/practice/{p['id']}").status_code == 404
    assert bob.patch(f"/api/progress/goals/{g['id']}", json={"target": 10}).status_code == 404
    assert bob.delete(f"/api/progress/goals/{g['id']}").status_code == 404
    assert bob.patch(f"/api/progress/videos/{video['id']}", json={"dancer": 1}).status_code == 404
    assert bob.post("/api/progress/practice", json={"minutes": 30, "video_id": video["id"]}).status_code == 404
    # admins can view videos elsewhere, but can't set someone else's dancer
    admin = app.test_client()
    login(admin, users["admin"])
    assert admin.patch(f"/api/progress/videos/{video['id']}", json={"dancer": 1}).status_code == 404
    assert app.test_client().get("/api/progress/overview").status_code in (302, 401)
    # still there for Alice
    assert len(db.t(ps.T_PRACTICE)) == 1 and len(db.t(ps.T_GOALS)) == 1


def test_api_practice_and_goals_flow(app, db, users, video):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    assert c.post("/api/progress/practice", json={"minutes": 0}).status_code == 400
    r = c.post("/api/progress/practice", json={"minutes": 25, "focus": "Footwork", "video_id": video["id"]})
    assert r.status_code == 201 and r.get_json()["video_id"] == video["id"]
    st = c.get("/api/progress/practice").get_json()
    assert st["stats"]["total_minutes"] == 25 and len(st["sessions"]) == 1
    sid = st["sessions"][0]["id"]
    assert c.delete(f"/api/progress/practice/{sid}").status_code == 200
    assert c.get("/api/progress/practice").get_json()["sessions"] == []

    assert c.post("/api/progress/goals", json={"skill_key": "x", "target": 70}).status_code == 400
    g = c.post("/api/progress/goals", json={"skill_key": "posture", "target": 80, "deadline": "2027-03-01"})
    assert g.status_code == 201
    g = g.get_json()
    assert g["skill_label"] and g["progress_pct"] is None and g["computed_status"] == "active"
    e = c.patch(f"/api/progress/goals/{g['id']}", json={"status": "dropped", "skill_key": "turns"}).get_json()
    assert e["status"] == "dropped" and e["skill_key"] == "posture"
    assert c.patch(f"/api/progress/goals/{g['id']}", json={"target": "lots"}).status_code == 400
    assert c.delete(f"/api/progress/goals/{g['id']}").status_code == 200
    assert c.get("/api/progress/goals").get_json()["goals"] == []


def test_snapshot_metrics_are_json_serialisable(movement_result):
    m = ps.build_metrics({"title": "t", "created_at": "2026-12-01T10:00:00+00:00"}, movement_result, None, None)
    json.dumps(m)
    assert m["video_date"].startswith("2026-12-01")
