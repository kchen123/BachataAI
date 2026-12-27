"""Founders' to-do list: HTML file parsing/rendering and the admin-only API (fake bucket, no GCS)."""
import pytest

from test_security import app, db, login, users  # noqa: F401  (fixtures)

import backend.routers.todo as todo_router
from core import founder_todo as todo
from core.local_lab.bucket import LocalClient


# ── Pure logic ───────────────────────────────────────────────────────────────

def _t(id, for_, title, desc, done=False):
    return {"id": id, "for": for_, "title": title, "description": desc, "done": done, "text": title}


def test_round_trip_keeps_fields_done_and_ids():
    items = [_t("a1", "KC", "Ship <login> & fix", "before Friday"), _t("b2", "Haseeb", "Call", "", True)]
    doc = todo.render(items)
    assert "<table" in doc and "<li" not in doc
    parsed, changed = todo.parse(doc)
    assert parsed == items and not changed


def test_rendered_text_is_escaped():
    doc = todo.render([_t('x"><script>', "<script>", "<script>alert(1)</script>", "<img onerror=x>")])
    assert "<script>" not in doc and "<img" not in doc


def test_hand_edited_table_rows():
    doc = """<table><thead><tr><th>For</th><th>Title</th><th>Description</th></tr></thead><tbody>
      <tr><td>haseeb</td><td>Pose <b>run</b></td><td>end to end</td></tr>
      <tr class="done"><td></td><td>Only title</td></tr>
      <tr><td>KC</td><td></td><td></td></tr>
    </tbody></table>"""
    items, changed = todo.parse(doc)
    assert changed  # ids filled in
    assert [(i["for"], i["title"], i["description"], i["done"]) for i in items] == [
        ("Haseeb", "Pose run", "end to end", False), ("", "Only title", "", True)]


def test_old_list_format_is_upgraded():
    doc = "<ul><li data-id='a'>Haseeb: animation</li><li data-id='b' class='done'>Two <b>bold</b></li><li> </li><li>Three"
    items, changed = todo.parse(doc)
    assert changed  # rewritten once as a table
    assert [(i["for"], i["title"], i["done"]) for i in items] == [
        ("Haseeb", "animation", False), ("", "Two bold", True), ("", "Three", False)]
    assert items[0]["id"] == "a"
    again, changed2 = todo.parse(todo.render(items))
    assert again == items and not changed2


def test_duplicate_ids_are_replaced():
    items, changed = todo.parse('<tr data-id="a"><td></td><td>x</td></tr><tr data-id="a"><td></td><td>y</td></tr>')
    assert changed and items[0]["id"] == "a" and items[1]["id"] != "a"


def test_empty_or_missing_file_is_empty_list():
    assert todo.parse(None) == ([], False)
    assert todo.parse("") == ([], False)
    assert todo.parse(todo.render([])) == ([], False)


def test_add_update_remove():
    items = todo.add([], "  buy   shoes ", "size 9", "haseeb")
    assert (items[0]["title"], items[0]["description"], items[0]["for"], items[0]["done"]) == (
        "buy shoes", "size 9", "Haseeb", False)
    iid = items[0]["id"]
    items = todo.update(items, iid, done=True, title="buy dance shoes", for_="KC")
    assert items[0] == _t(iid, "KC", "buy dance shoes", "size 9", True)
    items = todo.update(items, iid, description="")
    assert items[0]["description"] == "" and items[0]["title"] == "buy dance shoes"
    assert todo.update(items, "nope", done=True) is None
    assert todo.remove(items, "nope") is None
    assert todo.remove(items, iid) == []
    with pytest.raises(ValueError):
        todo.add([], "   ")
    with pytest.raises(ValueError):
        todo.update(items, iid, title=" ")
    assert len(todo.add([], "x" * 2000)[0]["title"]) == todo.MAX_TEXT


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
    r = c.post("/api/admin/todo", json={"title": "Record demo", "description": "60 s clip", "for": "KC"})
    assert r.status_code == 200
    item = r.get_json()["items"][0]
    assert (item["title"], item["description"], item["for"], item["text"]) == ("Record demo", "60 s clip", "KC", "Record demo")
    iid = item["id"]
    r = c.patch(f"/api/admin/todo/{iid}", json={"done": True})
    assert r.get_json()["items"][0]["done"] is True
    stored = (bucket / todo.BLOB_NAME).read_text(encoding="utf-8")
    assert "Record demo" in stored and "60 s clip" in stored and 'class="done"' in stored
    # The earlier request shape still works
    assert c.post("/api/admin/todo", json={"text": "old client"}).get_json()["items"][1]["title"] == "old client"
    c.delete(f"/api/admin/todo/{c.get('/api/admin/todo').get_json()['items'][1]['id']}")
    assert c.delete(f"/api/admin/todo/{iid}").get_json() == {"items": []}
    assert c.delete(f"/api/admin/todo/{iid}").status_code == 404
    assert c.post("/api/admin/todo", json={"title": " "}).status_code == 400


