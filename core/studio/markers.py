"""Timeline markers and notes: validation and shaping (no Flask, no DB)."""

from __future__ import annotations

from core.shared.db import as_float, clean_text

KINDS = ("note", "highlight", "mistake", "drill", "loop", "move")
MAX_PER_VIDEO = 500
MAX_VIDEO_SEC = 6 * 3600


def validate(body: dict, partial: bool = False) -> tuple[dict, str | None]:
    """Return (columns, error). With partial=True only the given fields are validated."""
    out: dict = {}
    if not isinstance(body, dict):
        return {}, "expected a JSON object"
    if "t_sec" in body or not partial:
        t = as_float(body.get("t_sec"), 0, MAX_VIDEO_SEC)
        if t is None:
            return {}, "t_sec must be a time in seconds"
        out["t_sec"] = round(t, 3)
    if "t_end_sec" in body:
        if body["t_end_sec"] in (None, ""):
            out["t_end_sec"] = None
        else:
            te = as_float(body.get("t_end_sec"), 0, MAX_VIDEO_SEC)
            if te is None:
                return {}, "t_end_sec must be a time in seconds"
            out["t_end_sec"] = round(te, 3)
    if "kind" in body or not partial:
        kind = body.get("kind") or "note"
        if kind not in KINDS:
            return {}, f"kind must be one of {', '.join(KINDS)}"
        out["kind"] = kind
    if "label" in body or not partial:
        out["label"] = clean_text(body.get("label"), 120)
    if "note" in body or not partial:
        out["note"] = clean_text(body.get("note"), 4000)
    start = out.get("t_sec")
    end = out.get("t_end_sec")
    if start is not None and end is not None and end <= start:
        return {}, "t_end_sec must be after t_sec"
    return out, None


def sort_markers(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (r.get("t_sec") or 0, r.get("id") or 0))


def to_public(row: dict) -> dict:
    keep = ("id", "video_id", "t_sec", "t_end_sec", "kind", "label", "note", "created_at", "updated_at")
    out = {k: row.get(k) for k in keep}
    for k in ("created_at", "updated_at"):
        if out[k] is not None and not isinstance(out[k], str):
            out[k] = out[k].isoformat()
    return out
