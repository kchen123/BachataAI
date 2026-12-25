"""PASO Pulse: validation/sanitising, filters, scene, digest (incl. LLM fallback), admin-only CRUD, saves. Offline."""

import datetime as dt

import pytest

from test_security import app, db, login, users, video  # noqa: F401  (fixtures)

from core.pulse import feed
from core.pulse import service as svc

D = dt.date(2026, 12, 8)


# ── Validation ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "ftp://x.org/a", "//evil.com", "http://",
                                 "https://ex ample.com", "vbscript:x", "file:///etc/passwd"])
def test_rejects_non_http_urls(url):
    assert feed.valid_url(url) is None
    assert feed.validate_item({"kind": "news", "title": "t", "url": url})[1]


def test_accepts_http_urls_and_cleans_text():
    assert feed.valid_url(" https://example.com/a?b=1 ") == "https://example.com/a?b=1"
    d, err = feed.validate_item({"kind": "song", "title": " Hi\x00\x07 ", "url": "HTTP://x.org", "tags": "Sensual, #Dominican!, sensual",
                                 "bpm": "128", "summary": "a" * 3000})
    assert not err and d["title"] == "Hi" and d["tags"] == ["sensual", "dominican"] and d["bpm"] == 128.0
    assert len(d["summary"]) == 1500


def test_item_rules():
    assert feed.validate_item({"kind": "rumour", "title": "x"})[1]
    assert feed.validate_item({"kind": "news", "title": "  "})[1]
    assert feed.validate_item({"kind": "event", "title": "Congress"})[1] == "events need an event_date"
    assert feed.validate_item({"kind": "event", "title": "C", "event_date": "31/12/2026"})[1]
    assert feed.validate_item({"kind": "song", "title": "S", "bpm": 400})[1]
    assert feed.validate_item({"status": "live"}, partial=True)[1]
    assert feed.validate_item({"summary": "ok"}, partial=True) == ({"summary": "ok"}, None)


# ── Filters, scene, digest ───────────────────────────────────────────────────

ITEMS = [
    {"id": 1, "kind": "event", "title": "Winter Congress", "event_date": "2026-12-20", "location": "Madrid", "tags": ["congress"], "created_at": "2026-12-05"},
    {"id": 2, "kind": "event", "title": "Past Social", "event_date": "2026-12-01", "tags": [], "created_at": "2026-11-01"},
    {"id": 3, "kind": "song", "title": "Slow One", "bpm": 118, "tags": ["sensual"], "created_at": "2026-12-07"},
    {"id": 4, "kind": "song", "title": "Fast One", "bpm": 150, "tags": ["dominican"], "created_at": "2026-10-01"},
    {"id": 5, "kind": "tip", "title": "Count the 1", "summary": "Find the downbeat.", "tags": [], "created_at": "2026-09-01"},
    {"id": 6, "kind": "event", "title": "Next Week Social", "event_date": "2026-12-10", "tags": [], "created_at": "2026-11-30"},
]


def test_filters():
    assert [i["id"] for i in feed.filter_items(ITEMS, upcoming=True, today=D)] == [6, 1]
    assert [i["id"] for i in feed.filter_items(ITEMS, kind="song")] == [3, 4]
    assert [i["id"] for i in feed.filter_items(ITEMS, tag="SENSUAL")] == [3]
    assert [i["id"] for i in feed.filter_items(ITEMS, q="madrid")] == [1]
    assert [i["id"] for i in feed.filter_items(ITEMS, saved_ids={4, 5})] == [4, 5]
    assert feed.filter_items(ITEMS, saved_ids=set()) == []
    assert feed.tag_counts(ITEMS)[0] == {"tag": "congress", "count": 1}


def _analyses(bpms, sections=("derecho",), breaks=0):
    return [{"bpm": b, "sections": list(sections), "breaks": breaks} for b in bpms]


def test_scene_and_practice_range():
    sc = feed.scene(_analyses([120, 122, 124, 126, 128, 130], sections=("intro", "derecho", "mambo"), breaks=1))
    assert sc["songs"] == 6 and sc["median_bpm"] == 125.0
    assert sc["practice_range"] == {"low": 114, "high": 136}
    assert {b["band"]: b["count"] for b in sc["tempo_bands"]}["medium"] == 6
    assert sc["sections"][0]["songs"] == 6 and sc["songs_with_breaks"] == 6
    assert feed.in_range(ITEMS[2], sc["practice_range"]) and not feed.in_range(ITEMS[3], sc["practice_range"])
    assert not feed.in_range(ITEMS[0], sc["practice_range"])