def test_hand_edit_in_bucket_shows_up(app, users, bucket):  # noqa: F811
    f = bucket / todo.BLOB_NAME
    f.parent.mkdir(parents=True)
    f.write_text("<table><tr><td>KC</td><td>Edited in GCS</td><td>by hand</td></tr></table>", encoding="utf-8")
    c = app.test_client()
    login(c, users["admin"])
    items = c.get("/api/admin/todo").get_json()["items"]
    assert [(i["for"], i["title"], i["description"]) for i in items] == [("KC", "Edited in GCS", "by hand")]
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


# ── Regression: saved files must not be served from cache ────────────────────

def test_saves_set_no_store(app, users, monkeypatch):  # noqa: F811
    """The bucket is publicly readable, so GCS caches objects for up to an hour by default;
    without no-store, saved tasks/guidelines didn't show up (stale reads)."""
    uploads = []

    class Blob:
        def __init__(self, name):
            self.name, self.cache_control = name, None

        def exists(self):
            return False

        def upload_from_string(self, data, content_type=None):
            uploads.append((self.name, self.cache_control))

    class Bucket:
        def blob(self, name):
            return Blob(name)

    class Client:
        def bucket(self, name):
            return Bucket()

    monkeypatch.setattr(todo_router, "_gcs", lambda: Client())
    c = app.test_client()
    login(c, users["admin"])
    assert c.post("/api/admin/todo", json={"title": "x"}).status_code == 200
    assert c.put("/api/admin/todo/guidelines", json={"html": "<p>x</p>"}).status_code == 200
    assert uploads == [(todo.BLOB_NAME, "no-store"), (todo.GUIDELINES_BLOB, "no-store")]


# ── Multi-line descriptions (one dot point per line) ─────────────────────────

def test_description_keeps_one_point_per_line():
    items = todo.add([], "t", "• one\n\n  • two  \n• <three>")
    assert items[0]["description"] == "• one\n• two\n• <three>"
    doc = todo.render(items)
    assert "• one<br>• two<br>• &lt;three&gt;" in doc
    assert todo.parse(doc)[0] == items


def test_hand_edited_description_breaks():
    doc = """<table><tr><td>KC</td><td>T</td><td>first
      line continues<br>second<ul><li>third</li><li>fourth</li></ul></td></tr></table>"""
    items, _ = todo.parse(doc)
    assert items[0]["description"] == "first line continues\nsecond\n• third\n• fourth"
    assert items[0]["title"] == "T"


# ── Pop-up pages (whole HTML files, no deploy to change) ─────────────────────

def test_pages_read_and_write_their_own_files(app, users, bucket):  # noqa: F811
    c = app.test_client()
    login(c, users["admin"])
    assert c.get("/api/admin/todo/pages/tasks").get_json()["html"] == todo.DEFAULT_GUIDELINES
    page = "<!DOCTYPE html><ul><li>dot one</li><li>dot two</li></ul><script>/* tick boxes */</script>"
    assert c.put("/api/admin/todo/pages/tasks", json={"html": page}).status_code == 200
    assert (bucket / todo.TASKS_PAGE_BLOB).read_text(encoding="utf-8") == page
    assert c.get("/api/admin/todo/pages/tasks").get_json()["html"] == page
    # The page is stored as given: the structured list file is untouched and not rewritten
    assert not (bucket / todo.BLOB_NAME).exists()
    c.put("/api/admin/todo/pages/guidelines", json={"html": "<p>g</p>"})
    assert c.get("/api/admin/todo/guidelines").get_json()["html"] == "<p>g</p>"
    assert c.get("/api/admin/todo/pages/../db").status_code == 404
    assert c.get("/api/admin/todo/pages/secrets").status_code == 404
    assert c.put("/api/admin/todo/pages/secrets", json={"html": "x"}).status_code == 404
    assert c.put("/api/admin/todo/pages/tasks", json={"html": " "}).status_code == 400


@pytest.mark.parametrize("method", ["get", "put"])
def test_pages_non_admin_is_refused(app, users, bucket, method):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    assert getattr(c, method)("/api/admin/todo/pages/tasks", json={"html": "<p>x</p>"}).status_code == 403
    assert not (bucket / todo.TASKS_PAGE_BLOB).exists()
