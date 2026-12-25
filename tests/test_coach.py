"""PASO AI Coach: engine, grounded offline answers, caching, ownership and the LLM path (fake provider).

No network: movement and music are synthetic and monkeypatched.
"""

import json
import re

import pytest

from core.coach import chat, engine
from core.knowledge import base as kb
from core.llm.gateway import Gateway, LLMResult
from core.musicality import audio
from core.musicality.timing import timing_report
from test_security import app, db, login, users, video  # noqa: F401


def _movement_and_grid(bpm=125.0, breaks=None):
    from core.movement.pipeline import analyse
    from core.movement.schema import to_pose_json
    from core.movement.synthetic import basic_couple
    seq, _ = basic_couple(duration=10, bpm=bpm)
    result = analyse(to_pose_json(seq), aspect=seq.aspect, include_series=True)
    beat = 60.0 / bpm
    beats = [round(k * beat, 4) for k in range(1, int(10 / beat))]
    grid = {"bpm": bpm, "beats": beats, "counts": audio.counts_for(len(beats), 0),
            "sections": [{"start": 0, "end": 10, "kind": "derecho", "label": "Derecho"}], "breaks": breaks or []}
    return result, grid


@pytest.fixture(scope="module")
def analysed():
    result, grid = _movement_and_grid()
    return result, grid, timing_report(result, grid)


# ── Engine ───────────────────────────────────────────────────────────────────

def test_bundle_is_compact_and_json_safe(analysed):
    result, grid, timing = analysed
    b = engine.build_bundle(result, grid, {"id": 7, "title": "practice"}, timing)
    raw = json.dumps(b)
    assert b["available"] and len(b["dancers"]) == 2
    assert len(raw) < 40_000  # no series or event lists
    d = b["dancers"][0]
    assert d["timing"]["available"] and "events" not in d["timing"]
    assert d["profile"]["music_used"] is True
    assert b["music"]["bpm"] == 125.0


def test_bundle_without_pose_explains():
    b = engine.build_bundle(None, None, {"id": 1, "title": "x"})
    rep = engine.offline_report(b)
    assert not rep["available"] and "pose analysis" in rep["message"]


def test_report_corrections_are_grounded(analysed):
    result, grid, timing = analysed
    b = engine.build_bundle(result, grid, {"id": 7, "title": "practice"}, timing)
    rep = engine.offline_report(b)
    assert rep["available"] and rep["generated_by"] == "offline"
    for dn, bd in zip(rep["dancers"], b["dancers"]):
        assert len(dn["corrections"]) <= 3
        evidences = {f["evidence"] for f in bd["findings"]}
        for c in dn["corrections"]:
            assert c["evidence"] in evidences          # evidence comes from the bundle
            assert c["why"] and c["remeasure"]
            if c["drill"]:
                assert kb.get(c["drill"]["key"])       # drill is a real KB entry
    assert len(rep["plan"]) == 7
    assert any(p["focus"] == "Re-measure" for p in rep["plan"])
    assert rep["caveats"]


def test_report_without_music_says_so(analysed):
    result, _, _ = analysed
    rep = engine.offline_report(engine.build_bundle(result, None, {"id": 1, "title": "x"}, None))
    assert "Musicality" in rep["dancers"][0]["summary"]
    assert rep["dancers"][0]["skills"]["timing"]["available"] is False


def test_bundle_key_changes_with_inputs(analysed):
    result, grid, timing = analysed
    b = engine.build_bundle(result, grid, {"id": 7, "title": "practice"}, timing)
    k = engine.bundle_key(b)
    assert k == engine.bundle_key(json.loads(json.dumps(b)))
    assert k != engine.bundle_key(b, "anthropic", "m")
    assert k != engine.bundle_key(engine.build_bundle(result, None, {"id": 7, "title": "practice"}, None))


def test_moment_facts(analysed):
    result, grid, _ = analysed
    m = engine.moment_facts(result, grid, 3.0)
    assert m["count"] in range(1, 9) and m["section"] == "Derecho" and m["in_break"] is False
    assert m["events_nearby"]


# ── Offline chat ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("q,intent", [
    ("Am I on time?", "timing"), ("Am I on the beat?", "timing"), ("Do I dance in time with the music?", "timing"),
    ("Which breaks did I miss?", "breaks"),
    ("What should I practise this week?", "practice"), ("How is my posture?", "skill"),
    ("Explain the timing spread", "metric"), ("How do I lead a cross-body lead?", "move"),
])
def test_detect_intent(q, intent):
    assert chat.detect_intent(q, True, None)["intent"] == intent


def test_moment_intent_needs_time():
    assert chat.detect_intent("what happened here?", True, 3.0)["intent"] == "moment"
    assert chat.detect_intent("what happened here?", True, None)["intent"] != "moment"


def _numbers(text):
    return re.findall(r"[+-]?\d+(?:\.\d+)?", text)


