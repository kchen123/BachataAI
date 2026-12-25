"""Knowledge base API (read-only, any logged-in user).

GET /api/knowledge/search?q=&category=&skill=&limit=
GET /api/knowledge/entry/<key>          entry + related drills and errors
GET /api/knowledge/moves                the move taxonomy (Repertoire, Coach, Academy)
"""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from backend.deps import require_login
from core.knowledge import base as kb

router = APIRouter(tags=["knowledge"], dependencies=[Depends(require_login)])


def _int(raw: str | None, default: int) -> int:
    try:
        return int(raw) if raw is not None else default
    except ValueError:
        return default


@router.get("/api/knowledge/search")
def search(q: str = "", category: str | None = None, skill: str | None = None, limit: str | None = None):
    cat = category or None
    if cat and cat not in kb.CATEGORIES:
        return JSONResponse({"error": "unknown category"}, status_code=400)
    n = max(1, min(_int(limit, 8), 100))
    res = kb.search(q, category=cat, limit=n, skill=skill or None)
    return {"results": res, "version": kb.version()}


@router.get("/api/knowledge/entry/{key:path}")
def entry(key: str):
    e = kb.get(key)
    if not e:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"entry": e, "related": kb.related(key)}


@router.get("/api/knowledge/moves")
def moves():
    return {"moves": kb.moves(), "version": kb.version()}
