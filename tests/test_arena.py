"""PASO Arena: draws, practice rubric, challenge checks, competition plan and API (offline, FakeDB)."""

import datetime as dt
import json

import pytest

from test_security import app, db, login, users, video  # noqa: F401  (fixtures)

from core.arena import draw, plan, rubric
from core.musicality import audio

SONGS = [
    {"id": 11, "title": "Song A", "bpm": 128.0, "video_id": 5, "duration_sec": 200, "sections": ["derecho", "mambo"], "breaks": 2},
    {"id": 12, "title": "Song B", "bpm": 120.0, "video_id": 6, "duration_sec": 180, "sections": ["derecho"], "breaks": 0},
    {"id": 13, "title": "File only", "bpm": 130.0, "video_id": None, "duration_sec": 190, "sections": ["derecho"], "breaks": 1},
]


def _movement_and_grid(shift=0.0, bpm=125.0, sections=None, breaks=None):
    from core.movement.pipeline import analyse
    from core.movement.schema import to_pose_json
    from core.movement.synthetic import basic_couple
    seq, _ = basic_couple(duration=10, bpm=bpm)
    result = analyse(to_pose_json(seq), aspect=seq.aspect, include_series=True)
    beat = 60.0 / bpm
    beats = [round(k * beat - shift, 4) for k in range(1, int(10 / beat))]
    grid = {"bpm": bpm, "beats": beats, "counts": audio.counts_for(len(beats), 0),
            "sections": sections or [{"start": 0, "end": 10, "kind": "derecho", "label": "Derecho"}], "breaks": breaks or []}
    return result, grid


@pytest.fixture(scope="module")
def mv_grid():
    return _movement_and_grid()


# ── Draw ─────────────────────────────────────────────────────────────────────

def test_draw_is_deterministic_for_a_seed():
    a = draw.draw_round(42, SONGS, round_no=1)
    b = draw.draw_round(42, SONGS, round_no=1)
    assert a == b
    seen = {json.dumps(draw.draw_round(s, SONGS), sort_keys=True) for s in range(30)}
    assert len(seen) > 3  # different seeds give different rounds


def test_draw_uses_playable_songs_and_avoids_repeats():
    for seed in range(40):
        r = draw.draw_round(seed, SONGS, mode="songs", used_song_ids=[11])
        assert r["song"]["type"] == "song" and r["song"]["analysis_id"] == 12  # 13 has no video, 11 used
    r = draw.draw_round(1, SONGS, mode="songs", used_song_ids=[11, 12])
    assert r["song"]["analysis_id"] in (11, 12)  # all used: pool resets


def test_draw_rhythm_mode_and_fallback():
    r = draw.draw_round(7, [], mode="auto", round_no=1)
    s = r["song"]
    assert s["type"] == "rhythm" and draw.RHYTHM_BPM[0] <= s["bpm"] <= draw.RHYTHM_BPM[1]
    assert s["beats"] == int(draw.PRELIM_SEC * s["bpm"] / 60)
    assert all(0 <= b < s["beats"] for b in s["breaks"])
    assert r["time_limit_sec"] == draw.PRELIM_SEC and r["stage"] == "prelim"
    assert draw.draw_round(7, [], mode="songs")["song"].get("note")
    assert draw.draw_round(7, SONGS, mode="rhythm")["song"]["type"] == "rhythm"
    assert draw.draw_round(7, SONGS, round_no=3)["time_limit_sec"] == draw.FINAL_SEC


def test_draw_challenge_fits_music_and_role_pref():
    for seed in range(60):
        r = draw.draw_round(seed, [SONGS[1]], mode="songs", role_pref="follow")
        assert r["role"] == "follow"
        assert r["challenge"]["key"] not in ("hit_breaks", "footwork_mambo", "majao_body")  # song B has none
    roles = {draw.draw_round(s, SONGS)["role"] for s in range(20)}
    assert roles == {"lead", "follow"}


