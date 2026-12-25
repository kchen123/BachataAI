"""Shared foundations: knowledge base, LLM gateway (offline default, cost logging), skill profile
and findings. Offline; no network, no API keys."""

import pytest

from test_security import app, db, login, users  # noqa: F401  (fixtures)

from core.insights.findings import findings, strengths
from core.insights.profile import SKILL_LABELS, skill_profile, weakest
from core.knowledge import base as kb
from core.llm import config as llm_config
from core.llm.gateway import Gateway, LLMResult, OfflineProvider, get_gateway


# ── Knowledge base ───────────────────────────────────────────────────────────

def test_knowledge_content_is_consistent():
    assert kb.validate() == []
    assert len(kb.moves()) >= 20
    for cat in ("technique", "error", "drill", "musicality", "style"):
        assert kb.all_entries(cat), cat


def test_search_ranks_relevant_entries():
    assert kb.search("late turn exit")[0]["key"] == "error.late_turn_exit"
    assert kb.search("break", category="musicality")[0]["key"] == "mus.breaks"
    assert all(e["category"] == "drill" for e in kb.search("timing", category="drill"))
    assert kb.search("zzzz nothing") == []


def test_every_skill_has_drills():
    for skill in kb.SKILLS:
        assert kb.for_skill(skill, ("drill",)), skill


def test_knowledge_api(app, users):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    r = c.get("/api/knowledge/search?q=hip%20roll&category=move")
    assert r.status_code == 200 and r.get_json()["results"][0]["key"] == "move.hip_roll"
    e = c.get("/api/knowledge/entry/move.right_turn_follow").get_json()
    assert e["entry"]["title"] and any(x["category"] == "drill" for x in e["related"])
    assert c.get("/api/knowledge/entry/nope").status_code == 404
    assert c.get("/api/knowledge/search?category=bogus").status_code == 400
    assert len(c.get("/api/knowledge/moves").get_json()["moves"]) == len(kb.moves())


def test_knowledge_requires_login(app):  # noqa: F811
    assert app.test_client().get("/api/knowledge/search").status_code == 401


# ── LLM gateway ──────────────────────────────────────────────────────────────

def test_offline_by_default(monkeypatch):
    monkeypatch.delenv("PASO_LLM_PROVIDER", raising=False)
    gw = get_gateway()
    assert gw.available is False and gw.name == "offline"
    assert gw.status()["models"]["standard"] == "claude-sonnet-5-5"


def test_anthropic_provider_unavailable_without_key(monkeypatch):
    monkeypatch.setenv("PASO_LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    gw = get_gateway()
    assert gw.available is False and "ANTHROPIC_API_KEY" in gw.status()["reason"]


def test_model_ids_configurable(monkeypatch):
    monkeypatch.setenv("PASO_LLM_MODEL_FAST", "claude-haiku-5-5")
    assert llm_config.model_for("fast") == "claude-haiku-5-5"
    assert llm_config.model_for("deep") == "claude-opus-5-5"


def test_cost_calculation():
    # 1M input + 1M output on Sonnet 5.5 = $2 + $10
    assert llm_config.cost_usd("claude-sonnet-5-5", 1_000_000, 1_000_000) == pytest.approx(12.0)
    assert llm_config.cost_usd("unknown-model", 1000, 1000) == 0.0


def test_gateway_records_usage_and_never_breaks_on_sink_errors():
    class Fake:
        name, available = "fake", True

        def complete(self, system, messages, model, max_tokens, effort):
            return LLMResult(text="ok", provider="fake", model=model, tokens_in=100, tokens_out=50,
                             cost_usd=llm_config.cost_usd(model, 100, 50))
    rows = []
    gw = Gateway(Fake(), rows.append)
    res = gw.complete("sys", [{"role": "user", "content": "hi"}], tier="fast", feature="coach", user_id=7)
    assert res.text == "ok" and rows[0]["feature"] == "coach" and rows[0]["user_id"] == 7
    assert rows[0]["cost_usd"] == pytest.approx(100 * 0.10 / 1e6 + 50 * 0.50 / 1e6)

    def broken(_):
        raise RuntimeError("db down")
    assert Gateway(Fake(), broken).complete("s", [], tier="fast").text == "ok"


def test_offline_provider_refuses():
    with pytest.raises(Exception):
        OfflineProvider().complete()


# ── Skill profile and findings ───────────────────────────────────────────────

@pytest.fixture(scope="module")
def movement():
    from core.movement.pipeline import analyse
    from core.movement.schema import to_pose_json
    from core.movement.synthetic import basic_couple
    seq, _ = basic_couple(duration=10, bpm=125)
    return analyse(to_pose_json(seq), aspect=seq.aspect, include_series=True)


def test_profile_without_music_marks_music_skills_unavailable(movement):
    p = skill_profile(movement, 0)
    assert set(p["skills"]) == set(SKILL_LABELS)
    assert p["skills"]["timing"]["available"] is False and "Musicality" in p["skills"]["timing"]["basis"]
    assert p["skills"]["partnering"]["available"] is True  # two dancers
    for v in p["skills"].values():
        assert v["score"] is None or 0 <= v["score"] <= 100
        assert v["basis"]
    assert p["overall"] is not None


def test_profile_with_music_and_late_findings(movement):
    from core.musicality.audio import counts_for
    from core.musicality.timing import timing_report
    beat = 60 / 125
    beats = [round(k * beat - 0.15, 4) for k in range(1, int(10 / beat))]  # music early → dancer late
    grid = {"bpm": 125, "beats": beats, "counts": counts_for(len(beats), 0), "sections": [], "breaks": []}
    t = timing_report(movement, grid)["dancers"][0]
    p = skill_profile(movement, 0, t)
    assert p["music_used"] and p["skills"]["timing"]["available"]
    f = findings(p, t)
    assert f and f[0]["skill"] == "timing" and "after" in f[0]["title"]
    assert "ms" in f[0]["evidence"] and f[0]["drill"]["key"].startswith("drill.")
    assert all(k["key"] for x in f for k in x["knowledge"])


def test_findings_never_cite_unavailable_skills(movement):
    p = skill_profile(movement, 0)
    for f in findings(p, None, limit=10):
        assert p["skills"][f["skill"]]["available"]
    assert all(s["score"] >= 70 for s in strengths(p))
    assert len(weakest(p, 3)) <= 3
