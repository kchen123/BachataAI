"""Repertoire persistence (generic repository operations only)."""

from __future__ import annotations

from core.repertoire import library, srs
from core.shared.db import as_datetime, decode_row, utcnow

T_MOVES = "bachata.repertoire_moves"
T_INST = "bachata.move_instances"
T_REV = "bachata.repertoire_reviews"


def _by_id(rows):
    return sorted(rows, key=lambda r: r["id"])


def list_moves(repo, user_id: int) -> list[dict]:
    return _by_id(repo.select(T_MOVES, {"user_id": user_id}))


def find_move(repo, user_id: int, move_key: str) -> dict | None:
    rows = repo.select(T_MOVES, {"user_id": user_id, "move_key": move_key})
    return rows[0] if rows else None


def add_move(repo, user_id: int, cols: dict, status: str = "learning", notes: str | None = None) -> tuple[dict, bool]:
    """(row, created). Enforces one entry per (user, move_key)."""
    existing = find_move(repo, user_id, cols["move_key"])
    if existing:
        return existing, False
    row = repo.add(T_MOVES, {**cols, "user_id": user_id, "status": status, "notes": notes,
                             "practice_count": 0, "interval_days": 1.0, "ease": 2.5,
                             "created_at": utcnow()})
    return row, True


def instances_for_move(repo, move_id: int) -> list[dict]:
    return sorted(repo.select(T_INST, {"repertoire_move_id": move_id}), key=lambda r: (r["video_id"], r["start_sec"]))


def instances_for_video(repo, user_id: int, video_id: int) -> list[dict]:
    return sorted(repo.select(T_INST, {"user_id": user_id, "video_id": video_id}), key=lambda r: r["start_sec"])


def add_instance(repo, user_id: int, move: dict, video_id: int, data: dict) -> dict:
    return repo.add(T_INST, {**data, "user_id": user_id, "repertoire_move_id": move["id"], "video_id": video_id,
                             "created_at": utcnow()})


def delete_move(repo, move_id: int):
    # The database cascades; delete children explicitly too so every backend behaves the same.
    for r in repo.select(T_INST, {"repertoire_move_id": move_id}):
        repo.delete(T_INST, r["id"])
    for r in repo.select(T_REV, {"repertoire_move_id": move_id}):
        repo.delete(T_REV, r["id"])
    repo.delete(T_MOVES, move_id)


def review(repo, move: dict, q: int) -> dict:
    now = utcnow()
    sch = srs.schedule(q, move.get("interval_days") or 1.0, move.get("ease") or 2.5, move.get("practice_count") or 0, now)
    repo.add(T_REV, {"user_id": move["user_id"], "repertoire_move_id": move["id"], "rating": q, "created_at": now})
    return repo.update(T_MOVES, move["id"], {**sch, "practice_count": (move.get("practice_count") or 0) + 1,
                                             "last_practiced_at": now})


def public_move(repo, row: dict, with_instances: bool = True) -> dict:
    out = library.enrich(decode_row(row))
    now = utcnow()
    out["due"] = srs.is_due(as_datetime(row.get("next_review_at")), now)
    if with_instances:
        inst = instances_for_move(repo, row["id"])
        out["instances"] = [public_instance(i) for i in inst]
    return out


def public_instance(row: dict) -> dict:
    out = decode_row(row)
    out["studio_url"] = library.studio_link(row["video_id"], row["start_sec"], row.get("end_sec"))
    return out


def last_activity(repo, move: dict):
    """Latest of last practice and newest tag of this move."""
    times = [as_datetime(move.get("last_practiced_at"))]
    times += [as_datetime(i.get("created_at")) for i in repo.select(T_INST, {"repertoire_move_id": move["id"]})]
    times = [t for t in times if t]
    return max(times) if times else None


def due_and_neglected(repo, user_id: int) -> dict:
    now = utcnow()
    due, neglected = [], []
    for m in list_moves(repo, user_id):
        if srs.is_due(as_datetime(m.get("next_review_at")), now):
            due.append(public_move(repo, m, with_instances=False))
        msg = srs.neglect_message(m["name"], last_activity(repo, m), as_datetime(m.get("created_at")), now)
        if msg:
            neglected.append({"id": m["id"], "name": m["name"], "message": msg})
    due.sort(key=lambda m: (m.get("next_review_at") or "", m["id"]))
    return {"due": due, "neglected": neglected}


def review_dates(repo, user_id: int):
    out = []
    for r in repo.select(T_REV, {"user_id": user_id}):
        d = as_datetime(r.get("created_at"))
        if d:
            out.append(d.date())
    return out