def test_draw_prefers_unused_challenges():
    keys = [c["key"] for c in draw.CHALLENGES if c["needs"] is None]
    used = keys[:-1]
    for seed in range(20):
        r = draw.draw_round(seed, [], mode="rhythm", used_challenges=used + ["hit_breaks", "on_beat_70"])
        assert r["challenge"]["key"] not in used


# ── Rubric ───────────────────────────────────────────────────────────────────

def _profile_timing(result, grid, dancer=0):
    from core.insights.profile import skill_profile
    from core.musicality.timing import timing_report
    t = timing_report(result, grid)["dancers"][dancer] if grid else None
    return skill_profile(result, dancer, t), t


def test_rubric_formulas_with_music(mv_grid):
    result, grid = mv_grid
    prof, t = _profile_timing(result, grid)
    assert t["available"]
    rb = rubric.score_run(prof, t, {"variety": 8})
    c = rb["criteria"]
    exp_timing = 10 * (0.7 * t["on_beat_ratio"] + 0.3 * max(0, min(1, 1 - t["spread_ms"] / 120)))
    assert c["timing"]["score"] == pytest.approx(exp_timing, abs=0.06) and c["timing"]["source"] == "measured"
    assert c["musicality"]["score"] == pytest.approx(t["score"] / 10, abs=0.06)
    sk = prof["skills"]
    tech = [sk[k]["score"] for k in ("posture", "smoothness", "footwork", "body_movement") if sk[k]["available"]]
    assert c["technique"]["score"] == pytest.approx(sum(tech) / len(tech) / 10, abs=0.06)
    assert c["connection"]["score"] == pytest.approx(sk["partnering"]["score"] / 10, abs=0.06)
    assert c["variety"]["source"] == "mixed"
    assert c["variety"]["score"] == pytest.approx(0.7 * sk["variety"]["score"] / 10 + 0.3 * 8, abs=0.06)
    w = {k: v["weight"] for k, v in rubric.CRITERIA.items()}
    exp_total = 10 * sum(w[k] * c[k]["score"] for k in c) / sum(w.values())
    assert rb["total"] == pytest.approx(exp_total, abs=0.2)
    assert 0 <= rb["total"] <= 100 and rb["music_used"] and rb["measured_criteria"] == 5
    assert rb["confidence"] in ("high", "medium")
    assert "not an official" in rb["note"]
    json.dumps(rb, allow_nan=False)


def test_rubric_without_music_uses_self_and_partial(mv_grid):
    result, _ = mv_grid
    prof, _t = _profile_timing(result, None)
    rb = rubric.score_run(prof, None, {"musicality": 6})
    c = rb["criteria"]
    assert c["timing"]["source"] == "partial" and c["timing"]["score"] == pytest.approx(prof["skills"]["consistency"]["score"] / 10, abs=0.06)
    assert c["musicality"]["source"] == "self" and c["musicality"]["score"] == 6
    assert c["variety"]["source"] == "measured"
    assert not rb["music_used"] and rb["confidence"] != "high"


def test_rubric_missing_everything_gives_no_total():
    skills = {k: {"score": None, "available": False} for k in
              ("timing", "consistency", "musicality", "footwork", "posture", "smoothness", "body_movement", "turns", "partnering", "variety")}
    rb = rubric.score_run({"skills": skills, "quality_flags": ["few_frames"]}, None, {})
    assert rb["total"] is None and rb["confidence"] == "low"
    assert all(v["source"] == "missing" for v in rb["criteria"].values())
    rb2 = rubric.score_run({"skills": skills}, None, {"timing": 7, "connection": 99, "technique": "x"})
    assert rb2["criteria"]["timing"]["score"] == 7 and rb2["criteria"]["connection"]["score"] == 10  # clipped
    assert rb2["total"] is not None


