"""Musicality persistence (repository-level, no Flask). One row per analysed song per user."""

from __future__ import annotations

from core.musicality import audio
from core.shared.db import clean_text, decode_row, to_jsonb

T = "bachata.audio_analyses"


def _rows(repo, **filters) -> list[dict]:
    return sorted(repo.select(T, filters), key=lambda r: r["id"], reverse=True)


def latest_for_video(repo, user_id: int, video_id: int) -> dict | None:
    rows = [r for r in _rows(repo, user_id=user_id, video_id=video_id) if r.get("algo_version") == audio.ALGO_VERSION]
    return decode(rows[0]) if rows else None


def find_by_hash(repo, user_id: int, h: str) -> dict | None:
    rows = [r for r in _rows(repo, user_id=user_id, audio_hash=h) if r.get("algo_version") == audio.ALGO_VERSION]
    return decode(rows[0]) if rows else None


def list_for_user(repo, user_id: int) -> list[dict]:
    return [summary(decode(r)) for r in _rows(repo, user_id=user_id)]


def save(repo, user_id: int, video_id: int | None, source: str, title: str | None, h: str, result: dict) -> dict:
    row = repo.add(T, {
        "user_id": user_id, "video_id": video_id, "source": source, "title": clean_text(title, 200),
        "audio_hash": h, "algo_version": result["algo_version"], "duration_sec": result["duration_sec"],
        "bpm": result["bpm"], "count_offset": 0, "result": to_jsonb(result),
    })
    return decode(row)


def decode(row: dict | None) -> dict | None:
    return decode_row(row, ("result",))


def summary(row: dict) -> dict:
    keep = ("id", "video_id", "source", "title", "bpm", "duration_sec", "count_offset", "algo_version", "created_at")
    out = {k: row.get(k) for k in keep}
    res = row.get("result") or {}
    out["breaks"] = len(res.get("breaks") or [])
    out["sections"] = [s["kind"] for s in res.get("sections") or []]
    out["count_confidence"] = res.get("count_confidence")
    return out


def compact_for(row: dict) -> dict:
    out = audio.compact(row.get("result") or {}, int(row.get("count_offset") or 0))
    out.update({"id": row["id"], "title": row.get("title"), "video_id": row.get("video_id")})
    return out


def full_for(row: dict) -> dict:
    res = dict(row.get("result") or {})
    res["counts"] = audio.counts_for(len(res.get("beats") or []), int(res.get("one_index", 0)), int(row.get("count_offset") or 0))
    return {**summary(row), "result": res}


def music_for_video(repo, video: dict) -> dict | None:
    """Compact beat grid for a video (owner's analysis), or None. Used by Coach, Arena, Progress, Academy."""
    row = latest_for_video(repo, video["user_id"], video["id"])
    return compact_for(row) if row else None
