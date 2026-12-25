"""Library statistics. Pure."""

from __future__ import annotations

from collections import Counter

from core.knowledge import base as kb


def library_stats(moves: list[dict]) -> dict:
    """moves: enriched library rows."""
    fam = Counter(m["family"] for m in moves)
    status = Counter(m.get("status") or "learning" for m in moves)
    style = Counter(s for m in moves for s in (m.get("styles") or []))
    have = {m["move_key"] for m in moves}
    coverage = {}
    for e in kb.moves():
        lv = e.get("level") or "other"
        c = coverage.setdefault(lv, {"total": 0, "in_library": 0})
        c["total"] += 1
        c["in_library"] += e["key"] in have
    return {"total": len(moves), "by_family": dict(fam), "by_status": dict(status), "by_style": dict(style),
            "coverage_by_level": coverage}