def test_consistency_mean_and_sd():
    def mk(vals, total):
        return {"total": total, "criteria": {k: {"score": v} for k, v in zip(rubric.CRITERIA, vals)}}
    s = rubric.consistency([mk([6, 6, 7, 8, 5], 64), mk([8, 6, 7, 8, 7], 72), None, {"total": None}])
    assert s["runs"] == 2
    assert s["criteria"]["timing"]["mean"] == 7.0 and s["criteria"]["timing"]["sd"] == 1.0
    assert s["criteria"]["musicality"]["sd"] == 0.0
    assert s["total"]["series"] == [64, 72] and s["total"]["mean"] == 68.0
    assert s["most_consistent"] in ("musicality", "technique", "connection")
    assert s["least_consistent"] in ("timing", "variety")


# ── Challenge checks ─────────────────────────────────────────────────────────

def test_challenge_turns_and_pauses():
    res = {"events": [{"type": "turn", "t": 1, "dancer": 0}, {"type": "turn", "t": 3, "dancer": 0},
                      {"type": "turn", "t": 4, "dancer": 1}, {"type": "pause", "t": 5, "dancer": 1}]}
    two = draw.challenge_by_key("two_turns")
    assert rubric.check_challenge(two, res, 0, None, None)["status"] == "passed"
    assert rubric.check_challenge(two, res, 1, None, None)["status"] == "missed"
    pause = draw.challenge_by_key("one_pause")
    assert rubric.check_challenge(pause, res, 1, None, None)["status"] == "passed"
    assert rubric.check_challenge(pause, res, 0, None, None)["status"] == "missed"


def test_challenge_turns_from_synthetic_movement():
    from core.movement.pipeline import analyse
    from core.movement.schema import to_pose_json
    from core.movement.synthetic import Dancer, generate
    seq, _ = generate([Dancer(segments=[("pause", 1.0), ("turn", 1.2, "right"), ("pause", 1.0), ("turn", 1.2, "left"),
                                        ("pause", 1.5)])], duration=7)
    result = analyse(to_pose_json(seq), aspect=seq.aspect)
    out = rubric.check_challenge(draw.challenge_by_key("two_turns"), result, 0, None, None)
    assert out["status"] == "passed", out


def test_challenge_breaks_mambo_and_self_check():
    t = {"available": True, "on_beat_ratio": 0.8, "breaks": [{"start": 1, "end": 2, "marked": True}, {"start": 5, "end": 6, "marked": False}]}
    hb = draw.challenge_by_key("hit_breaks")
    out = rubric.check_challenge(hb, {"events": []}, 0, t, None)
    assert out["status"] == "missed" and "1 of 2" in out["evidence"]
    t["breaks"][1]["marked"] = True
    assert rubric.check_challenge(hb, {"events": []}, 0, t, None)["status"] == "passed"
    assert rubric.check_challenge(hb, {"events": []}, 0, None, None)["status"] == "not_measurable"
    assert rubric.check_challenge(draw.challenge_by_key("on_beat_70"), {}, 0, t, None)["status"] == "passed"

    music = {"sections": [{"start": 0, "end": 4, "kind": "derecho"}, {"start": 4, "end": 8, "kind": "mambo"}]}
    ev = [{"type": "step", "t": 4 + i * 0.4, "dancer": 0} for i in range(9)] + [{"type": "step", "t": 1, "dancer": 0}]
    fm = draw.challenge_by_key("footwork_mambo")
    assert rubric.check_challenge(fm, {"events": ev}, 0, t, music)["status"] == "passed"
    assert rubric.check_challenge(fm, {"events": ev[:3]}, 0, t, music)["status"] == "missed"
    assert rubric.check_challenge(fm, {"events": ev}, 0, t, {"sections": []})["status"] == "not_measurable"

    cp = draw.challenge_by_key("closed_phrase")
    assert rubric.check_challenge(cp, {}, 0, None, None)["status"] == "self_check"
    assert rubric.check_challenge(cp, {}, 0, None, None, True)["status"] == "passed"
    assert rubric.check_challenge(cp, {}, 0, None, None, False)["status"] == "missed"


# ── Plan ─────────────────────────────────────────────────────────────────────

DRILLS = {"timing": [{"key": "drill.metronome_basic", "title": "Metronome", "summary": "s"}],
          "musicality": [{"key": "drill.break_hits", "title": "Breaks", "summary": "s"}],
          "random_music": [{"key": "drill.random_song", "title": "Random", "summary": "s"}]}


