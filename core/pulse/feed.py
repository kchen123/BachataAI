"""Pure Pulse logic: item validation, filtering, the user's scene and the deterministic weekly digest.

No Flask, DB or network. Items are links plus original summaries only (no copied content).
"""

from __future__ import annotations

import datetime as dt
import re
from urllib.parse import urlparse

KINDS = ("event", "song", "artist", "performance", "news", "tip")
STATUSES = ("published", "draft", "archived")
PRACTICE_BPM_MARGIN = 6  # a song counts as "in your practice range" within ±6 BPM of what you practise to
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TAG = re.compile(r"[^a-z0-9 \-]")


def clean(v, max_len: int) -> str | None:
    """Strip control characters and surrounding space; truncate. HTML is escaped at render time."""
    if v is None:
        return None
    s = _CTRL.sub("", str(v)).strip()
    return s[:max_len] if s else None


def valid_url(v) -> str | None:
    """Return the URL if it is an absolute http(s) URL with a host, else None."""
    s = clean(v, 1000)
    if not s or any(c.isspace() for c in s):
        return None
    try:
        p = urlparse(s)
    except ValueError:
        return None
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        return None
    return s


def clean_tags(v) -> list[str]:
    if isinstance(v, str):
        v = v.split(",")
    if not isinstance(v, (list, tuple)):
        return []
    out = []
    for t in v:
        t = _TAG.sub("", str(t).lower()).strip()[:30]
        if t and t not in out:
            out.append(t)
    return out[:12]


def validate_item(body: dict, partial: bool = False) -> tuple[dict, str | None]:
    """Validate an admin-submitted item. Returns (clean fields, error)."""
    out: dict = {}
    if "kind" in body or not partial:
        if body.get("kind") not in KINDS:
            return {}, f"kind must be one of {', '.join(KINDS)}"
        out["kind"] = body["kind"]
    if "title" in body or not partial:
        title = clean(body.get("title"), 200)
        if not title:
            return {}, "title is required"
        out["title"] = title
    if "url" in body:
        if body["url"] in (None, ""):
            out["url"] = None
        else:
            u = valid_url(body["url"])
            if not u:
                return {}, "url must be an http or https link"
            out["url"] = u
    if "summary" in body:
        out["summary"] = clean(body.get("summary"), 1500)
    if "tags" in body:
        out["tags"] = clean_tags(body.get("tags"))
    if "bpm" in body:
        if body["bpm"] in (None, ""):
            out["bpm"] = None
        else:
            try:
                bpm = float(body["bpm"])
            except (TypeError, ValueError):
                return {}, "bpm must be a number"
            if not 60 <= bpm <= 220:
                return {}, "bpm must be between 60 and 220"
            out["bpm"] = round(bpm, 1)
    if "event_date" in body:
        if body["event_date"] in (None, ""):
            out["event_date"] = None
        else:
            try:
                out["event_date"] = dt.date.fromisoformat(str(body["event_date"])[:10]).isoformat()
            except ValueError:
                return {}, "event_date must be a date (YYYY-MM-DD)"
    for k, n in (("location", 200), ("source_name", 120)):
        if k in body:
            out[k] = clean(body.get(k), n)
    if "status" in body:
        if body["status"] not in STATUSES:
            return {}, f"status must be one of {', '.join(STATUSES)}"
        out["status"] = body["status"]
    kind = out.get("kind", body.get("kind"))
    if not partial and kind == "event" and not out.get("event_date"):
        return {}, "events need an event_date"
    return out, None


def _date(v) -> dt.date | None:
    if not v:
        return None
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def filter_items(items: list[dict], kind: str | None = None, tag: str | None = None, q: str | None = None,
                 upcoming: bool = False, saved_ids: set | None = None, today: dt.date | None = None) -> list[dict]:
    """Filter and order. Upcoming: events dated today or later, soonest first. Otherwise newest first."""
    today = today or dt.date.today()
    out = []
    ql = (q or "").strip().lower()
    for it in items:
        if kind and it.get("kind") != kind:
            continue
        if tag and tag.lower() not in (it.get("tags") or []):
            continue
        if saved_ids is not None and it["id"] not in saved_ids:
            continue
        if ql and ql not in " ".join(str(it.get(k) or "") for k in ("title", "summary", "location", "source_name")).lower() \
                and ql not in " ".join(it.get("tags") or []):
            continue
        if upcoming:
            d = _date(it.get("event_date"))
            if it.get("kind") != "event" or not d or d < today:
                continue
        out.append(it)
    if upcoming:
        out.sort(key=lambda i: (str(i.get("event_date")), i["id"]))
    else:
        out.sort(key=lambda i: (str(i.get("created_at") or ""), i["id"]), reverse=True)
    return out


def tag_counts(items: list[dict]) -> list[dict]:
    c: dict[str, int] = {}
    for it in items:
        for t in it.get("tags") or []:
            c[t] = c.get(t, 0) + 1
    return [{"tag": t, "count": n} for t, n in sorted(c.items(), key=lambda x: (-x[1], x[0]))]


# ── Your scene ───────────────────────────────────────────────────────────────

