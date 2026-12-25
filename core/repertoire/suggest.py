"""Move suggestions from a movement analysis (paso.movement.v1). Pure; suggestions only.

- turn events            → turn-family moves (double turn if ≥ 540°; the follow's right/left turn
                           by direction, or the lead's turn for a lead)
- pauses ≥ 1.5 s          → body movement (hip roll) at low confidence: stillness of the feet often
                           means body movement, but it can just be a pause
- ≥ 8 regular steps/taps  → side basic
Confidence is a heuristic, not a measured accuracy.
"""

from __future__ import annotations

import numpy as np

MIN_RUN = 8


def _sugg(move_key, start, end, conf, reason, dancer, role):
    return {"id": f"{move_key}@{start:.2f}", "move_key": move_key, "start_sec": round(float(start), 2),
            "end_sec": round(float(end), 2), "confidence": round(float(np.clip(conf, 0, 1)), 2),
            "reason": reason, "dancer": dancer, "role": role, "source": "suggested"}


def _turn_move(e, role):
    rot = abs(e.get("data", {}).get("rotation_deg") or 0)
    direction = e.get("data", {}).get("direction")
    if rot >= 540:
        return "move.double_turn"
    if role == "lead":
        return "move.lead_turn"
    if direction == "left":
        return "move.left_turn_follow"
    return "move.right_turn_follow"


def suggestions(result: dict, existing: list[dict] | None = None, limit: int = 40) -> list[dict]:
    """existing: instances already tagged on this video ({move_key, start_sec, end_sec}); overlapping
    suggestions for the same move are dropped."""
    roles = {d["index"]: d.get("role") for d in result.get("dancers", [])}
    out = []
    events = result.get("events", [])
    for e in events:
        if e.get("type") == "turn":
            role = roles.get(e.get("dancer"))
            mk = _turn_move(e, role)
            rot = abs(e.get("data", {}).get("rotation_deg") or 0)
            out.append(_sugg(mk, max(0.0, e["t"] - 0.4), (e.get("t_end") or e["t"]) + 0.4, 0.8 * (e.get("confidence") or 0.5),
                             f"turn detected (about {rot:.0f}°)", e.get("dancer"), role))
        elif e.get("type") == "pause" and (e.get("t_end") or e["t"]) - e["t"] >= 1.5:
            out.append(_sugg("move.hip_roll", e["t"], e["t_end"], 0.3,
                             "feet still for a while: possibly body movement", e.get("dancer"), roles.get(e.get("dancer"))))
    # regular step runs per dancer
    for dancer in roles:
        ts = sorted(e["t"] for e in events if e.get("dancer") == dancer and e.get("type") in ("step", "tap"))
        i = 0
        while i < len(ts):
            j = i
            while j + 1 < len(ts) and 0.2 < ts[j + 1] - ts[j] < 0.9:
                j += 1
            if j - i + 1 >= MIN_RUN:
                d = np.diff(ts[i:j + 1])
                cv = float(np.std(d) / np.mean(d))
                if cv < 0.3:
                    out.append(_sugg("move.basic_side", ts[i], ts[j], 0.6 * (1 - cv), f"{j - i + 1} regular steps",
                                     dancer, roles.get(dancer)))
            i = j + 1
    ex = existing or []

    def overlaps(s):
        for x in ex:
            if x.get("move_key") != s["move_key"]:
                continue
            xe = x.get("end_sec") if x.get("end_sec") is not None else x["start_sec"] + 1
            if s["start_sec"] < xe and x["start_sec"] < s["end_sec"]:
                return True
        return False

    seen, final = set(), []
    for s in sorted(out, key=lambda s: (s["start_sec"], -s["confidence"])):
        if s["id"] in seen or overlaps(s):
            continue
        seen.add(s["id"])
        final.append(s)
    return final[:limit]
