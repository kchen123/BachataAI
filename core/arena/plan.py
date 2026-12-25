"""Competition preparation plan: week-by-week themes to the competition date (pure)."""

from __future__ import annotations

import datetime as dt

PLAN_VERSION = "paso.arena.plan.v1"
MAX_WEEKS = 16
DEFAULT_FOCUS = ["timing", "musicality", "variety"]
LEVEL_MINUTES = {"beginner": 90, "improver": 120, "intermediate": 150, "advanced": 180}


def _d(v) -> dt.date | None:
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def competition_plan(today, comp_date, focus_skills: list[str] | None, drills_by_skill: dict[str, list[dict]],
                     level: str | None = None, role: str | None = None, done_weeks: list[int] | None = None) -> dict:
    t, c = _d(today), _d(comp_date)
    if not t or not c:
        return {"version": PLAN_VERSION, "error": "competition date missing or invalid", "weeks": []}
    days = (c - t).days
    if days < 0:
        return {"version": PLAN_VERSION, "days_left": days, "weeks": [], "error": "the competition date has passed"}
    focus = [s for s in (focus_skills or []) if s] or list(DEFAULT_FOCUS)
    n = max(1, min(MAX_WEEKS, -(-max(days, 1) // 7)))
    done = set(done_weeks or [])
    minutes = LEVEL_MINUTES.get(level or "", 120)
    weeks = []
    for i in range(n):
        start = t + dt.timedelta(days=7 * i)
        last = i == n - 1
        end = c if last else min(c, start + dt.timedelta(days=6))  # the final week runs to the competition day
        if last and n > 1:
            theme, kind = "taper", "Taper and mock finals: short, confident runs; rest before the day"
        elif i >= n - 2 and n > 2:
            theme, kind = "random_music", "Unknown music: random songs and surprise breaks every session"
        else:
            theme = focus[i % len(focus)]
            kind = f"Focus: {theme.replace('_', ' ')}"
        drills = [{"key": d["key"], "title": d["title"], "summary": d.get("summary", "")}
                  for d in (drills_by_skill.get(theme) or drills_by_skill.get("musicality") or [])[:2]]
        mock = 2 if i >= n - 2 else 1
        weeks.append({"index": i, "start": start.isoformat(), "end": end.isoformat(), "theme": theme, "title": kind,
                      "drills": drills, "mock_rounds": mock, "practice_minutes": minutes if not last else minutes // 2,
                      "done": i in done,
                      "goal": (f"Record {mock} mock J&J round{'s' if mock > 1 else ''} in Arena and compare scores"
                               + (f" as {role}" if role in ('lead', 'follow') else ""))})
    return {"version": PLAN_VERSION, "days_left": days, "competition_date": c.isoformat(), "focus_skills": focus,
            "weeks": weeks, "progress": round(len(done & set(range(n))) / n, 2),
            "note": "A practice plan generated from your weakest measured skills and the PASO drill library."}