def test_timing_answer_cites_bundle_values(analysed):
    result, grid, timing = analysed
    b = engine.build_bundle(result, grid, {"id": 7, "title": "practice"}, timing)
    a = chat.offline_answer("Am I on time?", b)
    t0 = b["dancers"][0]["timing"]
    assert f"{t0['median_offset_ms']:+.0f} ms" in a["content"]
    assert f"{round(100 * t0['on_beat_ratio'])}%" in a["content"]
    paths = [f["path"] for f in a["grounding"]["facts"]]
    assert "dancers[0].timing.median_offset_ms" in paths
    assert a["grounding"]["kb"] and all(kb.get(k) for k in a["grounding"]["kb"])


def test_timing_without_music_refuses_numbers(analysed):
    result, _, _ = analysed
    b = engine.build_bundle(result, None, {"id": 7, "title": "practice"}, None)
    a = chat.offline_answer("Am I on time?", b)
    assert "Musicality" in a["content"] and not a["grounding"]["facts"]
    assert " ms" not in a["content"]


def test_unmeasured_quantity_is_refused(analysed):
    result, grid, timing = analysed
    b = engine.build_bundle(result, grid, {"id": 7, "title": "practice"}, timing)
    a = chat.offline_answer("What is my weight distribution between my feet?", b)
    assert "can't measure weight distribution" in a["content"]
    assert not re.search(r"weight[^.\n]{0,40}\d+\s*%", a["content"], re.I)  # no number given for weight
    assert all(f["path"].startswith("dancers[") for f in a["grounding"]["facts"])  # anything else is measured


@pytest.mark.parametrize("q", ["How much do I weigh?", "How tall am I?", "What's my body weight in kg?"])
def test_body_measures_are_refused(analysed, q):
    result, grid, timing = analysed
    b = engine.build_bundle(result, grid, {"id": 7, "title": "practice"}, timing)
    a = chat.offline_answer(q, b)
    assert "can't measure body weight, height or age" in a["content"]


def test_no_video_practice_uses_kb_only():
    a = chat.offline_answer("What should I practise?", None)
    assert not a["grounding"]["facts"] and "drill.metronome_basic" in a["grounding"]["kb"]


def test_unknown_topic_says_so():
    a = chat.offline_answer("zxqv blorp wibble", None)
    assert "don't have anything" in a["content"]


def test_moment_answer(analysed):
    result, grid, timing = analysed
    b = engine.build_bundle(result, grid, {"id": 7, "title": "practice"}, timing)
    m = engine.moment_facts(result, grid, 3.0)
    a = chat.offline_answer("what am I doing here?", b, 3.0, m)
    assert f"count {m['count']}" in a["content"] and a["intent"] == "moment"


def test_system_prompt_is_stable():
    assert chat.system_prompt() == chat.system_prompt()
    assert "Never state weight distribution" in chat.system_prompt()


def test_llm_messages_alternate_and_end_with_user():
    hist = [{"role": "assistant", "content": "hi"}, {"role": "user", "content": "a"},
            {"role": "user", "content": "b"}, {"role": "assistant", "content": "c"}]
    msgs, keys = chat.llm_messages("am I late?", {"x": 1}, hist)
    assert msgs[0]["role"] == "user" and msgs[-1]["role"] == "user"
    assert all(msgs[i]["role"] != msgs[i + 1]["role"] for i in range(len(msgs) - 1))
    assert "ANALYSIS BUNDLE" in msgs[-1]["content"]


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def patched(monkeypatch, analysed):
    import backend.routers.movement as mv
    from core.musicality import service as music_svc
    result, grid, _ = analysed
    calls = {"movement": 0}

    def fake_movement(v, aspect=None):
        calls["movement"] += 1
        return result, True
    monkeypatch.setattr(mv, "movement_for_video", fake_movement)
    monkeypatch.setattr(music_svc, "music_for_video", lambda repo, v: grid)
    return calls


class FakeProvider:
    name = "fake"
    available = True

    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    def complete(self, system, messages, model, max_tokens, effort):
        self.calls.append({"system": system, "messages": messages})
        if self.fail:
            raise RuntimeError("provider down")
        return LLMResult(text="You land about on the beat. Try the metronome drill.", provider="fake", model=model,
                         tokens_in=1200, tokens_out=40, cached_tokens=0, cache_write_tokens=0, cost_usd=0.0042,
                         latency_ms=5, stop_reason="end_turn")


def _use_provider(monkeypatch, provider):
    import backend.routers.coach as api
    monkeypatch.setattr(api, "get_gateway", lambda sink=None: Gateway(provider, sink))


def test_page_and_status(app, users):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    # /coach is a React page now; the page loads its data from the API
    assert c.get("/api/coach/threads").status_code == 200
    s = c.get("/api/coach/status").get_json()
    assert s["provider"] == "offline" and s["available"] is False


def test_requires_login(app):  # noqa: F811
    assert app.test_client().get("/api/coach/threads").status_code in (302, 401)


def test_report_cached_and_owner_only(app, db, users, video, patched):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    r1 = c.post(f"/api/coach/report/{video['id']}").get_json()
    assert r1["available"] and r1["served_from_cache"] is False
    r2 = c.post(f"/api/coach/report/{video['id']}").get_json()
    assert r2["served_from_cache"] is True and r2["dancers"] == r1["dancers"]
    assert len(db.t("bachata.coach_reports")) == 1
    assert c.post(f"/api/coach/report/{video['id']}?refresh=1").get_json()["served_from_cache"] is False
    login(c, users["bob"])
    assert c.post(f"/api/coach/report/{video['id']}").status_code == 404
    login(c, users["admin"])
    assert c.post(f"/api/coach/report/{video['id']}").status_code == 404  # personal coaching data