def test_plan_weeks_and_dates():
    p = plan.competition_plan("2026-12-08", "2027-01-19", ["timing", "turns"], DRILLS, level="advanced", role="lead", done_weeks=[0, 1])
    assert p["days_left"] == 42 and len(p["weeks"]) == 6
    w = p["weeks"]
    assert w[0]["start"] == "2026-12-08" and w[0]["end"] == "2026-12-14"
    assert w[-1]["end"] == "2027-01-19" and w[-1]["theme"] == "taper"
    assert w[-2]["theme"] == "random_music" and w[-3]["theme"] == "turns"
    assert [x["theme"] for x in w[:3]] == ["timing", "turns", "timing"]
    assert w[0]["drills"][0]["key"] == "drill.metronome_basic"
    assert w[1]["drills"][0]["key"] == "drill.break_hits"  # no turns drills given: musicality fallback
    assert w[0]["practice_minutes"] == 180 and w[-1]["practice_minutes"] == 90
    assert w[-1]["mock_rounds"] == 2 and w[0]["mock_rounds"] == 1 and "as lead" in w[0]["goal"]
    assert p["progress"] == round(2 / 6, 2) and w[0]["done"] and not w[2]["done"]
    for a, b in zip(w, w[1:]):
        assert dt.date.fromisoformat(b["start"]) == dt.date.fromisoformat(a["start"]) + dt.timedelta(days=7)


def test_plan_edge_cases():
    assert plan.competition_plan("2026-12-08", "2026-12-01", None, {})["weeks"] == []
    assert "error" in plan.competition_plan("2026-12-08", "nope", None, {})
    today = plan.competition_plan("2026-12-08", "2026-12-08", None, DRILLS)
    assert len(today["weeks"]) == 1 and today["focus_skills"] == plan.DEFAULT_FOCUS
    far = plan.competition_plan("2026-12-08", "2028-12-08", None, DRILLS)
    assert len(far["weeks"]) == plan.MAX_WEEKS


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def client(app):  # noqa: F811
    return app.test_client()


@pytest.fixture
def patched(monkeypatch, mv_grid):
    import backend.routers.movement as mv
    import core.musicality.service as ms
    result, grid = mv_grid
    state = {"music": grid}
    monkeypatch.setattr(mv, "movement_for_video", lambda v, aspect=None: (result, True))
    monkeypatch.setattr(ms, "music_for_video", lambda repo, v: state["music"])
    monkeypatch.setattr(ms, "list_for_user", lambda repo, uid: [])
    return state


def test_page_requires_login_and_renders(client, users):  # noqa: F811
    # /arena is a React page now; it loads the user's sessions from the API
    assert client.get("/api/arena/sessions").status_code in (302, 401)
    login(client, users["alice"])
    r = client.get("/api/arena/sessions")
    assert r.status_code == 200 and r.get_json() == {"sessions": []}


