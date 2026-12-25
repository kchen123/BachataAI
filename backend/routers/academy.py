"""PASO Academy API (owner-only personal data). FastAPI port of the former Flask blueprint core/api/academy.py.

GET  /academy                                                page (now served by the React app)
GET  /api/academy/courses                                    catalog + my enrolment/percent
GET  /api/academy/courses/<course>                           course content outline + my progress
GET  /api/academy/courses/<course>/lessons/<lesson>          full lesson content + my drill states (unlocked only)
POST /api/academy/courses/<course>/enroll
POST /api/academy/lessons/<course>/<lesson>/complete         400 with missing drills if required drills not done
POST /api/academy/drills/<course>/<lesson>/<drill>/attempt   {video_id, dancer?}: graded from pose + musicality
POST /api/academy/drills/<course>/<lesson>/<drill>/selfcheck {note?}: recorded as self_reported
GET  /api/academy/progress                                   all my courses' progress
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.ownership import bad_request, current_user, not_found
from core.academy import catalog, grading, progress, service
from core.adapters.repository import get_repo

router = APIRouter(tags=["academy"])


async def _json_body(request: Request) -> dict:
    """Like Flask's get_json(silent=True) or {}: invalid or non-object bodies read as {}."""
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def _course_or_404(key):
    c = catalog.course(key)
    if not c:
        raise not_found()
    return c


def _lesson_or_404(course_key, lesson_key):
    _course_or_404(course_key)
    ls = catalog.lesson(course_key, lesson_key)
    if not ls:
        raise not_found()
    return ls


def _state(repo, user, course_key):
    enrol = service.enrollment(repo, user["id"], course_key)
    rows = service.progress_rows(repo, user["id"], course_key)
    return enrol, rows, progress.course_state(course_key, rows, bool(enrol))


def _require_unlocked(repo, user, course_key, lesson_key):
    """Auto-enrols on first action; returns (enrolment, rows, unlocked)."""
    enrol = service.enrol(repo, user["id"], course_key)
    rows = service.progress_rows(repo, user["id"], course_key)
    if not progress.lesson_unlocked(course_key, lesson_key, rows, True):
        return enrol, rows, False
    return enrol, rows, True


def _locked():
    return JSONResponse({"error": "this lesson is locked: finish the previous lesson's required drills first"},
                        status_code=403)


def _maybe_finish_course(repo, enrol, course_key, user_id):
    rows = service.progress_rows(repo, user_id, course_key)
    st = progress.course_state(course_key, rows, True)
    if st["complete"]:
        service.mark_course_complete(repo, enrol)
    return st


@router.get("/api/academy/courses")
def courses(user: dict = Depends(current_user)):
    repo = get_repo()
    out = []
    for c in catalog.courses():
        enrol, _, st = _state(repo, user, c["key"])
        out.append({**catalog.summary(c), "enrolled": bool(enrol), "percent": st["percent"],
                    "completed_lessons": st["completed_lessons"], "complete": st["complete"]})
    return {"courses": out}


@router.get("/api/academy/courses/{course_key}")
def course_detail(course_key: str, user: dict = Depends(current_user)):
    _course_or_404(course_key)
    _, _, st = _state(get_repo(), user, course_key)
    return st


@router.get("/api/academy/courses/{course_key}/lessons/{lesson_key}")
def lesson_detail(course_key: str, lesson_key: str, user: dict = Depends(current_user)):
    ls = _lesson_or_404(course_key, lesson_key)
    _, _, st = _state(get_repo(), user, course_key)
    item = next(x for m in st["modules"] for x in m["lessons"] if x["key"] == lesson_key)
    if not item["unlocked"]:
        return _locked()
    states = {d["key"]: d for d in item["drills"]}
    content = {k: ls.get(k) for k in ("key", "title", "module_key", "module_title", "objectives", "explanation",
                                      "key_points", "mistakes", "knowledge")}
    content["drills"] = [{**d, **{k: states[d["key"]][k] for k in ("status", "done", "attempts", "last_attempt", "measurable")}}
                         for d in ls["drills"]]
    return {**content, "unlocked": item["unlocked"], "completed": item["completed"],
            "required_drills_done": item["required_drills_done"], "enrolled": st["enrolled"]}


@router.post("/api/academy/courses/{course_key}/enroll")
def enroll(course_key: str, user: dict = Depends(current_user)):
    _course_or_404(course_key)
    repo = get_repo()
    service.enrol(repo, user["id"], course_key)
    _, _, st = _state(repo, user, course_key)
    return st


