"""Progress persistence: snapshot capture (skill profile per video), practice log, goals.

Repository-level only (generic add/get/select/update/delete), no Flask.
"""

from __future__ import annotations

import datetime as dt

from core.insights.profile import PROFILE_VERSION, SKILL_LABELS
from core.shared.db import as_datetime, clean_text, decode_row, to_jsonb, utcnow

T_SNAP = "bachata.progress_snapshots"
T_PRACTICE = "bachata.practice_sessions"
T_GOALS = "bachata.user_goals"
SOURCE = "skill_profile"
SYNC_LIMIT = 30
SKILLS = tuple(SKILL_LABELS)


def _iso(v):
    d = as_datetime(v)
    return d.isoformat() if d else None


# ── Snapshots ────────────────────────────────────────────────────────────────

def snapshots(repo, user_id: int, current_only: bool = True) -> list[dict]:
    rows = [decode_row(r, ("metrics",)) for r in repo.select(T_SNAP, {"user_id": user_id})]
    if current_only:
        rows = [r for r in rows if r.get("version") == PROFILE_VERSION and r.get("source") == SOURCE]
    return sorted(rows, key=lambda r: r["id"])


def snapshot_for(repo, user_id: int, video_id: int) -> dict | None:
    rows = [decode_row(r, ("metrics",)) for r in repo.select(T_SNAP, {"user_id": user_id, "video_id": video_id,
                                                                       "source": SOURCE, "version": PROFILE_VERSION})]
    return rows[0] if rows else None


def build_metrics(video: dict, result: dict, music: dict | None, timing: dict | None, previous: dict | None = None) -> dict:
    """Snapshot JSON: one skill profile per dancer plus a small timing summary. Pure."""
    from core.insights.profile import skill_profile
    dancers = []
    for i in range(len(result.get("dancers", []))):
        t = timing["dancers"][i] if timing and i < len(timing.get("dancers", [])) else None
        dancers.append(skill_profile(result, i, t))
    prev = (previous or {}).get("metrics") or {}
    dancer = prev.get("dancer", 0) if prev.get("dancer_set") else 0
    dancer = dancer if dancer < len(dancers) else 0
    return {
        "video_title": video.get("title"),
        "video_date": _iso(video.get("created_at")),
        "dancers": dancers,
        "dancer": dancer,
        "dancer_set": bool(prev.get("dancer_set")),
        "music_used": bool(music),
        "bpm": (music or {}).get("bpm"),
        "timing": [{k: d.get(k) for k in ("dancer", "available", "median_offset_ms", "spread_ms", "on_beat_ratio", "score")}
                   for d in (timing or {}).get("dancers", [])],
    }


def needs_capture(existing: dict | None, music_available: bool) -> bool:
    if not existing:
        return True
    m = existing.get("metrics") or {}
    return music_available and not m.get("music_used")


def capture_for_video(repo, video: dict, force: bool = False) -> dict | None:
    """Compute and store (upsert) the snapshot for one video. None if the video has no pose analysis."""
    from backend.routers.movement import movement_for_video
    from core.musicality.service import music_for_video
    from core.musicality.timing import timing_report

    existing = snapshot_for(repo, video["user_id"], video["id"])
    music = music_for_video(repo, video)
    if not force and not needs_capture(existing, bool(music)):
        return existing
    result, _ = movement_for_video(video)
    if result is None or not result.get("dancers"):
        return None
    timing = timing_report(result, music) if music else None
    metrics = build_metrics(video, result, music, timing, existing)
    data = {"metrics": to_jsonb(metrics), "captured_at": utcnow().isoformat()}
    if existing:
        row = repo.update(T_SNAP, existing["id"], data)
    else:
        row = repo.add(T_SNAP, {"user_id": video["user_id"], "video_id": video["id"], "source": SOURCE,
                                "version": PROFILE_VERSION, **data})
    return decode_row(row, ("metrics",))


def sync_user(repo, user_id: int, limit: int = SYNC_LIMIT) -> dict:
    """Capture snapshots for the user's analysed videos that don't have a current one (bounded)."""
    videos = [v for v in repo.select("bachata.videos", {"user_id": user_id}) if v.get("has_pose")]
    videos.sort(key=lambda v: v["id"])
    captured, skipped, failed, pending = [], 0, [], 0
    from core.musicality.service import music_for_video
    for v in videos:
        existing = snapshot_for(repo, user_id, v["id"])
        if not needs_capture(existing, bool(music_for_video(repo, v))):
            skipped += 1
            continue
        if len(captured) + len(failed) >= limit:
            pending += 1
            continue
        try:
            snap = capture_for_video(repo, v, force=True)
        except Exception as e:  # one bad pose file must not stop the sync
            failed.append({"video_id": v["id"], "error": type(e).__name__})
            continue
        if snap:
            captured.append(v["id"])
        else:
            failed.append({"video_id": v["id"], "error": "no pose analysis"})
    return {"videos_with_pose": len(videos), "captured": captured, "up_to_date": skipped,
            "failed": failed, "remaining": pending}


