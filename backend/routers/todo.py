"""Founders' shared to-do list (admin only), stored as an HTML file in GCS.

GET    /api/admin/todo             {items: [{id, for, title, description, done, text}]}   (text = title)
POST   /api/admin/todo             {title, description?, for?}       add a task ("text" accepted for title)
PATCH  /api/admin/todo/{item_id}   {done?, title?, description?, for?}   tick / edit
DELETE /api/admin/todo/{item_id}
GET    /api/admin/todo/guidelines  {html}            the guidelines page (a default until saved)
PUT    /api/admin/todo/guidelines  {html}            replace it

The file (gs://<bucket>/founders/todo.html) can also be edited by hand; see core/founder_todo.py.
"""
import threading

from fastapi import APIRouter, Body, Depends, HTTPException

from backend.deps import require_admin
from core import founder_todo as todo
from core.adapters.storage import BUCKET_NAME, _get_client as _gcs

router = APIRouter(prefix="/api/admin/todo", tags=["todo"], dependencies=[Depends(require_admin)])

_lock = threading.Lock()  # one writer at a time within this instance


def _blob():
    return _gcs().bucket(BUCKET_NAME).blob(todo.BLOB_NAME)


def _load() -> list[dict]:
    blob = _blob()
    doc = blob.download_as_text(encoding="utf-8") if blob.exists() else ""
    items, changed = todo.parse(doc)
    if changed:
        _save(items)
    return items


def _save(items: list[dict]) -> None:
    _blob().upload_from_string(todo.render(items), content_type="text/html; charset=utf-8")


def _reply(items):
    return {"items": items}


@router.get("")
def list_items():
    with _lock:
        return _reply(_load())


@router.post("")
def add_item(body: dict = Body(default_factory=dict)):
    with _lock:
        try:
            items = todo.add(_load(), body.get("title", body.get("text")),
                             body.get("description") or "", body.get("for") or "")
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        _save(items)
        return _reply(items)


@router.get("/guidelines")
def get_guidelines():
    blob = _gcs().bucket(BUCKET_NAME).blob(todo.GUIDELINES_BLOB)
    doc = blob.download_as_text(encoding="utf-8") if blob.exists() else todo.DEFAULT_GUIDELINES
    return {"html": doc}


@router.put("/guidelines")
def put_guidelines(body: dict = Body(default_factory=dict)):
    try:
        doc = todo.clean_guidelines(body.get("html"))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    with _lock:
        _gcs().bucket(BUCKET_NAME).blob(todo.GUIDELINES_BLOB).upload_from_string(
            doc, content_type="text/html; charset=utf-8")
    return {"html": doc}


@router.patch("/{item_id}")
def update_item(item_id: str, body: dict = Body(default_factory=dict)):
    with _lock:
        try:
            items = todo.update(_load(), item_id, done=body.get("done"),
                                title=body.get("title", body.get("text")),
                                description=body.get("description"), for_=body.get("for"))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        if items is None:
            raise HTTPException(status_code=404, detail="not found")
        _save(items)
        return _reply(items)


@router.delete("/{item_id}")
def delete_item(item_id: str):
    with _lock:
        items = todo.remove(_load(), item_id)
        if items is None:
            raise HTTPException(status_code=404, detail="not found")
        _save(items)
        return _reply(items)