def test_full_jnj_flow(client, users, video, patched):  # noqa: F811
    login(client, users["alice"])
    s = client.post("/api/arena/sessions", json={"title": "Friday", "role": "lead", "settings": {"mode": "rhythm"}})
    assert s.status_code == 201
    sid = s.get_json()["id"]
    run = client.post(f"/api/arena/sessions/{sid}/rounds", json={"seed": 5}).get_json()
    assert run["round_no"] == 1 and run["song"]["type"] == "rhythm" and run["challenge"]["role"] == "lead"
    assert run["challenge"]["seed"] == 5
    assert client.post(f"/api/arena/runs/{run['id']}/score").status_code == 400  # no video yet
    r = client.patch(f"/api/arena/runs/{run['id']}", json={"video_id": video["id"], "self_scores": {"variety": 7, "timing": 42},
                                                           "notes": "felt rushed"})
    assert r.status_code == 200 and r.get_json()["self_scores"] == {"variety": 7.0}
    scored = client.post(f"/api/arena/runs/{run['id']}/score").get_json()
    rb = scored["rubric"]
    assert scored["total_score"] == rb["total"] and rb["music_used"] and rb["video_id"] == video["id"]
    assert rb["challenge"]["status"] in ("passed", "missed", "self_check", "not_measurable")

    run2 = client.post(f"/api/arena/sessions/{sid}/rounds", json={"seed": 6}).get_json()
    assert run2["round_no"] == 2 and run2["challenge"]["key"] != run["challenge"]["key"]
    patched["music"] = None
    client.patch(f"/api/arena/runs/{run2['id']}", json={"video_id": video["id"]})
    rb2 = client.post(f"/api/arena/runs/{run2['id']}/score").get_json()["rubric"]
    assert not rb2["music_used"] and rb2["criteria"]["timing"]["source"] == "partial"

    summ = client.get(f"/api/arena/sessions/{sid}/summary").get_json()
    assert summ["runs"] == 2 and summ["round_nos"] == [1, 2] and len(summ["total"]["series"]) == 2
    detail = client.get(f"/api/arena/sessions/{sid}").get_json()
    assert [r["round_no"] for r in detail["runs"]] == [1, 2]
    listed = client.get("/api/arena/sessions").get_json()["sessions"]
    assert listed[0]["runs"] == 2 and listed[0]["scored_runs"] == 2
    assert client.delete(f"/api/arena/sessions/{sid}").status_code == 200
    assert client.get(f"/api/arena/sessions/{sid}").status_code == 404


def test_score_needs_pose(client, users, video, monkeypatch):  # noqa: F811
    import backend.routers.movement as mv
    monkeypatch.setattr(mv, "movement_for_video", lambda v, aspect=None: (None, False))
    login(client, users["alice"])
    sid = client.post("/api/arena/sessions", json={"settings": {"mode": "rhythm"}}).get_json()["id"]
    rid = client.post(f"/api/arena/sessions/{sid}/rounds", json={}).get_json()["id"]
    client.patch(f"/api/arena/runs/{rid}", json={"video_id": video["id"]})
    r = client.post(f"/api/arena/runs/{rid}/score")
    assert r.status_code == 400 and "pose" in r.get_json()["error"]


def test_ownership_404s(client, users, video, patched):  # noqa: F811
    login(client, users["alice"])
    sid = client.post("/api/arena/sessions", json={"settings": {"mode": "rhythm"}}).get_json()["id"]
    rid = client.post(f"/api/arena/sessions/{sid}/rounds", json={}).get_json()["id"]
    for who in ("bob", "admin"):  # admins do not see other users' Arena data either
        login(client, users[who])
        assert client.get(f"/api/arena/sessions/{sid}").status_code == 404
        assert client.patch(f"/api/arena/sessions/{sid}", json={"title": "x"}).status_code == 404
        assert client.delete(f"/api/arena/sessions/{sid}").status_code == 404
        assert client.post(f"/api/arena/sessions/{sid}/rounds", json={}).status_code == 404
        assert client.get(f"/api/arena/sessions/{sid}/summary").status_code == 404
        assert client.get(f"/api/arena/sessions/{sid}/plan").status_code == 404
        assert client.patch(f"/api/arena/runs/{rid}", json={"notes": "x"}).status_code == 404
        assert client.post(f"/api/arena/runs/{rid}/score").status_code == 404
        assert client.get("/api/arena/sessions").get_json()["sessions"] == []


