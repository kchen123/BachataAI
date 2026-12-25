"""Grade a drill attempt against its criteria (pure; inputs come from the shared analysis services).

Per-criterion status:
  pass / fail            measured value compared with the target
  needs_pose             the video has no pose analysis (Analyze in Studio)
  needs_music            the song has not been analysed (Musicality)
  unavailable            analysed, but the value could not be measured (e.g. too few steps)
  self_check             the dancer confirms it themselves (never auto-passed)

Overall status:
  passed      every measurable criterion passed (self-check criteria are listed, not assumed)
  not_passed  at least one measurable criterion failed
  incomplete  nothing failed, but some measurable criteria could not be evaluated yet
  self_check  the drill has no measurable criteria
"""

from __future__ import annotations

import numpy as np

GRADING_VERSION = "paso.academy.grading.v1"
TURN_EXIT_TOL_SEC = 0.15


def _turn_exit_ratio(result: dict, music: dict, dancer: int) -> float | None:
    beats = np.asarray((music or {}).get("beats") or [], dtype=float)
    ends = [e.get("t_end") for e in result.get("events", [])
            if e.get("type") == "turn" and e.get("dancer") == dancer and e.get("t_end") is not None]
    if len(beats) < 4 or not ends:
        return None
    return float(np.mean([np.min(np.abs(beats - t)) <= TURN_EXIT_TOL_SEC for t in ends]))


def _metric(cr: dict, result, music, timing_entry, profile, dancer):
    """(value, missing_status|None). missing_status is needs_pose / needs_music / unavailable."""
    src, m = cr["source"], cr["metric"]
    if src == "music":
        if not music:
            return None, "needs_music"
        return (music.get(m) if m != "bpm" else music.get("bpm")), None
    if result is None:
        return None, "needs_pose"
    if src == "movement":
        s = result["dancers"][dancer].get("summary") or {}
        if m == "turns":
            return s.get("turns") or 0, None
        if m == "hip_isolation":
            v = (s.get("isolation_range") or {}).get("hip_x_bu")
            return v, (None if v is not None else "unavailable")
        if m == "steps":
            return s.get("steps"), None
        return None, "unavailable"
    if src == "profile":
        key = m.split(".", 1)[1] if m.startswith("skill.") else m
        sk = (profile or {}).get("skills", {}).get(key)
        if not sk:
            return None, "unavailable"
        if not sk["available"]:
            return None, ("needs_music" if "Musicality" in (sk.get("basis") or "") else "unavailable")
        return sk["score"], None
    if src in ("timing", "turn_timing"):
        if not music:
            return None, "needs_music"
        if src == "turn_timing":
            v = _turn_exit_ratio(result, music, dancer)
            return v, (None if v is not None else "unavailable")
        t = timing_entry or {}
        if not t.get("available"):
            return None, "unavailable"
        if m == "abs_median_offset_ms":
            return abs(t["median_offset_ms"]), None
        if m in ("breaks_marked", "breaks_marked_ratio"):
            brs = t.get("breaks") or []
            if not brs:
                return None, "unavailable"
            n = sum(1 for b in brs if b["marked"])
            return (n if m == "breaks_marked" else round(n / len(brs), 3)), None
        v = t.get(m)
        return v, (None if v is not None else "unavailable")
    return None, "unavailable"


def _compare(v, op, target) -> bool:
    if op == ">=":
        return v >= target
    if op == "<=":
        return v <= target
    if op == "between":
        return target[0] <= v <= target[1]
    raise ValueError(op)


def _fmt(v):
    if isinstance(v, float):
        return round(v, 3)
    return v


def grade(drill: dict, result: dict | None, music: dict | None, timing_entry: dict | None,
          profile: dict | None, dancer: int = 0) -> dict:
    rows = []
    for cr in drill["criteria"]:
        row = {"id": cr["id"], "label": cr["label"], "source": cr["source"]}
        if cr["source"] == "self":
            rows.append({**row, "status": "self_check"})
            continue
        v, missing = _metric(cr, result, music, timing_entry, profile, dancer)
        row.update({"metric": cr["metric"], "op": cr["op"], "target": cr["target"], "unit": cr.get("unit")})
        if missing or v is None:
            rows.append({**row, "status": missing or "unavailable", "value": None})
            continue
        rows.append({**row, "status": "pass" if _compare(v, cr["op"], cr["target"]) else "fail", "value": _fmt(v),
                     "estimate": cr["source"] != "music" or cr["metric"] == "bpm"})
    measurable = [r for r in rows if r["status"] != "self_check"]
    if not measurable:
        overall = "self_check"
    elif any(r["status"] == "fail" for r in measurable):
        overall = "not_passed"
    elif all(r["status"] == "pass" for r in measurable):
        overall = "passed"
    else:
        overall = "incomplete"
    needs = sorted({r["status"] for r in measurable if r["status"] in ("needs_pose", "needs_music")})
    return {"version": GRADING_VERSION, "status": overall, "criteria": rows, "needs": needs,
            "dancer": dancer, "feedback": feedback(overall, rows, needs),
            "self_check_items": [r["label"] for r in rows if r["status"] == "self_check"]}


def feedback(overall: str, rows: list[dict], needs: list[str]) -> str:
    parts = []
    if "needs_pose" in needs:
        parts.append("Run the pose analysis on this video in Studio (Analyze), then submit again.")
    if "needs_music" in needs:
        parts.append("Analyse this video's song in Musicality so PASO can measure your timing.")
    fails = [r for r in rows if r["status"] == "fail"]
    if overall == "passed":
        parts.insert(0, "All measured criteria passed.")
    elif fails:
        parts.insert(0, "Not yet: " + "; ".join(
            f"{r['label'].lower()} (measured {r['value']}{(' ' + r['unit']) if r.get('unit') else ''})" for r in fails) + ".")
    unavailable = [r for r in rows if r["status"] == "unavailable"]
    if unavailable:
        parts.append("Some criteria could not be measured from this clip (" + ", ".join(r["id"] for r in unavailable)
                     + "): film the full body, longer, in good light.")
    if any(r["status"] == "self_check" for r in rows):
        parts.append("Confirm the self-check items yourself; PASO does not measure them.")
    parts.append("Measurements are estimates from 2D video.")
    return " ".join(parts)
