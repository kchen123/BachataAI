"""Course progress from the user's academy_progress rows (pure).

Row kinds (status): 'started' / 'completed' (lesson-level, drill_key NULL);
drill attempts 'passed' / 'not_passed' / 'incomplete' / 'self_check'; 'self_reported' (dancer confirmed).
A drill is done when it has a measured pass or a self-report (shown differently in the UI).
A lesson unlocks when the previous lesson's required drills are done.
"""

from __future__ import annotations

from core.academy import catalog

ATTEMPT_STATUSES = ("passed", "not_passed", "incomplete", "self_check")


def _ts(r):
    return str(r.get("created_at") or ""), r.get("id") or 0


def drill_state(rows: list[dict], lesson_key: str, drill_key: str) -> dict:
    mine = sorted((r for r in rows if r.get("lesson_key") == lesson_key and r.get("drill_key") == drill_key), key=_ts)
    attempts = [r for r in mine if r["status"] in ATTEMPT_STATUSES]
    passed = any(r["status"] == "passed" for r in attempts)
    self_rep = any(r["status"] == "self_reported" for r in mine)
    status = "passed" if passed else "self_reported" if self_rep else ("attempted" if attempts else "not_started")
    last = attempts[-1] if attempts else None
    return {"status": status, "done": passed or self_rep, "attempts": len(attempts),
            "last_attempt": {"id": last["id"], "status": last["status"], "video_id": last.get("video_id"),
                             "result": last.get("attempt_result"), "at": last.get("created_at")} if last else None}


def required_done(rows: list[dict], lesson: dict) -> bool:
    req = [d for d in lesson["drills"] if d.get("required", True)]
    return all(drill_state(rows, lesson["key"], d["key"])["done"] for d in req)


def course_state(course_key: str, rows: list[dict], enrolled: bool) -> dict:
    c = catalog.course(course_key)
    ls = catalog.lessons(course_key)
    modules, prev_ok, done_count = [], True, 0
    by_module: dict[str, list] = {}
    for i, lesson in enumerate(ls):
        lrows = [r for r in rows if r.get("lesson_key") == lesson["key"]]
        completed = any(r["status"] == "completed" and not r.get("drill_key") for r in lrows)
        started = completed or bool(lrows)
        req_ok = required_done(rows, lesson)
        drills = [{"key": d["key"], "title": d["title"], "required": d.get("required", True),
                   "measurable": catalog.is_measurable(d), **drill_state(rows, lesson["key"], d["key"])}
                  for d in lesson["drills"]]
        unlocked = i == 0 or prev_ok  # unenrolled users can preview; any action auto-enrols
        if completed:
            done_count += 1
        by_module.setdefault(lesson["module_key"], []).append({
            "key": lesson["key"], "title": lesson["title"], "index": i, "unlocked": unlocked,
            "started": started, "completed": completed, "required_drills_done": req_ok, "drills": drills})
        prev_ok = req_ok or completed
    for m in c["modules"]:
        items = by_module.get(m["key"], [])
        modules.append({"key": m["key"], "title": m["title"], "lessons": items,
                        "completed": sum(1 for x in items if x["completed"]), "total": len(items)})
    total = len(ls)
    return {"course": catalog.summary(c), "enrolled": enrolled, "modules": modules,
            "completed_lessons": done_count, "total_lessons": total,
            "percent": round(100 * done_count / total, 1) if total else 0.0,
            "complete": total > 0 and done_count == total}


def lesson_unlocked(course_key: str, lesson_key: str, rows: list[dict], enrolled: bool) -> bool:
    st = course_state(course_key, rows, enrolled)
    for m in st["modules"]:
        for x in m["lessons"]:
            if x["key"] == lesson_key:
                return x["unlocked"]
    return False
