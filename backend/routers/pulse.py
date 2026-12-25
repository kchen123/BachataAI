"""PASO Pulse API (FastAPI port of the former Flask blueprint core/api/pulse.py).

GET    /pulse                               page (now served by the React app)
GET    /api/pulse/items?kind=&tag=&q=&upcoming=1&saved=1
POST   /api/pulse/items/<id>/save           save for later
DELETE /api/pulse/items/<id>/save
GET    /api/pulse/scene                     tempo/sections summary of the user's analysed songs
GET    /api/pulse/digest?polish=1           weekly digest (deterministic; optional LLM polish)
GET    /api/admin/pulse/items               admin: all items incl. drafts/archived
POST   /api/admin/pulse/items               admin: create
PATCH  /api/admin/pulse/items/<id>          admin: edit
DELETE /api/admin/pulse/items/<id>          admin: delete
POST   /api/admin/pulse/seed-tips           admin: add evergreen tips from PASO's own knowledge base (labelled)
"""

import datetime as dt

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from backend.deps import require_admin
from backend.ownership import bad_request, current_user, not_found
from core.adapters.repository import get_repo
from core.pulse import feed
from core.pulse import service as svc

router = APIRouter(tags=["pulse"])


async def _json_body(request: Request) -> dict:
    """Like Flask's get_json(silent=True) or {}: invalid or non-object bodies read as {}."""
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def _today():
    return dt.date.today()


def _scene(repo, user_id):
    from core.musicality.service import list_for_user
    return feed.scene(list_for_user(repo, user_id))


@router.get("/api/pulse/items")
def items(kind: str | None = None, tag: str | None = None, q: str | None = None,
          upcoming: str | None = None, saved: str | None = None, user: dict = Depends(current_user)):
    repo = get_repo()
    kind = kind if kind in feed.KINDS else None
    published = svc.all_items(repo)
    saved_ids = svc.saved_ids(repo, user["id"])
    rows = feed.filter_items(published, kind=kind, tag=tag or None, q=(q or "")[:100],
                             upcoming=upcoming == "1", saved_ids=saved_ids if saved == "1" else None,
                             today=_today())
    rng = _scene(repo, user["id"]).get("practice_range")
    out = [{**r, "saved": r["id"] in saved_ids, "in_practice_range": feed.in_range(r, rng)} for r in rows[:300]]
    return {"items": out, "tags": feed.tag_counts(published), "practice_range": rng}


def _published_or_404(item_id):
    it = svc.get_item(get_repo(), item_id)
    if not it or it.get("status") != "published":
        raise not_found()
    return it


@router.post("/api/pulse/items/{item_id}/save")
def save(item_id: int, user: dict = Depends(current_user)):
    _published_or_404(item_id)
    svc.save(get_repo(), user["id"], item_id)
    return {"id": item_id, "saved": True}


@router.delete("/api/pulse/items/{item_id}/save")
def unsave(item_id: int, user: dict = Depends(current_user)):
    svc.unsave(get_repo(), user["id"], item_id)
    return {"id": item_id, "saved": False}


@router.get("/api/pulse/scene")
def scene(user: dict = Depends(current_user)):
    return _scene(get_repo(), user["id"])


@router.get("/api/pulse/digest")
def digest(polish: str | None = None, user: dict = Depends(current_user)):
    repo = get_repo()
    gw = None
    if polish == "1":
        from core.llm.gateway import db_usage_sink, get_gateway
        gw = get_gateway(db_usage_sink(repo))
    return svc.digest_for(repo, user["id"], _today(), gw)


# ── Admin (every route depends on require_admin: 403 for non-admins) ─────────

@router.get("/api/admin/pulse/items")
def admin_list(admin_id: int = Depends(require_admin)):
    rows = svc.all_items(get_repo(), include_unpublished=True)
    return {"items": sorted(rows, key=lambda r: r["id"], reverse=True)}


@router.post("/api/admin/pulse/items")
def admin_create(body: dict = Depends(_json_body), admin_id: int = Depends(require_admin)):
    data, err = feed.validate_item(body)
    if err:
        return bad_request(err)
    return JSONResponse(jsonable_encoder(svc.create_item(get_repo(), data, admin_id)), status_code=201)


@router.patch("/api/admin/pulse/items/{item_id}")
def admin_update(item_id: int, body: dict = Depends(_json_body), admin_id: int = Depends(require_admin)):
    repo = get_repo()
    cur = svc.get_item(repo, item_id)
    if not cur:
        raise not_found()
    data, err = feed.validate_item(body, partial=True)
    if err:
        return bad_request(err)
    if data.get("kind", cur["kind"]) == "event" and not data.get("event_date", cur.get("event_date")):
        return bad_request("events need an event_date")
    if not data:
        return cur
    return svc.update_item(repo, item_id, data)


@router.delete("/api/admin/pulse/items/{item_id}")
def admin_delete(item_id: int, admin_id: int = Depends(require_admin)):
    repo = get_repo()
    if not svc.get_item(repo, item_id):
        raise not_found()
    for s in repo.select(svc.T_SAVES, {"item_id": item_id}):
        repo.delete(svc.T_SAVES, s["id"])
    repo.delete(svc.T_ITEMS, item_id)
    return {"deleted": item_id}


@router.post("/api/admin/pulse/seed-tips")
def admin_seed_tips(admin_id: int = Depends(require_admin)):
    from core.knowledge import base
    repo = get_repo()
    entries = base.all_entries("musicality") + base.all_entries("technique")
    new = feed.starter_tips(entries, svc.all_items(repo, include_unpublished=True))
    for d in new:
        svc.create_item(repo, d, admin_id)
    return {"added": len(new)}
