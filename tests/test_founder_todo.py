"""Founders' to-do list: HTML file parsing/rendering and the admin-only API (fake bucket, no GCS)."""
import pytest

from test_security import app, db, login, users  # noqa: F401  (fixtures)

import backend.routers.todo as todo_router
from core import founder_todo as todo
from core.local_lab.bucket import LocalClient


# ── Pure logic ───────────────────────────────────────────────────────────────

def test_round_trip_keeps_text_done_and_ids():
    items = [{"id": "a1", "text": "Ship <login> & fix", "done": False}, {"id": "b2", "text": "Call Haseeb", "done": True}]
    parsed, changed = todo.parse(todo.render(items))
    assert parsed == items and not changed


def test_rendered_text_is_escaped():
    doc = todo.render([{"id": 'x"><script>', "text": "<script>alert(1)</script>", "done": False}])
    assert "<script>" not in doc


def test_hand_edited_file_without_ids_gets_ids():
    doc = "<ul><li>One</li><li class='done'>Two <b>bold</b></li><li>  </li><li>Three"
    items, changed = todo.parse(doc)
    assert changed
    assert [(i["text"], i["done"]) for i in items] == [("One", False), ("Two bold", True), ("Three", False)]
    assert len({i["id"] for i in items}) == 3


def test_duplicate_ids_are_replaced():
    items, changed = todo.parse('<li data-id="a">x</li><li data-id="a">y</li>')
    assert changed and items[0]["id"] == "a" and items[1]["id"] != "a"


def test_empty_or_missing_file_is_empty_list():
    assert todo.parse(None) == ([], False)
    assert todo.parse("") == ([], False)


def test_add_update_remove():
    items = todo.add([], "  buy   shoes ")
    assert items[0]["text"] == "buy shoes" and items[0]["done"] is False
    iid = items[0]["id"]
    items = todo.update(items, iid, done=True, text="buy dance shoes")
    assert items[0] == {"id": iid, "text": "buy dance shoes", "done": True}
    assert todo.update(items, "nope", done=True) is None
    assert todo.remove(items, "nope") is None
    assert todo.remove(items, iid) == []
    with pytest.raises(ValueError):
        todo.add([], "   ")
    assert len(todo.add([], "x" * 2000)[0]["text"]) == todo.MAX_TEXT


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def bucket(tmp_path, monkeypatch):
    client = LocalClient(tmp_path)
    monkeypatch.setattr(todo_router, "_gcs", lambda: client)
    return tmp_path


def test_admin_can_add_tick_and_delete(app, users, bucket):  # noqa: F811
    c = app.test_client()
    login(c, users["admin"])
    assert c.get("/api/admin/todo").get_json() == {"items": []}
    r = c.post("/api/admin/todo", json={"text": "Record demo"})
    assert r.status_code == 200
    iid = r.get_json()["items"][0]["id"]
    r = c.patch(f"/api/admin/todo/{iid}", json={"done": True})
    assert r.get_json()["items"][0]["done"] is True
    stored = (bucket / todo.BLOB_NAME).read_text(encoding="utf-8")
    assert "Record demo" in stored and 'class="done"' in stored
    assert c.delete(f"/api/admin/todo/{iid}").get_json() == {"items": []}
    assert c.delete(f"/api/admin/todo/{iid}").status_code == 404
    assert c.post("/api/admin/todo", json={"text": " "}).status_code == 400


def test_hand_edit_in_bucket_shows_up(app, users, bucket):  # noqa: F811
    f = bucket / todo.BLOB_NAME
    f.parent.mkdir(parents=True)
    f.write_text("<ul><li>Edited in GCS</li></ul>", encoding="utf-8")
    c = app.test_client()
    login(c, users["admin"])
    items = c.get("/api/admin/todo").get_json()["items"]
    assert [i["text"] for i in items] == ["Edited in GCS"]
    assert items[0]["id"] in f.read_text(encoding="utf-8")  # ids written back, stable on reload
    assert c.get("/api/admin/todo").get_json()["items"] == items


@pytest.mark.parametrize("method,url", [
    ("get", "/api/admin/todo"),
    ("post", "/api/admin/todo"),
    ("patch", "/api/admin/todo/abc"),
    ("delete", "/api/admin/todo/abc"),
])
def test_non_admin_is_refused(app, users, bucket, method, url):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    assert getattr(c, method)(url, json={"text": "x"}).status_code == 403
    assert not (bucket / todo.BLOB_NAME).exists()


# ── Guidelines ───────────────────────────────────────────────────────────────

def test_guidelines_default_then_save(app, users, bucket):  # noqa: F811
    c = app.test_client()
    login(c, users["admin"])
    assert c.get("/api/admin/todo/guidelines").get_json()["html"] == todo.DEFAULT_GUIDELINES
    page = "<h1>Rules</h1><p>Ship small.</p>"
    assert c.put("/api/admin/todo/guidelines", json={"html": page}).status_code == 200
    assert (bucket / todo.GUIDELINES_BLOB).read_text(encoding="utf-8") == page
    assert c.get("/api/admin/todo/guidelines").get_json()["html"] == page
    assert c.put("/api/admin/todo/guidelines", json={"html": "  "}).status_code == 400
    big = "x" * (todo.MAX_GUIDELINES_BYTES + 1)
    assert c.put("/api/admin/todo/guidelines", json={"html": big}).status_code == 400
    # The tasks list is untouched by the guidelines route
    assert c.get("/api/admin/todo").get_json() == {"items": []}


@pytest.mark.parametrize("method", ["get", "put"])
def test_guidelines_non_admin_is_refused(app, users, bucket, method):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    assert getattr(c, method)("/api/admin/todo/guidelines", json={"html": "<p>x</p>"}).status_code == 403
    assert not (bucket / todo.GUIDELINES_BLOB).exists()
