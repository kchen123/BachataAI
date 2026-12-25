"""Pulse persistence (pulse_items, pulse_saves) and the optional LLM polish of the digest."""

from __future__ import annotations

import datetime as dt

from core.pulse import feed
from core.shared.db import decode_row, to_jsonb

T_ITEMS = "bachata.pulse_items"
T_SAVES = "bachata.pulse_saves"
JSON_COLS = ("tags",)


def _row(r: dict) -> dict:
    r = decode_row(r, JSON_COLS)
    r["tags"] = r.get("tags") or []
    if r.get("event_date") is not None:
        r["event_date"] = str(r["event_date"])[:10]
    return r


def all_items(repo, include_unpublished: bool = False) -> list[dict]:
    rows = [_row(r) for r in repo.select(T_ITEMS, {})]
    return rows if include_unpublished else [r for r in rows if r.get("status") == "published"]


def get_item(repo, item_id: int) -> dict | None:
    r = repo.get(T_ITEMS, item_id)
    return _row(r) if r else None


def create_item(repo, data: dict, user_id: int) -> dict:
    data = {**data, "status": data.get("status") or "published", "created_by": user_id}
    if "tags" in data:
        data["tags"] = to_jsonb(data["tags"])
    return _row(repo.add(T_ITEMS, data))


def update_item(repo, item_id: int, data: dict) -> dict:
    if "tags" in data:
        data = {**data, "tags": to_jsonb(data["tags"])}
    return _row(repo.update(T_ITEMS, item_id, data))


def saved_ids(repo, user_id: int) -> set[int]:
    return {r["item_id"] for r in repo.select(T_SAVES, {"user_id": user_id})}


def save(repo, user_id: int, item_id: int) -> None:
    if not repo.select(T_SAVES, {"user_id": user_id, "item_id": item_id}):
        repo.add(T_SAVES, {"user_id": user_id, "item_id": item_id})


def unsave(repo, user_id: int, item_id: int) -> None:
    for r in repo.select(T_SAVES, {"user_id": user_id, "item_id": item_id}):
        repo.delete(T_SAVES, r["id"])


DIGEST_SYSTEM = ("You edit a short weekly newsletter for Latin dancers. Rewrite the given digest into friendly, concise prose "
                 "(max 120 words). Use ONLY the facts given: do not add events, songs, dates, names or numbers.")


def polish(text: str, gateway, user_id: int | None) -> tuple[str, bool]:
    """Ask the LLM (fast tier) to rewrite the digest. Falls back to the deterministic text on any failure."""
    if not gateway or not getattr(gateway, "available", False):
        return text, False
    try:
        res = gateway.complete(DIGEST_SYSTEM, [{"role": "user", "content": text}], tier="fast", max_tokens=400,
                               feature="pulse_digest", user_id=user_id)
        out = (res.text or "").strip()
        return (out, True) if out else (text, False)
    except Exception:
        return text, False


def digest_for(repo, user_id: int, today: dt.date, gateway=None) -> dict:
    from core.musicality.service import list_for_user
    sc = feed.scene(list_for_user(repo, user_id))
    d = feed.digest(all_items(repo), sc, today)
    d["text"], d["polished"] = polish(d["text"], gateway, user_id)
    return d
