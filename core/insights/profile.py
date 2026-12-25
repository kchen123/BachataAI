"""Skill profile: per-skill indicators (0–100) from the movement analysis and, when the song has
been analysed, the timing report. Pure functions, no I/O.

Every score is an ESTIMATE with a stated formula (`basis`) over a measured value (`value`).
They have not been calibrated against instructor ratings yet; compare a dancer with themselves
over time rather than reading the absolute number as a grade.
"""

from __future__ import annotations

import numpy as np

PROFILE_VERSION = "paso.skills.v1"
SKILL_LABELS = {
    "timing": "Timing", "consistency": "Consistency", "musicality": "Musicality", "footwork": "Footwork",
    "posture": "Posture", "smoothness": "Smoothness", "body_movement": "Body movement", "turns": "Turns",
    "partnering": "Partnering", "variety": "Variety",
}


def _clip01(x):
    return float(np.clip(x, 0.0, 1.0))


def _skill(score, value, unit, basis, reliability="ok"):
    return {"score": None if score is None else round(100 * score, 1), "value": value, "unit": unit,
            "basis": basis, "available": score is not None, "reliability": reliability}


def _rel(quality: dict, key: str) -> str:
    return (quality.get("reliability") or {}).get(key, "ok")


def _step_interval_cv(result: dict, dancer: int) -> float | None:
    ts = sorted(e["t"] for e in result.get("events", []) if e.get("dancer") == dancer and e.get("type") in ("step", "tap"))
    if len(ts) < 6:
        return None
    d = np.diff(ts)
    d = d[(d > 0.15) & (d < 1.2)]
    if len(d) < 5:
        return None
    return float(np.std(d) / np.mean(d))


def skill_profile(result: dict, dancer: int = 0, timing: dict | None = None) -> dict:
    """timing: one dancer's entry from core.musicality.timing.timing_report, or None."""
    d = result["dancers"][dancer]
    s = d.get("summary") or {}
    q = d.get("quality") or {}
    t = timing if timing and timing.get("available") else None
    skills = {}

    skills["timing"] = (_skill(t["on_beat_ratio"], round(100 * t["on_beat_ratio"], 1), "% steps within ±70 ms",
                               "share of steps landing within 70 ms of the beat", _rel(q, "steps"))
                        if t else _skill(None, None, None, "needs the song analysed in Musicality"))
    if t:
        skills["consistency"] = _skill(_clip01(1 - t["spread_ms"] / 120), t["spread_ms"], "ms spread",
                                       "100 at 0 ms spread around your own average timing, 0 at 120 ms", _rel(q, "steps"))
    else:
        cv = _step_interval_cv(result, dancer)
        skills["consistency"] = (_skill(_clip01(1 - cv / 0.5), round(cv, 3), "step-interval variation",
                                        "regularity of step intervals (no music grid): 100 = perfectly even", _rel(q, "steps"))
                                 if cv is not None else _skill(None, None, None, "too few steps detected"))
    skills["musicality"] = (_skill(t["score"] / 100, t["score"], "/100",
                                   "musicality score: on-beat 55%, consistency 25%, breaks 12%, taps on 4/8 8%", _rel(q, "steps"))
                            if t else _skill(None, None, None, "needs the song analysed in Musicality"))

    sym = (s.get("symmetry") or {}).get("ankle_path")
    if sym is not None and np.isfinite(sym):
        fw = sym if not (t and t.get("tap_on_4_8_ratio") is not None) else 0.6 * sym + 0.4 * t["tap_on_4_8_ratio"]
        basis = "left/right footwork balance" + (" (60%) and taps landing on 4 and 8 (40%)" if t and t.get("tap_on_4_8_ratio") is not None else "")
        skills["footwork"] = _skill(_clip01(fw), round(sym, 3), "symmetry (1 = balanced)", basis, _rel(q, "steps"))
    else:
        skills["footwork"] = _skill(None, None, None, "feet not visible enough")

    lean = s.get("torso_inclination_mean_deg")
    lean_sd = (s.get("stability") or {}).get("torso_inclination_sd_deg")
    if lean is not None:
        sc = 0.6 * _clip01(1 - abs(lean) / 25) + 0.4 * _clip01(1 - (lean_sd or 0) / 8)
        skills["posture"] = _skill(sc, round(lean, 1), "° mean torso lean",
                                   "upright torso (60%, 0° best, 25° = 0) and steady lean (40%, sd 0° best, 8° = 0)",
                                   _rel(q, "joint_angles"))
    else:
        skills["posture"] = _skill(None, None, None, "torso not visible enough")

    ldlj = (s.get("smoothness_ldlj") or {}).get("hip_centre")
    skills["smoothness"] = (_skill(_clip01((ldlj + 25) / 13), ldlj, "log dimensionless jerk (hip)",
                                   "hip-centre jerk: −25 or lower = 0, −12 or higher = 100 (relative indicator)",
                                   _rel(q, "smoothness"))
                            if ldlj is not None and np.isfinite(ldlj) else _skill(None, None, None, "not enough clean frames"))

    hip = (s.get("isolation_range") or {}).get("hip_x_bu")
    skills["body_movement"] = (_skill(_clip01(hip / 0.6), hip, "hip isolation range (body units)",
                                      "side-to-side hip range relative to the body: 0 = none, 0.6+ = 100",
                                      _rel(q, "isolations"))
                               if hip is not None else _skill(None, None, None, "hips not visible enough"))

    turns = s.get("turns") or 0
    skills["turns"] = _skill(None if not turns else _clip01(0.5 + 0.1 * turns), turns, "turns detected",
                             "presence of turns (quality of turns is not scored yet)" if turns else "no turns detected in this clip",
                             _rel(q, "turns"))

    pair = next((p["summary"] for p in result.get("pairs", []) if dancer in p.get("dancers", [])), None)
    if pair and pair.get("activity_correlation") is not None:
        off = abs(pair.get("step_timing_offset_ms_median") or 0)
        sc = 0.8 * _clip01(pair["activity_correlation"]) + 0.2 * _clip01(1 - off / 150)
        skills["partnering"] = _skill(sc, pair["activity_correlation"], "movement sync (correlation)",
                                      "how closely both dancers' movement rises and falls together (80%) and step timing between partners (20%)")
    else:
        skills["partnering"] = _skill(None, None, None, "needs two dancers in the video")

    kinds = {e["type"] for e in result.get("events", []) if e.get("dancer") == dancer and e["type"] in ("step", "tap", "turn", "pause")}
    variety = min(1.0, 0.2 * len(kinds) + 0.1 * min(turns, 3))
    skills["variety"] = _skill(variety, sorted(kinds), "kinds of movement",
                               "different movement kinds seen (steps, taps, turns, pauses) and turns")

    avail = [v["score"] for v in skills.values() if v["available"]]
    return {
        "version": PROFILE_VERSION, "dancer": dancer, "role": d.get("role"),
        "skills": skills, "overall": round(float(np.mean(avail)), 1) if avail else None,
        "music_used": bool(t), "quality_flags": q.get("flags", []),
        "note": "Estimates from 2D video. Compare with your own earlier sessions; the absolute numbers are not "
                "calibrated against instructor ratings yet.",
    }


def weakest(profile: dict, n: int = 3, min_reliable: bool = True) -> list[str]:
    items = [(k, v["score"]) for k, v in profile["skills"].items()
             if v["available"] and (not min_reliable or v.get("reliability") != "unavailable")]
    return [k for k, _ in sorted(items, key=lambda x: x[1])[:n]]
