"""Spaced repetition (SM-2 style) for practising moves. Pure functions.

rating 0–5 (or again=1, hard=3, good=4, easy=5):
  < 3  → lapse: interval back to 1 day, ease −0.2
  3    → hard: interval × 1.2 (at least 1 day)
  4–5  → first success 1 day, second 3 days (easy 4), then interval × ease (easy × 1.3)
Ease follows SM-2: EF' = EF + 0.1 − (5−q)(0.08 + (5−q)·0.02), never below 1.3.
Intervals are capped at 180 days.
"""

from __future__ import annotations

import datetime as dt

LABELS = {"again": 1, "hard": 3, "good": 4, "easy": 5}
MIN_EASE, MAX_INTERVAL = 1.3, 180.0
NEGLECT_DAYS = 21


def parse_rating(v) -> int | None:
    if isinstance(v, str) and v.strip().lower() in LABELS:
        return LABELS[v.strip().lower()]
    try:
        q = int(v)
    except (TypeError, ValueError):
        return None
    return q if 0 <= q <= 5 else None


def schedule(q: int, interval_days: float, ease: float, reps: int, now: dt.datetime) -> dict:
    """reps = successful reviews so far (practice_count is used as a proxy)."""
    ease = ease or 2.5
    interval_days = interval_days or 1.0
    new_ease = max(MIN_EASE, ease + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    if q < 3:
        interval = 1.0
    elif q == 3:
        interval = max(1.0, interval_days * 1.2)
    elif reps <= 0:
        interval = 1.0
    elif reps == 1:
        interval = 4.0 if q == 5 else 3.0
    else:
        interval = interval_days * new_ease * (1.3 if q == 5 else 1.0)
    interval = round(min(MAX_INTERVAL, interval), 2)
    return {"interval_days": interval, "ease": round(new_ease, 3),
            "next_review_at": now + dt.timedelta(days=interval)}


def is_due(next_review_at: dt.datetime | None, now: dt.datetime) -> bool:
    return next_review_at is None or next_review_at <= now


def neglect_message(name: str, last: dt.datetime | None, created: dt.datetime | None, now: dt.datetime) -> str | None:
    """'You haven't danced X in N weeks' style prompt, or None."""
    if last is None:
        if created is not None and (now - created).days >= 14:
            return f"You added {name} {(now - created).days // 7} weeks ago but haven't practised it yet."
        return None
    days = (now - last).days
    if days >= NEGLECT_DAYS:
        return f"You haven't danced {name} in {days // 7} weeks."
    return None


def streak(review_dates: list[dt.date], today: dt.date) -> int:
    """Consecutive days with at least one review, ending today (or yesterday)."""
    days = set(review_dates)
    d = today if today in days else today - dt.timedelta(days=1)
    n = 0
    while d in days:
        n += 1
        d -= dt.timedelta(days=1)
    return n