def test_scene_empty_is_safe():
    sc = feed.scene([])
    assert sc["songs"] == 0 and sc["median_bpm"] is None and sc["practice_range"] is None and sc["avg_breaks"] is None
    assert not feed.in_range(ITEMS[2], None)


def test_digest_is_deterministic():
    sc = feed.scene(_analyses([116, 120]))
    a, b = feed.digest(ITEMS, sc, D), feed.digest(ITEMS, sc, D)
    assert a == b and a["polished"] is False
    assert a["new"] == [1, 3] and a["upcoming"] == [6, 1] and a["songs_in_range"] == [3] and a["tip"] == 5
    assert "Winter Congress (2026-12-20, Madrid)" in a["text"] and "Slow One" in a["text"] and "Tip: Count the 1" in a["text"]
    empty = feed.digest([], feed.scene([]), D)
    assert "No new items" in empty["text"] and "Analyse a song" in empty["text"]


class _GW:
    def __init__(self, text=None, fail=False, available=True):
        self.text, self.fail, self.available, self.calls = text, fail, available, []

    def complete(self, system, messages, **kw):
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("down")
        return type("R", (), {"text": self.text})()


def test_polish_uses_fast_tier_and_falls_back():
    gw = _GW("Nice prose.")
    assert svc.polish("plain", gw, 1) == ("Nice prose.", True)
    assert gw.calls[0]["tier"] == "fast" and gw.calls[0]["feature"] == "pulse_digest"
    assert svc.polish("plain", _GW(fail=True), 1) == ("plain", False)
    assert svc.polish("plain", _GW(""), 1) == ("plain", False)
    assert svc.polish("plain", _GW(available=False), 1) == ("plain", False)
    assert svc.polish("plain", None, 1) == ("plain", False)


def test_starter_tips_are_labelled_and_not_duplicated():
    entries = [{"title": "The 8-count", "summary": "Two bars of 4.", "category": "musicality", "tags": ["count"]}]
    t = feed.starter_tips(entries, [])
    assert t[0]["kind"] == "tip" and t[0]["source_name"] == feed.TIP_SOURCE and t[0]["url"] is None
    assert feed.starter_tips(entries, [{"title": "The 8-count", "source_name": feed.TIP_SOURCE}]) == []


# ── API ──────────────────────────────────────────────────────────────────────

ITEM = {"kind": "song", "title": "Test Song", "url": "https://example.com/song", "bpm": 126, "tags": "sensual"}


def test_admin_routes_require_admin(app, users):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    assert c.get("/api/admin/pulse/items").status_code == 403
    assert c.post("/api/admin/pulse/items", json=ITEM).status_code == 403
    assert c.patch("/api/admin/pulse/items/1", json={"title": "x"}).status_code == 403
    assert c.delete("/api/admin/pulse/items/1").status_code == 403
    assert c.post("/api/admin/pulse/seed-tips").status_code == 403
    anon = app.test_client()
    assert anon.post("/api/admin/pulse/items", json=ITEM).status_code in (302, 401, 403)


def test_every_admin_route_calls_require_admin():
    import inspect

    import backend.routers.pulse as p
    names = [name for name, _ in inspect.getmembers(p, inspect.isfunction) if name.startswith("admin_")]
    assert names
    for name, fn in inspect.getmembers(p, inspect.isfunction):
        if name.startswith("admin_"):
            assert "Depends(require_admin)" in inspect.getsource(fn), name