def test_cannot_link_someone_elses_video(client, users, video, db, patched):  # noqa: F811
    login(client, users["bob"])
    sid = client.post("/api/arena/sessions", json={"settings": {"mode": "rhythm"}}).get_json()["id"]
    rid = client.post(f"/api/arena/sessions/{sid}/rounds", json={}).get_json()["id"]
    assert client.patch(f"/api/arena/runs/{rid}", json={"video_id": video["id"]}).status_code == 404  # alice's
    assert client.patch(f"/api/arena/runs/{rid}", json={"video_id": 99999}).status_code == 404
    assert client.patch(f"/api/arena/runs/{rid}", json={"video_id": "abc"}).status_code == 400
    # admin owns nothing here either: linking alice's video to the admin's run is refused
    login(client, users["admin"])
    sid2 = client.post("/api/arena/sessions", json={"settings": {"mode": "rhythm"}}).get_json()["id"]
    rid2 = client.post(f"/api/arena/sessions/{sid2}/rounds", json={}).get_json()["id"]
    assert client.patch(f"/api/arena/runs/{rid2}", json={"video_id": video["id"]}).status_code == 404
    # a run whose video changed owner after linking still cannot be scored by the run owner
    db.t("bachata.arena_runs")[rid]["video_id"] = video["id"]
    login(client, users["bob"])
    assert client.post(f"/api/arena/runs/{rid}/score").status_code == 404


def test_session_validation(client, users):  # noqa: F811
    login(client, users["alice"])
    assert client.post("/api/arena/sessions", json={"kind": "bogus"}).status_code == 400
    assert client.post("/api/arena/sessions", json={"role": "boss"}).status_code == 400
    assert client.post("/api/arena/sessions", json={"settings": {"mode": "x"}}).status_code == 400
    assert client.post("/api/arena/sessions", json={"kind": "competition"}).status_code == 400  # date needed
    assert client.post("/api/arena/sessions", json={"kind": "competition", "competition_date": "13/01/2027"}).status_code == 400


def test_competition_plan_api(client, users, video, patched):  # noqa: F811
    login(client, users["alice"])
    date = (dt.date.today() + dt.timedelta(days=30)).isoformat()
    s = client.post("/api/arena/sessions", json={"kind": "competition", "competition_name": "Winter Open",
                                                 "competition_date": date, "level": "intermediate", "role": "follow"}).get_json()
    focus = s["settings"]["focus_skills"]
    from core.insights.profile import SKILL_LABELS
    assert 1 <= len(focus) <= 3 and all(k in SKILL_LABELS for k in focus)  # weakest skills of alice's analysed video
    p = client.get(f"/api/arena/sessions/{s['id']}/plan").get_json()
    assert p["days_left"] == 30 and p["competition_name"] == "Winter Open" and len(p["weeks"]) == 5
    assert p["weeks"][-1]["end"] == date and all(w["drills"] for w in p["weeks"])
    r = client.patch(f"/api/arena/sessions/{s['id']}", json={"plan_done": [0, 2, 99]})
    assert r.get_json()["settings"]["plan_done"] == [0, 2]
    p = client.get(f"/api/arena/sessions/{s['id']}/plan").get_json()
    assert p["weeks"][0]["done"] and p["weeks"][2]["done"] and p["progress"] == 0.4
    assert client.patch(f"/api/arena/sessions/{s['id']}", json={"plan_done": "x"}).status_code == 400
    assert client.patch(f"/api/arena/sessions/{s['id']}", json={"refresh_focus": True}).status_code == 200
    # mock rounds can be drawn in a competition session
    assert client.post(f"/api/arena/sessions/{s['id']}/rounds", json={}).status_code == 201
    jnj = client.post("/api/arena/sessions", json={}).get_json()
    assert client.get(f"/api/arena/sessions/{jnj['id']}/plan").status_code == 400


def test_draw_uses_users_songs(client, users, video, monkeypatch):  # noqa: F811
    import core.musicality.service as ms
    seen = {}

    def fake_list(repo, uid):
        seen["uid"] = uid
        return [dict(SONGS[0], video_id=video["id"])]
    monkeypatch.setattr(ms, "list_for_user", fake_list)
    login(client, users["alice"])
    sid = client.post("/api/arena/sessions", json={"settings": {"mode": "songs"}}).get_json()["id"]
    run = client.post(f"/api/arena/sessions/{sid}/rounds", json={"seed": 1}).get_json()
    assert seen["uid"] == users["alice"]["id"]
    assert run["song"]["type"] == "song" and run["song"]["analysis_id"] == 11 and run["song"]["playable"]
