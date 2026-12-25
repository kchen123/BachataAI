"""PASO Academy: content validation, grading on synthetic movement + beat grid, unlock logic,
ownership, and the API. Offline (movement and music services are monkeypatched)."""

import pytest

from test_security import app, db, login, users, video  # noqa: F401  (fixtures)

from core.academy import catalog, grading, progress
from core.knowledge import base

C = "bachata-foundations"
BPM = 120.0


@pytest.fixture(scope="module")
def synth():
    from core.movement.pipeline import analyse
    from core.movement.schema import to_pose_json
    from core.movement.synthetic import basic_couple
    seq, _ = basic_couple(duration=20, bpm=BPM)
    return analyse(to_pose_json(seq), aspect=seq.aspect, include_series=True)


def _grid(shift=0.0):
    from core.musicality import audio
    beat = 60.0 / BPM
    beats = [round(k * beat - shift, 4) for k in range(1, int(20 / beat))]
    return {"bpm": BPM, "beats": beats, "counts": audio.counts_for(len(beats), 0),
            "sections": [{"start": 0, "end": 20, "kind": "derecho", "label": "Derecho"}], "breaks": []}


def _grade(drill, result, music, dancer=0):
    from core.insights.profile import skill_profile
    from core.musicality.timing import timing_report
    t = timing_report(result, music)["dancers"][dancer] if (result and music) else None
    p = skill_profile(result, dancer, t) if result else None
    return grading.grade(drill, result, music, t, p, dancer)


# ── Content ──────────────────────────────────────────────────────────────────

def test_content_is_valid_and_links_exist():
    assert catalog.validate(base.get) == []
    fnd = catalog.course(C)
    assert len(fnd["modules"]) >= 5 and len(catalog.lessons(C)) >= 12
    for ls in catalog.lessons(C):
        assert ls["objectives"] and ls["explanation"] and ls["drills"]


def test_validate_reports_unknown_keys():
    assert any("unknown knowledge key" in p for p in catalog.validate(lambda k: None))


# ── Grading ──────────────────────────────────────────────────────────────────

def test_on_beat_basic_passes(synth):
    g = _grade(catalog.drill(C, "side-basic", "basic-on-the-beat"), synth, _grid())
    assert g["status"] == "passed"
    assert all(c["status"] == "pass" for c in g["criteria"])


def test_late_dancer_does_not_pass(synth):
    g = _grade(catalog.drill(C, "side-basic", "basic-on-the-beat"), synth, _grid(shift=0.2))
    assert g["status"] == "not_passed"
    assert next(c for c in g["criteria"] if c["id"] == "on-beat")["status"] == "fail"
    assert "Not yet" in g["feedback"]


def test_missing_music_is_incomplete_not_passed(synth):
    g = _grade(catalog.drill(C, "side-basic", "basic-on-the-beat"), synth, None)
    assert g["status"] == "incomplete" and g["needs"] == ["needs_music"]
    assert all(c["status"] == "needs_music" for c in g["criteria"])
    assert "Musicality" in g["feedback"]


def test_missing_pose_is_incomplete(synth):
    g = _grade(catalog.drill(C, "side-basic", "basic-on-the-beat"), None, _grid())
    assert g["status"] == "incomplete" and "needs_pose" in g["needs"]
    assert next(c for c in g["criteria"] if c["id"] == "tempo")["status"] == "pass"  # song tempo still measured


def test_pose_only_drill_passes_without_music(synth):
    g = _grade(catalog.drill(C, "weight-and-knees", "slow-weight"), synth, None)
    assert g["status"] == "passed"


def test_self_criteria_are_never_auto_passed(synth):
    d = catalog.drill(C, "spotting", "single-turns")
    g = _grade(d, synth, _grid())
    selfrow = next(c for c in g["criteria"] if c["source"] == "self")
    assert selfrow["status"] == "self_check" and "value" not in selfrow
    only_self = catalog.drill(C, "hear-the-beat", "clap-the-count")
    assert grading.grade(only_self, synth, _grid(), None, None)["status"] == "self_check"