TEMPO_BANDS = (("slow", 0, 120), ("medium", 120, 135), ("fast", 135, 150), ("very fast", 150, 999))


def tempo_band(bpm: float) -> str:
    for name, lo, hi in TEMPO_BANDS:
        if lo <= bpm < hi:
            return name
    return "very fast"


def scene(analyses: list[dict]) -> dict:
    """Summarise the songs the user has analysed (core.musicality.service.list_for_user rows)."""
    bpms = sorted(float(a["bpm"]) for a in analyses if a.get("bpm"))
    bands = {name: 0 for name, _, _ in TEMPO_BANDS}
    for b in bpms:
        bands[tempo_band(b)] += 1
    sections: dict[str, int] = {}
    for a in analyses:
        for s in set(a.get("sections") or []):
            sections[s] = sections.get(s, 0) + 1
    breaks = [int(a.get("breaks") or 0) for a in analyses]
    n = len(bpms)
    rng = None
    if n:
        lo = bpms[max(0, int(n * 0.1))] if n >= 5 else bpms[0]
        hi = bpms[min(n - 1, int(n * 0.9))] if n >= 5 else bpms[-1]
        rng = {"low": round(lo - PRACTICE_BPM_MARGIN), "high": round(hi + PRACTICE_BPM_MARGIN)}
    return {
        "songs": len(analyses),
        "with_tempo": n,
        "median_bpm": round(bpms[n // 2] if n % 2 else (bpms[n // 2 - 1] + bpms[n // 2]) / 2, 1) if n else None,
        "tempo_bands": [{"band": k, "count": v} for k, v in bands.items()],
        "practice_range": rng,
        "sections": [{"kind": k, "songs": v} for k, v in sorted(sections.items(), key=lambda x: (-x[1], x[0]))],
        "avg_breaks": round(sum(breaks) / len(breaks), 1) if breaks else None,
        "songs_with_breaks": sum(1 for b in breaks if b > 0),
        "basis": "From songs you analysed on the Musicality page. Practice range = your 10th–90th percentile tempo ± 6 BPM.",
    }


def in_range(item: dict, rng: dict | None) -> bool:
    return bool(rng and item.get("kind") == "song" and item.get("bpm")
                and rng["low"] <= float(item["bpm"]) <= rng["high"])


# ── Weekly digest ────────────────────────────────────────────────────────────

def digest(items: list[dict], sc: dict, today: dt.date) -> dict:
    """Deterministic weekly digest: new items in the last 7 days, events in the next 14, songs in range, one tip."""
    week_ago = today - dt.timedelta(days=7)
    new = [i for i in items if (_date(i.get("created_at")) or dt.date.min) >= week_ago]
    upcoming = filter_items(items, upcoming=True, today=today)
    upcoming = [e for e in upcoming if _date(e["event_date"]) <= today + dt.timedelta(days=14)]
    songs = [i for i in items if in_range(i, sc.get("practice_range"))][:5]
    tips = [i for i in items if i.get("kind") == "tip"]
    tip = tips[(today.isocalendar()[1]) % len(tips)] if tips else None
    lines = [f"PASO Pulse, week of {(today - dt.timedelta(days=today.weekday())).isoformat()}"]
    lines.append(f"{len(new)} new item{'s' if len(new) != 1 else ''} this week." if new else "No new items this week.")
    if upcoming:
        lines.append("Coming up: " + "; ".join(f"{e['title']} ({e['event_date']}{', ' + e['location'] if e.get('location') else ''})"
                                               for e in upcoming[:5]) + ".")
    if sc.get("practice_range"):
        r = sc["practice_range"]
        lines.append(f"You practise mostly between {r['low']} and {r['high']} BPM"
                     + (f"; songs in that range: {', '.join(s['title'] for s in songs)}." if songs else "."))
    elif sc.get("songs") == 0:
        lines.append("Analyse a song on the Musicality page to get tempo-matched picks.")
    if tip:
        lines.append(f"Tip: {tip['title']}" + (f": {tip['summary']}" if tip.get("summary") else ""))
    return {"week_of": lines[0].rsplit(" ", 1)[-1], "text": "\n".join(lines), "new": [i["id"] for i in new],
            "upcoming": [i["id"] for i in upcoming], "songs_in_range": [i["id"] for i in songs],
            "tip": tip["id"] if tip else None, "polished": False}


# ── Evergreen PASO tips (admin opt-in) ──────────────────────────────────────

TIP_SOURCE = "PASO knowledge base"


def starter_tips(entries: list[dict], existing: list[dict]) -> list[dict]:
    """Tip items derived from PASO's own knowledge-base entries, skipping ones already in the feed.
    Clearly labelled with source_name = TIP_SOURCE; no external content."""
    have = {(i.get("title"), i.get("source_name")) for i in existing}
    out = []
    for e in entries:
        title = clean(e.get("title"), 200)
        if not title or (title, TIP_SOURCE) in have:
            continue
        tags = clean_tags(["paso tip", e.get("category") or ""] + list(e.get("tags") or []))
        out.append({"kind": "tip", "title": title, "summary": clean(e.get("summary"), 1500), "url": None,
                    "tags": tags, "source_name": TIP_SOURCE, "status": "published"})
    return out
