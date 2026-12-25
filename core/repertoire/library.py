"""Library entries: validation, KB enrichment, instance validation. Pure."""

from __future__ import annotations

import re

from core.knowledge import base as kb
from core.shared.db import as_float, clean_text

STATUSES = ("learning", "comfortable", "mastered")
SOURCES = ("manual", "suggested")
MAX_SEC = 6 * 3600
MAX_INSTANCE_SEC = 600


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s[:60]


def resolve_move(body: dict) -> tuple[dict | None, str | None]:
    """{move_key} for a KB move or {name, style?} for a custom move → columns for a new row."""
    key = (body.get("move_key") or "").strip()
    if key and not key.startswith("custom:"):
        e = kb.get(key)
        if not e or e["category"] != "move":
            return None, "unknown move"
        return {"move_key": key, "name": e["title"], "style": ",".join(e.get("style") or []) or None}, None
    name = clean_text(body.get("name"), 120) or (key[7:].replace("-", " ") if key.startswith("custom:") else None)
    if not name:
        return None, "give a move_key from the knowledge base or a name for a custom move"
    s = slug(name)
    if not s:
        return None, "name must contain letters or digits"
    return {"move_key": "custom:" + s, "name": name, "style": clean_text(body.get("style"), 60)}, None


def enrich(row: dict) -> dict:
    out = dict(row)
    e = kb.get(row["move_key"]) if not row["move_key"].startswith("custom:") else None
    out["custom"] = e is None
    out["family"] = e.get("family") if e else "custom"
    out["level"] = e.get("level") if e else None
    out["styles"] = e.get("style") if e else ([row["style"]] if row.get("style") else [])
    out["summary"] = e.get("summary") if e else None
    out["points"] = e.get("points") if e else []
    out["drills"] = [{"key": d["key"], "title": d["title"]} for d in kb.related(row["move_key"]) if d["category"] == "drill"] if e else []
    return out


def validate_instance(body: dict) -> tuple[dict, str | None]:
    start = as_float(body.get("start_sec"), 0, MAX_SEC)
    if start is None:
        return {}, "start_sec must be a time in seconds"
    out = {"start_sec": round(start, 3), "end_sec": None}
    if body.get("end_sec") not in (None, ""):
        end = as_float(body.get("end_sec"), 0, MAX_SEC)
        if end is None or end <= start:
            return {}, "end_sec must be after start_sec"
        if end - start > MAX_INSTANCE_SEC:
            return {}, "a tagged move can be at most 10 minutes long"
        out["end_sec"] = round(end, 3)
    src = body.get("source") or "manual"
    if src not in SOURCES:
        return {}, "source must be manual or suggested"
    out["source"] = src
    conf = body.get("confidence")
    if conf is not None:
        c = as_float(conf, 0, 1)
        if c is None:
            return {}, "confidence must be between 0 and 1"
        out["confidence"] = round(c, 3)
    out["note"] = clean_text(body.get("note"), 1000)
    return out, None


def studio_link(video_id: int, start: float, end: float | None) -> str:
    if end is not None:
        return f"/studio?open={video_id}&a={start:g}&b={end:g}"
    return f"/studio?open={video_id}&t={start:g}"