def test_threads_and_offline_chat(app, db, users, video, patched):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    t = c.post("/api/coach/threads", json={"video_id": video["id"]})
    assert t.status_code == 201
    tid = t.get_json()["id"]
    r = c.post(f"/api/coach/threads/{tid}/messages", json={"content": "Am I on time?"})
    assert r.status_code == 201
    ans = r.get_json()["answer"]
    assert ans["provider"] == "offline" and ans["grounding"]["facts"] and "ms" in ans["content"]
    r = c.post(f"/api/coach/threads/{tid}/messages", json={"content": "what is happening here?", "t_sec": 3})
    assert r.get_json()["answer"]["grounding"]["moment"]["t_sec"] == 3.0
    d = c.get(f"/api/coach/threads/{tid}").get_json()
    assert [m["role"] for m in d["messages"]] == ["user", "assistant", "user", "assistant"]
    assert len(c.get("/api/coach/threads").get_json()["threads"]) == 1
    assert c.post(f"/api/coach/threads/{tid}/messages", json={"content": "  "}).status_code == 400

    login(c, users["bob"])
    assert c.get(f"/api/coach/threads/{tid}").status_code == 404
    assert c.post(f"/api/coach/threads/{tid}/messages", json={"content": "hi"}).status_code == 404
    assert c.delete(f"/api/coach/threads/{tid}").status_code == 404
    assert c.post("/api/coach/threads", json={"video_id": video["id"]}).status_code == 404
    assert c.get("/api/coach/threads").get_json()["threads"] == []

    login(c, users["alice"])
    assert c.delete(f"/api/coach/threads/{tid}").status_code == 200
    assert not db.t("bachata.coach_messages") and not db.t("bachata.coach_threads")


def test_general_thread_without_video(app, users):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    tid = c.post("/api/coach/threads", json={}).get_json()["id"]
    a = c.post(f"/api/coach/threads/{tid}/messages", json={"content": "How do I do a cross-body lead?"}).get_json()["answer"]
    assert "move.cross_body_lead" in a["grounding"]["kb"] or a["grounding"]["kb"]
    assert c.post("/api/coach/threads", json={"video_id": "abc"}).status_code == 400


def test_llm_path_records_usage(app, db, users, video, patched, monkeypatch):  # noqa: F811
    prov = FakeProvider()
    _use_provider(monkeypatch, prov)
    c = app.test_client()
    login(c, users["alice"])
    tid = c.post("/api/coach/threads", json={"video_id": video["id"]}).get_json()["id"]
    ans = c.post(f"/api/coach/threads/{tid}/messages", json={"content": "Am I on time?"}).get_json()["answer"]
    assert ans["provider"] == "fake" and ans["tokens_in"] == 1200 and float(ans["cost_usd"]) == pytest.approx(0.0042)
    assert ans["grounding"]["bundle"] is True and ans["grounding"]["kb"]
    call = prov.calls[0]
    assert "PASO KNOWLEDGE" in call["system"] and "ANALYSIS BUNDLE" in call["messages"][-1]["content"]
    usage = list(db.t("bachata.llm_usage").values())
    assert usage and usage[0]["feature"] == "coach_chat" and usage[0]["user_id"] == users["alice"]["id"]
    u = c.get("/api/coach/usage").get_json()
    assert u["calls"] == 1 and u["cost_usd"] == pytest.approx(0.0042)
    login(c, users["bob"])
    assert c.get("/api/coach/usage").get_json()["calls"] == 0


def test_llm_failure_falls_back_offline(app, db, users, video, patched, monkeypatch):  # noqa: F811
    _use_provider(monkeypatch, FakeProvider(fail=True))
    c = app.test_client()
    login(c, users["alice"])
    tid = c.post("/api/coach/threads", json={"video_id": video["id"]}).get_json()["id"]
    ans = c.post(f"/api/coach/threads/{tid}/messages", json={"content": "Am I on time?"}).get_json()["answer"]
    assert ans["provider"] == "offline" and ans["grounding"]["facts"]
    rep = c.post(f"/api/coach/report/{video['id']}").get_json()
    assert rep["available"] and "narrative" not in rep and rep["narrative_error"] == "RuntimeError"


def test_llm_report_narrative_and_cache_key(app, db, users, video, patched, monkeypatch):  # noqa: F811
    _use_provider(monkeypatch, FakeProvider())
    c = app.test_client()
    login(c, users["alice"])
    rep = c.post(f"/api/coach/report/{video['id']}").get_json()
    assert rep["narrative"]["provider"] == "fake" and rep["dancers"]
    row = next(iter(db.t("bachata.coach_reports").values()))
    assert row["provider"] == "fake"
    assert any(r["feature"] == "coach_report" for r in db.t("bachata.llm_usage").values())