def test_admin_crud_and_user_feed(app, db, users):  # noqa: F811
    admin, alice = app.test_client(), app.test_client()
    login(admin, users["admin"])
    login(alice, users["alice"])
    assert admin.post("/api/admin/pulse/items", json={**ITEM, "url": "javascript:alert(1)"}).status_code == 400
    r = admin.post("/api/admin/pulse/items", json=ITEM)
    assert r.status_code == 201
    item = r.get_json()
    assert item["tags"] == ["sensual"] and item["status"] == "published" and item["created_by"] == users["admin"]["id"]
    ev = admin.post("/api/admin/pulse/items", json={"kind": "event", "title": "Social", "event_date": "2099-01-01"}).get_json()
    draft = admin.post("/api/admin/pulse/items", json={"kind": "news", "title": "Secret", "status": "draft"}).get_json()

    feed_ = alice.get("/api/pulse/items").get_json()
    ids = [i["id"] for i in feed_["items"]]
    assert item["id"] in ids and ev["id"] in ids and draft["id"] not in ids
    assert [i["id"] for i in alice.get("/api/pulse/items?upcoming=1").get_json()["items"]] == [ev["id"]]
    assert alice.get("/api/pulse/items?kind=song&q=test").get_json()["items"][0]["id"] == item["id"]
    assert alice.get("/api/pulse/scene").status_code == 200  # /pulse page is the React app now

    assert admin.patch(f"/api/admin/pulse/items/{ev['id']}", json={"event_date": ""}).status_code == 400
    assert admin.patch(f"/api/admin/pulse/items/{item['id']}", json={"url": "data:x"}).status_code == 400
    up = admin.patch(f"/api/admin/pulse/items/{item['id']}", json={"title": "Renamed", "status": "archived"}).get_json()
    assert up["title"] == "Renamed"
    assert item["id"] not in [i["id"] for i in alice.get("/api/pulse/items").get_json()["items"]]
    assert admin.get("/api/admin/pulse/items").get_json()["items"][0]["id"] == draft["id"]
    assert admin.patch("/api/admin/pulse/items/9999", json={"title": "x"}).status_code == 404
    assert admin.delete(f"/api/admin/pulse/items/{draft['id']}").status_code == 200
    assert admin.delete(f"/api/admin/pulse/items/{draft['id']}").status_code == 404


def test_saves_are_per_user(app, db, users):  # noqa: F811
    admin, alice, bob = app.test_client(), app.test_client(), app.test_client()
    login(admin, users["admin"])
    login(alice, users["alice"])
    login(bob, users["bob"])
    item = admin.post("/api/admin/pulse/items", json=ITEM).get_json()
    draft = admin.post("/api/admin/pulse/items", json={"kind": "news", "title": "D", "status": "draft"}).get_json()
    assert alice.post(f"/api/pulse/items/{item['id']}/save").get_json()["saved"] is True
    alice.post(f"/api/pulse/items/{item['id']}/save")  # idempotent
    assert len(db.t(svc.T_SAVES)) == 1
    assert alice.post(f"/api/pulse/items/{draft['id']}/save").status_code == 404
    assert alice.post("/api/pulse/items/9999/save").status_code == 404
    assert [i["id"] for i in alice.get("/api/pulse/items?saved=1").get_json()["items"]] == [item["id"]]
    assert bob.get("/api/pulse/items?saved=1").get_json()["items"] == []
    assert bob.get("/api/pulse/items").get_json()["items"][0]["saved"] is False
    bob.delete(f"/api/pulse/items/{item['id']}/save")  # bob can't remove alice's save
    assert len(db.t(svc.T_SAVES)) == 1
    alice.delete(f"/api/pulse/items/{item['id']}/save")
    assert alice.get("/api/pulse/items?saved=1").get_json()["items"] == []


def test_scene_and_digest_endpoints(app, db, users):  # noqa: F811
    db.insert("bachata.audio_analyses", user_id=users["alice"]["id"], video_id=None, source="upload", title="Song A",
              bpm=124.0, duration_sec=200.0, count_offset=0, algo_version="x", audio_hash="h",
              result={"sections": [{"kind": "derecho"}, {"kind": "mambo"}], "breaks": [{"start": 1, "end": 2}], "count_confidence": 0.8})
    admin, alice, bob = app.test_client(), app.test_client(), app.test_client()
    login(admin, users["admin"])
    login(alice, users["alice"])
    login(bob, users["bob"])
    admin.post("/api/admin/pulse/items", json=ITEM)
    sc = alice.get("/api/pulse/scene").get_json()
    assert sc["songs"] == 1 and sc["median_bpm"] == 124.0
    assert bob.get("/api/pulse/scene").get_json()["songs"] == 0
    assert alice.get("/api/pulse/items").get_json()["items"][0]["in_practice_range"] is True
    d = alice.get("/api/pulse/digest?polish=1").get_json()  # gateway is offline in tests → deterministic text
    assert d["polished"] is False and "Test Song" in d["text"]


def test_seed_tips_from_knowledge_base(app, db, users):  # noqa: F811
    admin = app.test_client()
    login(admin, users["admin"])
    n = admin.post("/api/admin/pulse/seed-tips").get_json()["added"]
    assert n > 0
    assert admin.post("/api/admin/pulse/seed-tips").get_json()["added"] == 0
    rows = list(db.t(svc.T_ITEMS).values())
    assert all(r["kind"] == "tip" and r["source_name"] == feed.TIP_SOURCE for r in rows)