@router.post("/api/academy/lessons/{course_key}/{lesson_key}/complete")
def complete_lesson(course_key: str, lesson_key: str, user: dict = Depends(current_user)):
    ls = _lesson_or_404(course_key, lesson_key)
    repo = get_repo()
    enrol, rows, ok = _require_unlocked(repo, user, course_key, lesson_key)
    if not ok:
        return _locked()
    missing = [d["key"] for d in ls["drills"]
               if d.get("required", True) and not progress.drill_state(rows, lesson_key, d["key"])["done"]]
    if missing:
        return JSONResponse({"error": "finish the required drills first", "missing_drills": missing}, status_code=400)
    if not any(r["lesson_key"] == lesson_key and r["status"] == "completed" and not r.get("drill_key") for r in rows):
        service.add_progress(repo, user["id"], course_key, lesson_key, "completed")
    return _maybe_finish_course(repo, enrol, course_key, user["id"])


@router.post("/api/academy/drills/{course_key}/{lesson_key}/{drill_key}/attempt")
def attempt(course_key: str, lesson_key: str, drill_key: str, body: dict = Depends(_json_body),
            user: dict = Depends(current_user)):
    _lesson_or_404(course_key, lesson_key)
    d = catalog.drill(course_key, lesson_key, drill_key)
    if not d:
        raise not_found()
    repo = get_repo()
    try:
        video_id = int(body.get("video_id"))
        dancer = int(body.get("dancer") or 0)
    except (TypeError, ValueError):
        return bad_request("video_id (integer) is required")
    video = repo.get("bachata.videos", video_id)
    if not video or video.get("user_id") != user["id"]:  # own videos only, also for admins
        raise not_found()
    if not catalog.is_measurable(d):
        return bad_request("this drill is a self-check: confirm it with the self-check button")
    enrol, rows, ok = _require_unlocked(repo, user, course_key, lesson_key)
    if not ok:
        return _locked()

    from backend.routers.movement import movement_for_video
    from core.insights.profile import skill_profile
    from core.musicality.service import music_for_video
    from core.musicality.timing import timing_report

    result, _ = movement_for_video(video)
    music = music_for_video(repo, video)
    timing_entry = profile = None
    if result is not None:
        n = len(result.get("dancers") or [])
        if n == 0:
            result = None
        elif not 0 <= dancer < n:
            return bad_request(f"dancer must be between 0 and {n - 1}")
    if result is not None:
        if music:
            dancers = timing_report(result, music).get("dancers") or []
            timing_entry = dancers[dancer] if dancer < len(dancers) else None
        profile = skill_profile(result, dancer, timing_entry)
    graded = grading.grade(d, result, music, timing_entry, profile, dancer)
    graded["video_id"] = video_id
    graded["dancers_available"] = len(result["dancers"]) if result else 0
    service.ensure_started(repo, user["id"], course_key, lesson_key, rows)
    row = service.add_progress(repo, user["id"], course_key, lesson_key, graded["status"], drill_key, video_id, graded)
    st = progress.course_state(course_key, service.progress_rows(repo, user["id"], course_key), True)
    return {"attempt_id": row["id"], "result": graded, "progress": st}


@router.post("/api/academy/drills/{course_key}/{lesson_key}/{drill_key}/selfcheck")
def selfcheck(course_key: str, lesson_key: str, drill_key: str, body: dict = Depends(_json_body),
              user: dict = Depends(current_user)):
    _lesson_or_404(course_key, lesson_key)
    d = catalog.drill(course_key, lesson_key, drill_key)
    if not d:
        raise not_found()
    repo = get_repo()
    enrol, rows, ok = _require_unlocked(repo, user, course_key, lesson_key)
    if not ok:
        return _locked()
    service.ensure_started(repo, user["id"], course_key, lesson_key, rows)
    note = body.get("note")
    rec = {"self_reported": True, "items": [c["label"] for c in d["criteria"]],
           "note": str(note)[:500] if note else None}
    service.add_progress(repo, user["id"], course_key, lesson_key, "self_reported", drill_key, None, rec)
    st = progress.course_state(course_key, service.progress_rows(repo, user["id"], course_key), True)
    return {"status": "self_reported", "progress": st}


@router.get("/api/academy/progress")
def my_progress(user: dict = Depends(current_user)):
    repo = get_repo()
    out = []
    for e in service.enrollments(repo, user["id"]):
        if not catalog.course(e["course_key"]):
            continue
        _, _, st = _state(repo, user, e["course_key"])
        out.append({"course_key": e["course_key"], "title": st["course"]["title"], "percent": st["percent"],
                    "completed_lessons": st["completed_lessons"], "total_lessons": st["total_lessons"],
                    "complete": st["complete"], "started_at": e.get("started_at"), "completed_at": e.get("completed_at")})
    return {"courses": out}
