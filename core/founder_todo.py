"""Founders' shared task table, stored as one plain HTML file (GCS: founders/todo.html).

The file is the source of truth, so it can be edited by hand without a deploy.
One <tr> per task in the table body, with three cells in order: For, Title, Description.
In the description, <br> starts a new line (one dot point per line); <ul><li> also works.
class="done" on the <tr> marks it ticked. data-id is added automatically to rows that
lack one. The older list format (<li>Haseeb: text</li>) is still read, so earlier files keep
working. Pure logic only (no GCS, no FastAPI).
"""
from __future__ import annotations

import html
import re
import secrets
from html.parser import HTMLParser

BLOB_NAME = "founders/todo.html"
PEOPLE = ("KC", "Haseeb")
MAX_TEXT = 500          # title
MAX_DESCRIPTION = 4000
MAX_FOR = 40
MAX_ITEMS = 500

_HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>PASO tasks</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 60rem; margin: 2rem auto; padding: 0 1rem; }
  table { border-collapse: collapse; width: 100%; }
  th, td { text-align: left; vertical-align: top; padding: .4rem .6rem; border-bottom: 1px solid #ddd; }
  tr.done td { text-decoration: line-through; color: #888; }
</style>
</head>
<body>
<h1>PASO tasks</h1>
<!-- One <tr> per task: For, Title, Description. Add class="done" to tick it off. In a description,
     <br> starts a new line (one dot point per line). The app keeps data-id. -->
<table id="tasks">
<thead><tr><th>For</th><th>Title</th><th>Description</th></tr></thead>
<tbody>
"""
_TAIL = """</tbody>
</table>
</body>
</html>
"""

_PREFIX = re.compile(r"^\s*(" + "|".join(PEOPLE) + r")\s*:\s*(.+)$", re.I | re.S)


def new_id() -> str:
    return secrets.token_hex(4)


def _norm(s: str) -> str:
    return " ".join((s or "").split())


def _person(value: str) -> str:
    """Canonical spelling for known people ("haseeb" -> "Haseeb"); other values kept as given."""
    v = _norm(value)[:MAX_FOR]
    for p in PEOPLE:
        if v.lower() == p.lower():
            return p
    return v


def _lines(s: str) -> str:
    """Multi-line text (a description): each line trimmed, blank lines dropped."""
    return "\n".join(line for line in (_norm(x) for x in (s or "").splitlines()) if line)


def _item(item_id: str, for_: str, title: str, description: str, done: bool) -> dict:
    title = _norm(title)[:MAX_TEXT]
    return {"id": item_id, "for": _person(for_), "title": title,
            "description": _lines(description)[:MAX_DESCRIPTION], "done": bool(done),
            "text": title}  # "text": the earlier field name, kept for compatibility


class _Parser(HTMLParser):
    """Rows of the task table (<tr> with <td> cells) and legacy <li> items."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[dict] = []
        self._row: dict | None = None    # current <tr>: id, done, cells
        self._cell: list[str] | None = None
        self._li: dict | None = None
        self._li_depth = 0

    @staticmethod
    def _flags(attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        done = "done" in classes or a.get("data-done") in ("1", "true", "")
        return (a.get("data-id") or "").strip(), done

    def handle_starttag(self, tag, attrs):
        if self._cell is not None and tag in ("br", "li", "p", "div"):
            # Line breaks inside a cell: <br>, and list items / paragraphs each on their own line
            self._cell.append("\n• " if tag == "li" else "\n")
            return
        if tag == "tr":
            self._end_row()
            item_id, done = self._flags(attrs)
            self._row = {"id": item_id, "done": done, "cells": []}
        elif tag == "td" and self._row is not None:
            self._end_cell()
            self._cell = []
        elif tag == "th":
            self._end_cell()
        elif tag == "li" and self._row is None:
            self._li_depth += 1
            if self._li_depth == 1:
                item_id, done = self._flags(attrs)
                self._li = {"id": item_id, "done": done, "text": ""}

    def handle_endtag(self, tag):
        if tag == "td":
            self._end_cell()
        elif tag in ("tr", "tbody", "table"):
            self._end_row()
        elif tag == "li" and self._li_depth and self._row is None:
            self._li_depth -= 1
            if self._li_depth == 0:
                self._end_li()

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data.replace("\r", " ").replace("\n", " "))  # source newlines are spaces
        elif self._li is not None:
            self._li["text"] += data

    def _end_cell(self):
        if self._cell is not None and self._row is not None:
            self._row["cells"].append("".join(self._cell))
        self._cell = None

    def _end_row(self):
        self._end_cell()
        row, self._row = self._row, None
        if not row or not row["cells"]:
            return  # header row (<th> only) or empty
        cells = row["cells"] + ["", "", ""]
        it = _item(row["id"], cells[0], cells[1], cells[2], row["done"])
        if it["title"] or it["description"]:
            self.items.append(it)

    def _end_li(self):
        li, self._li = self._li, None
        text = _norm(li["text"])
        if not text:
            return
        m = _PREFIX.match(text)
        for_, title = (m.group(1), m.group(2)) if m else ("", text)
        self.items.append(_item(li["id"], for_, title, "", li["done"]))

    def close(self):
        super().close()
        self._end_row()
        if self._li is not None:
            self._li_depth = 0
            self._end_li()


def parse(doc: str | None) -> tuple[list[dict], bool]:
    """Tasks from the HTML, and whether the file should be rewritten (ids filled in, or old format)."""
    p = _Parser()
    p.feed(doc or "")
    p.close()
    seen: set[str] = set()
    changed = "<li" in (doc or "").lower() and bool(p.items)  # upgrade the old list format once
    for it in p.items:
        if not it["id"] or it["id"] in seen:
            it["id"] = new_id()
            changed = True
        seen.add(it["id"])
    return p.items, changed


def render(items: list[dict]) -> str:
    esc = html.escape
    rows = []
    for it in items:
        cls = ' class="done"' if it.get("done") else ""
        rows.append(
            f'  <tr data-id="{esc(it["id"], quote=True)}"{cls}>'
            f'<td>{esc(it.get("for") or "")}</td><td>{esc(it.get("title") or "")}</td>'
            f'<td>{"<br>".join(esc(x) for x in (it.get("description") or "").splitlines())}</td></tr>\n')
    return _HEAD + "".join(rows) + _TAIL


def clean_text(text) -> str:
    """Title: single-line, trimmed, length-capped; ValueError if empty."""
    t = _norm(str(text or ""))[:MAX_TEXT]
    if not t:
        raise ValueError("title is required")
    return t


def add(items: list[dict], title, description="", for_="") -> list[dict]:
    if len(items) >= MAX_ITEMS:
        raise ValueError("the list is full")
    return [*items, _item(new_id(), str(for_ or ""), clean_text(title), str(description or ""), False)]


def update(items: list[dict], item_id: str, *, done=None, title=None, description=None, for_=None) -> list[dict] | None:
    """None if no task has that id."""
    out, found = [], False
    for it in items:
        if it["id"] == item_id:
            found = True
            it = _item(
                it["id"],
                str(for_) if for_ is not None else it["for"],
                clean_text(title) if title is not None else it["title"],
                str(description) if description is not None else it["description"],
                bool(done) if done is not None else it["done"],
            )
        out.append(it)
    return out if found else None


def remove(items: list[dict], item_id: str) -> list[dict] | None:
    out = [it for it in items if it["id"] != item_id]
    return out if len(out) != len(items) else None


# ── Guidelines: a free-form HTML page shown next to the tasks ────────────────

GUIDELINES_BLOB = "founders/guidelines.html"
TASKS_PAGE_BLOB = "founders/tasks.html"
# Pop-up tabs shown as whole HTML pages (name -> object in the bucket)
PAGES = {"tasks": TASKS_PAGE_BLOB, "guidelines": GUIDELINES_BLOB}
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
