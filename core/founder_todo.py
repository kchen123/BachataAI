"""Founders' shared to-do list, stored as one plain HTML file (GCS: founders/todo.html).

The file is the source of truth, so it can be edited by hand without a deploy:
each item is an <li> inside the list; class="done" marks it ticked. data-id is
added automatically to items that lack one. Pure logic only (no GCS, no FastAPI).
"""
from __future__ import annotations

import html
import secrets
from html.parser import HTMLParser

BLOB_NAME = "founders/todo.html"
MAX_TEXT = 500
MAX_ITEMS = 500

_HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>PASO founders to-do</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 40rem; margin: 2rem auto; padding: 0 1rem; }
  li { margin: .35rem 0; }
  li.done { text-decoration: line-through; color: #888; }
</style>
</head>
<body>
<h1>PASO founders to-do</h1>
<!-- One <li> per task. Add class="done" to tick it off. The app keeps data-id. -->
<ul id="todo">
"""
_TAIL = """</ul>
</body>
</html>
"""


def new_id() -> str:
    return secrets.token_hex(4)


class _ItemParser(HTMLParser):
    """Collect the text of every top-level <li> (nested tags contribute their text)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[dict] = []
        self._depth = 0
        self._cur: dict | None = None

    def handle_starttag(self, tag, attrs):
        if tag != "li":
            return
        self._depth += 1
        if self._depth == 1:
            a = dict(attrs)
            classes = (a.get("class") or "").split()
            done = "done" in classes or a.get("data-done") in ("1", "true", "")
            self._cur = {"id": (a.get("data-id") or "").strip(), "text": "", "done": done}

    def handle_endtag(self, tag):
        if tag != "li" or self._depth == 0:
            return
        self._depth -= 1
        if self._depth == 0:
            self._close()

    def handle_data(self, data):
        if self._cur is not None:
            self._cur["text"] += data

    def _close(self):
        cur, self._cur = self._cur, None
        if cur is None:
            return
        cur["text"] = " ".join(cur["text"].split())
        if cur["text"]:
            self.items.append(cur)

    def close(self):
        super().close()
        if self._cur is not None:  # unclosed <li> at end of file
            self._depth = 0
            self._close()


def parse(doc: str | None) -> tuple[list[dict], bool]:
    """Items from the HTML, and whether ids had to be filled in (file should be rewritten)."""
    p = _ItemParser()
    p.feed(doc or "")
    p.close()
    seen: set[str] = set()
    changed = False
    for it in p.items:
        if not it["id"] or it["id"] in seen:
            it["id"] = new_id()
            changed = True
        seen.add(it["id"])
    return p.items, changed


def render(items: list[dict]) -> str:
    rows = []
    for it in items:
        cls = ' class="done"' if it.get("done") else ""
        rows.append(f'  <li data-id="{html.escape(it["id"], quote=True)}"{cls}>{html.escape(it["text"])}</li>\n')
    return _HEAD + "".join(rows) + _TAIL


def clean_text(text) -> str:
    """Single-line, trimmed, length-capped; ValueError if empty."""
    t = " ".join(str(text or "").split())[:MAX_TEXT]
    if not t:
        raise ValueError("text is required")
    return t


def add(items: list[dict], text) -> list[dict]:
    if len(items) >= MAX_ITEMS:
        raise ValueError("the list is full")
    return [*items, {"id": new_id(), "text": clean_text(text), "done": False}]


def update(items: list[dict], item_id: str, *, done=None, text=None) -> list[dict] | None:
    """None if no item has that id."""
    out, found = [], False
    for it in items:
        if it["id"] == item_id:
            found = True
            it = dict(it)
            if done is not None:
                it["done"] = bool(done)
            if text is not None:
                it["text"] = clean_text(text)
        out.append(it)
    return out if found else None


def remove(items: list[dict], item_id: str) -> list[dict] | None:
    out = [it for it in items if it["id"] != item_id]
    return out if len(out) != len(items) else None


# ── Guidelines: a free-form HTML page shown next to the tasks ────────────────

GUIDELINES_BLOB = "founders/guidelines.html"
MAX_GUIDELINES_BYTES = 200_000

DEFAULT_GUIDELINES = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>PASO founders guidelines</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 48rem; margin: 1.5rem auto; padding: 0 1rem; line-height: 1.5; }
</style>
</head>
<body>
</body>
</html>
"""


def clean_guidelines(doc) -> str:
    """The HTML as given; ValueError if empty or too large."""
    if not isinstance(doc, str) or not doc.strip():
        raise ValueError("html is required")
    if len(doc.encode("utf-8")) > MAX_GUIDELINES_BYTES:
        raise ValueError("guidelines are too large")
    return doc