def chosen_dancer(metrics: dict, role: str | None = None) -> int:
    dancers = metrics.get("dancers") or []
    if not dancers:
        return 0
    if metrics.get("dancer_set"):
        return min(int(metrics.get("dancer", 0)), len(dancers) - 1)
    if role in ("lead", "follow"):
        for d in dancers:
            if d.get("role") == role:
                return d["dancer"]
    return 0


def points(repo, user_id: int, role: str | None = None) -> list[dict]:
    """[{date, video_id, title, dancer, profile}] for the user's current snapshots."""
    out = []
    for s in snapshots(repo, user_id):
        m = s.get("metrics") or {}
        if not m.get("dancers"):
            continue
        i = chosen_dancer(m, role)
        out.append({"date": m.get("video_date") or s.get("captured_at"), "video_id": s["video_id"],
                    "title": m.get("video_title"), "dancer": i, "dancers": len(m["dancers"]),
                    "music_used": m.get("music_used"), "profile": m["dancers"][i], "snapshot_id": s["id"]})
    out.sort(key=lambda p: (str(p["date"] or ""), p["video_id"]))
    return out


def set_dancer(repo, snap: dict, dancer: int) -> dict:
    m = dict(snap.get("metrics") or {})
    if not 0 <= dancer < len(m.get("dancers") or []):
        raise ValueError("dancer out of range")
    m["dancer"], m["dancer_set"] = dancer, True
    return decode_row(repo.update(T_SNAP, snap["id"], {"metrics": to_jsonb(m)}), ("metrics",))


# ── Practice log ─────────────────────────────────────────────────────────────

def parse_date(v, default: dt.date | None = None) -> dt.date | None:
    if v in (None, ""):
        return default
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def validate_practice(body: dict, today: dt.date) -> tuple[dict, str | None]:
    d = parse_date(body.get("practiced_on"), today)
    if d is None:
        return {}, "practiced_on must be a date (YYYY-MM-DD)"
    if d > today + dt.timedelta(days=1) or d < today - dt.timedelta(days=3650):
        return {}, "practiced_on is out of range"
    try:
        minutes = int(body.get("minutes"))
    except (TypeError, ValueError):
        return {}, "minutes must be a whole number"
    if not 1 <= minutes <= 600:
        return {}, "minutes must be between 1 and 600"
    return {"practiced_on": d.isoformat(), "minutes": minutes, "focus": clean_text(body.get("focus"), 80),
            "notes": clean_text(body.get("notes"), 2000)}, None


def practice_sessions(repo, user_id: int) -> list[dict]:
    rows = [decode_row(r) for r in repo.select(T_PRACTICE, {"user_id": user_id})]
    return sorted(rows, key=lambda r: (str(r.get("practiced_on")), r["id"]), reverse=True)


def week_minutes(repo, user_id: int, today: dt.date) -> int:
    start = today - dt.timedelta(days=today.weekday())
    return sum(int(r.get("minutes") or 0) for r in practice_sessions(repo, user_id)
               if (parse_date(r.get("practiced_on")) or dt.date.min) >= start)


# ── Goals ────────────────────────────────────────────────────────────────────

GOAL_STATUSES = ("active", "achieved", "dropped")


def validate_goal(body: dict, partial: bool = False) -> tuple[dict, str | None]:
    out = {}
    if "skill_key" in body or not partial:
        if body.get("skill_key") not in SKILLS:
            return {}, f"skill_key must be one of {', '.join(SKILLS)}"
        out["skill_key"] = body["skill_key"]
    if "target" in body or not partial:
        try:
            target = float(body.get("target"))
        except (TypeError, ValueError):
            return {}, "target must be a number from 1 to 100"
        if not 1 <= target <= 100:
            return {}, "target must be a number from 1 to 100"
        out["target"] = round(target, 1)
    if "deadline" in body:
        if body["deadline"] in (None, ""):
            out["deadline"] = None
        else:
            d = parse_date(body["deadline"])
            if d is None:
                return {}, "deadline must be a date (YYYY-MM-DD)"
            out["deadline"] = d.isoformat()
    if "status" in body:
        if body["status"] not in GOAL_STATUSES:
            return {}, f"status must be one of {', '.join(GOAL_STATUSES)}"
        out["status"] = body["status"]
    if "note" in body:
        out["note"] = clean_text(body.get("note"), 500)
    return out, None


def goals(repo, user_id: int) -> list[dict]:
    return sorted((decode_row(r) for r in repo.select(T_GOALS, {"user_id": user_id})), key=lambda r: r["id"])