def test_tempo_out_of_range_fails(synth):
    d = catalog.drill(C, "steady-timing", "fast-song")
    g = _grade(d, synth, _grid())  # 120 BPM < 130
    assert next(c for c in g["criteria"] if c["id"] == "tempo")["status"] == "fail"
    assert g["status"] == "not_passed"


def test_turn_exit_ratio():
    result = {"dancers": [{"summary": {"turns": 2}}],
              "events": [{"type": "turn", "dancer": 0, "t": 1.0, "t_end": 2.02},
                         {"type": "turn", "dancer": 0, "t": 4.0, "t_end": 5.3}]}
    grid = {"bpm": 120, "beats": [k * 0.5 for k in range(20)]}
    assert grading._turn_exit_ratio(result, grid, 0) == 0.5
    assert grading._turn_exit_ratio(result, grid, 1) is None


# ── Progress / unlock ────────────────────────────────────────────────────────

def _row(i, lesson, status, drill=None):
    return {"id": i, "lesson_key": lesson, "drill_key": drill, "status": status}


def test_unlock_requires_previous_required_drills():
    ls = catalog.lessons(C)
    st = progress.course_state(C, [], True)
    flat = [x for m in st["modules"] for x in m["lessons"]]
    assert flat[0]["unlocked"] and not flat[1]["unlocked"]
    rows = [_row(1, ls[0]["key"], "self_reported", ls[0]["drills"][0]["key"])]
    flat = [x for m in progress.course_state(C, rows, True)["modules"] for x in m["lessons"]]
    assert flat[1]["unlocked"] and not flat[2]["unlocked"]


def test_failed_attempt_does_not_count_and_self_report_is_distinct():
    ls = catalog.lessons(C)[1]
    d = ls["drills"][0]["key"]
    assert progress.drill_state([_row(1, ls["key"], "not_passed", d)], ls["key"], d)["done"] is False
    s = progress.drill_state([_row(1, ls["key"], "not_passed", d), _row(2, ls["key"], "self_reported", d)], ls["key"], d)
    assert s["done"] and s["status"] == "self_reported"
    s = progress.drill_state([_row(1, ls["key"], "passed", d)], ls["key"], d)
    assert s["status"] == "passed"


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def services(monkeypatch, synth):
    import backend.routers.movement as mv
    import core.musicality.service as ms
    state = {"result": synth, "music": _grid()}
    monkeypatch.setattr(mv, "movement_for_video", lambda v, aspect=None: (state["result"], True))
    monkeypatch.setattr(ms, "music_for_video", lambda repo, v: state["music"])
    return state


def _first_two_lessons():
    ls = catalog.lessons(C)
    return ls[0], ls[1]


def test_page_and_catalog(app, users):
    c = app.test_client()
    login(c, users["alice"])
    assert c.get("/api/academy/progress").status_code == 200  # /academy page is the React app now
    j = c.get("/api/academy/courses").get_json()
    assert {x["key"] for x in j["courses"]} >= {C, "musicality-intensive"}
    assert all(x["enrolled"] is False for x in j["courses"])


def test_requires_login(app):
    assert app.test_client().get("/api/academy/courses").status_code == 401


def test_full_flow_attempt_unlock_complete(app, db, users, video, services):
    c = app.test_client()
    login(c, users["alice"])
    l0, l1 = _first_two_lessons()
    # second lesson locked at the start
    assert c.get(f"/api/academy/courses/{C}/lessons/{l1['key']}").status_code == 403
    assert c.post(f"/api/academy/drills/{C}/{l1['key']}/basic-on-the-beat/attempt", json={"video_id": video["id"]}).status_code == 403
    # complete lesson 1 needs its drill
    r = c.post(f"/api/academy/lessons/{C}/{l0['key']}/complete")
    assert r.status_code == 400 and r.get_json()["missing_drills"] == ["clap-the-count"]
    assert c.post(f"/api/academy/drills/{C}/{l0['key']}/clap-the-count/selfcheck", json={}).status_code == 200
    assert c.post(f"/api/academy/lessons/{C}/{l0['key']}/complete").status_code == 200
    # lesson 2 now unlocked; graded attempt passes on synthetic on-beat dancing
    r = c.post(f"/api/academy/drills/{C}/{l1['key']}/basic-on-the-beat/attempt", json={"video_id": video["id"]})
    assert r.status_code == 200
    j = r.get_json()
    assert j["result"]["status"] == "passed"
    rows = list(db.t("bachata.academy_progress").values())
    assert any(x["status"] == "passed" and x["video_id"] == video["id"] for x in rows)
    st = c.get(f"/api/academy/courses/{C}").get_json()
    assert st["enrolled"] and st["completed_lessons"] == 1
    assert st["percent"] == round(100 / len(catalog.lessons(C)), 1)
    prog = c.get("/api/academy/progress").get_json()["courses"]
    assert prog[0]["course_key"] == C


