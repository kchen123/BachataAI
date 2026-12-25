"""Pure progress maths: per-skill series and trends, practice statistics, goal progress.

No Flask, DB or I/O. Safe with zero or one data point (trend fields are None).
"""

from __future__ import annotations

import datetime as dt

from core.shared.db import as_datetime


def _day(v) -> dt.date | None:
    if isinstance(v, dt.date) and not isinstance(v, dt.datetime):
        return v
    d = as_datetime(v)
    return d.date() if d else None


def series(points: list[dict], skill: str) -> list[dict]:
    """points: [{date, video_id, title, profile}] → sorted [{date, score, value, video_id, title}] for one skill."""
    out = []
    for p in points:
        s = ((p.get("profile") or {}).get("skills") or {}).get(skill)
        if not s or not s.get("available") or s.get("score") is None:
            continue
        d = _day(p.get("date"))
        if not d:
            continue
        out.append({"date": d.isoformat(), "score": float(s["score"]), "value": s.get("value"),
                    "video_id": p.get("video_id"), "title": p.get("title")})
    out.sort(key=lambda x: (x["date"], x["video_id"] or 0))
    return out


def trend(pts: list[dict]) -> dict:
    """Summary of a series: first, latest, best, change and least-squares slope per 30 days."""
    n = len(pts)
    if n == 0:
        return {"n": 0, "first": None, "latest": None, "best": None, "change": None, "per_30_days": None, "direction": None}
    first, latest = pts[0]["score"], pts[-1]["score"]
    best = max(p["score"] for p in pts)
    slope = None
    if n >= 2:
        d0 = dt.date.fromisoformat(pts[0]["date"])
        xs = [(dt.date.fromisoformat(p["date"]) - d0).days for p in pts]
        ys = [p["score"] for p in pts]
        mx, my = sum(xs) / n, sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        if sxx > 0:
            slope = round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx * 30, 2)
    change = round(latest - first, 1) if n >= 2 else None
    ref = slope if slope is not None else change
    direction = None if ref is None else ("up" if ref > 1 else "down" if ref < -1 else "steady")
    return {"n": n, "first": first, "latest": latest, "best": best, "change": change,
            "per_30_days": slope, "direction": direction}


def practice_stats(sessions: list[dict], today: dt.date, weeks: int = 12) -> dict:
    """Heatmap (minutes per day for the last `weeks` weeks), streak, weekly totals."""
    by_day: dict[str, int] = {}
    for s in sessions:
        d = _day(s.get("practiced_on"))
        if d:
            by_day[d.isoformat()] = by_day.get(d.isoformat(), 0) + int(s.get("minutes") or 0)
    start = today - dt.timedelta(days=weeks * 7 - 1)
    start -= dt.timedelta(days=start.weekday())  # align to Monday
    heat = []
    d = start
    while d <= today:
        heat.append({"date": d.isoformat(), "minutes": by_day.get(d.isoformat(), 0)})
        d += dt.timedelta(days=1)
    # streak: consecutive practice days ending today (or yesterday, if today is not logged yet)
    streak, d = 0, today
    if by_day.get(d.isoformat(), 0) <= 0:
        d -= dt.timedelta(days=1)
    while by_day.get(d.isoformat(), 0) > 0:
        streak += 1
        d -= dt.timedelta(days=1)
    week_start = today - dt.timedelta(days=today.weekday())
    weekly = []
    for k in range(7, -1, -1):
        ws = week_start - dt.timedelta(weeks=k)
        total = sum(m for day, m in by_day.items() if ws <= dt.date.fromisoformat(day) < ws + dt.timedelta(days=7))
        weekly.append({"week_start": ws.isoformat(), "minutes": total})
    return {"heatmap": heat, "streak_days": streak, "weekly": weekly,
            "this_week_minutes": weekly[-1]["minutes"], "total_minutes": sum(by_day.values()),
            "days_practised": sum(1 for m in by_day.values() if m > 0)}


def goal_progress(goal: dict, pts: list[dict], today: dt.date) -> dict:
    """Progress towards a target score for one skill, from that skill's series."""
    target = float(goal.get("target") or 0)
    latest = pts[-1]["score"] if pts else None
    created = _day(goal.get("created_at"))
    base_pts = [p for p in pts if created and p["date"] <= created.isoformat()]
    baseline = base_pts[-1]["score"] if base_pts else (pts[0]["score"] if pts else None)
    pct = None
    if latest is not None:
        if latest >= target:
            pct = 100.0
        elif baseline is not None and target > baseline:
            pct = round(max(0.0, min(100.0, (latest - baseline) / (target - baseline) * 100)), 1)
        else:
            pct = round(max(0.0, min(100.0, latest / target * 100)), 1) if target > 0 else None
    deadline = _day(goal.get("deadline"))
    status = goal.get("status") or "active"
    if status == "active":
        if latest is not None and latest >= target:
            status = "achieved"
        elif deadline and deadline < today:
            status = "overdue"
    days_left = (deadline - today).days if deadline else None
    return {"latest": latest, "baseline": baseline, "progress_pct": pct, "computed_status": status,
            "days_left": days_left}
