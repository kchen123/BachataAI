"""Academy persistence (generic repository operations only)."""

from __future__ import annotations

from core.shared.db import decode_row, to_jsonb, utcnow

T_ENROL = "bachata.academy_enrollments"
T_PROG = "bachata.academy_progress"


def enrollment(repo, user_id: int, course_key: str) -> dict | None:
    rows = repo.select(T_ENROL, {"user_id": user_id, "course_key": course_key})
    return decode_row(sorted(rows, key=lambda r: r["id"])[0]) if rows else None


def enrollments(repo, user_id: int) -> list[dict]:
    return [decode_row(r) for r in repo.select(T_ENROL, {"user_id": user_id})]


def enrol(repo, user_id: int, course_key: str) -> dict:
    return enrollment(repo, user_id, course_key) or decode_row(repo.add(T_ENROL, {"user_id": user_id, "course_key": course_key}))


def mark_course_complete(repo, enrol_row: dict):
    if not enrol_row.get("completed_at"):
        repo.update(T_ENROL, enrol_row["id"], {"completed_at": utcnow()})


def progress_rows(repo, user_id: int, course_key: str) -> list[dict]:
    rows = repo.select(T_PROG, {"user_id": user_id, "course_key": course_key})
    return sorted((decode_row(r, ("attempt_result",)) for r in rows), key=lambda r: r["id"])


def add_progress(repo, user_id: int, course_key: str, lesson_key: str, status: str,
                 drill_key: str | None = None, video_id: int | None = None, result: dict | None = None) -> dict:
    data = {"user_id": user_id, "course_key": course_key, "lesson_key": lesson_key, "status": status}
    if drill_key:
        data["drill_key"] = drill_key
    if video_id:
        data["video_id"] = video_id
    if result is not None:
        data["attempt_result"] = to_jsonb(result)
    return decode_row(repo.add(T_PROG, data), ("attempt_result",))


def ensure_started(repo, user_id: int, course_key: str, lesson_key: str, rows: list[dict]):
    if not any(r.get("lesson_key") == lesson_key and r["status"] in ("started", "completed") and not r.get("drill_key") for r in rows):
        add_progress(repo, user_id, course_key, lesson_key, "started")