def test_failed_attempt_is_recorded_but_not_done(app, users, video, services):
    c = app.test_client()
    login(c, users["alice"])
    l0, l1 = _first_two_lessons()
    c.post(f"/api/academy/drills/{C}/{l0['key']}/clap-the-count/selfcheck", json={})
    services["music"] = _grid(shift=0.2)
    j = c.post(f"/api/academy/drills/{C}/{l1['key']}/basic-on-the-beat/attempt", json={"video_id": video["id"]}).get_json()
    assert j["result"]["status"] == "not_passed"
    r = c.post(f"/api/academy/lessons/{C}/{l1['key']}/complete")
    assert r.status_code == 400


def test_no_pose_gives_incomplete_with_guidance(app, users, video, services):
    c = app.test_client()
    login(c, users["alice"])
    services["result"] = None
    l0 = catalog.lessons(C)[0]
    # self-check-only drill rejects video attempts
    assert c.post(f"/api/academy/drills/{C}/{l0['key']}/clap-the-count/attempt", json={"video_id": video["id"]}).status_code == 400
    c.post(f"/api/academy/drills/{C}/{l0['key']}/clap-the-count/selfcheck", json={})
    j = c.post(f"/api/academy/drills/{C}/side-basic/basic-on-the-beat/attempt", json={"video_id": video["id"]}).get_json()
    assert j["result"]["status"] == "incomplete" and "needs_pose" in j["result"]["needs"]


def test_cannot_attempt_with_someone_elses_video(app, users, video, services):
    for who in ("bob", "admin"):
        c = app.test_client()
        login(c, users[who])
        l0 = catalog.lessons(C)[0]
        c.post(f"/api/academy/drills/{C}/{l0['key']}/clap-the-count/selfcheck", json={})
        r = c.post(f"/api/academy/drills/{C}/side-basic/basic-on-the-beat/attempt", json={"video_id": video["id"]})
        assert r.status_code == 404


def test_progress_is_per_user(app, users, video, services):
    a = app.test_client(); login(a, users["alice"])
    b = app.test_client(); login(b, users["bob"])
    l0 = catalog.lessons(C)[0]
    a.post(f"/api/academy/drills/{C}/{l0['key']}/clap-the-count/selfcheck", json={})
    a.post(f"/api/academy/lessons/{C}/{l0['key']}/complete")
    assert a.get(f"/api/academy/courses/{C}").get_json()["completed_lessons"] == 1
    sb = b.get(f"/api/academy/courses/{C}").get_json()
    assert sb["completed_lessons"] == 0 and sb["enrolled"] is False
    assert b.get("/api/academy/progress").get_json()["courses"] == []


def test_unknown_course_lesson_drill_404(app, users, video):
    c = app.test_client()
    login(c, users["alice"])
    assert c.get("/api/academy/courses/nope").status_code == 404
    assert c.get(f"/api/academy/courses/{C}/lessons/nope").status_code == 404
    assert c.post(f"/api/academy/drills/{C}/side-basic/nope/attempt", json={"video_id": video["id"]}).status_code == 404
    assert c.post(f"/api/academy/drills/{C}/side-basic/basic-on-the-beat/attempt", json={}).status_code == 400


def test_bad_dancer_index(app, users, video, services):
    c = app.test_client()
    login(c, users["alice"])
    c.post(f"/api/academy/drills/{C}/{catalog.lessons(C)[0]['key']}/clap-the-count/selfcheck", json={})
    r = c.post(f"/api/academy/drills/{C}/side-basic/basic-on-the-beat/attempt", json={"video_id": video["id"], "dancer": 7})
    assert r.status_code == 400
