"""Findings: concrete, evidence-backed observations with matching knowledge-base drills.

Each finding cites the measured value it comes from, so Coach (offline or LLM) never states
anything that isn't in the analysis bundle.
"""

from __future__ import annotations

from core.knowledge import base as kb

# skill → (problem knowledge keys, default drill)
_SKILL_KB = {
    "timing": (["error.late_steps", "error.rushing"], "drill.metronome_basic"),
    "consistency": (["tech.consistency"], "drill.metronome_basic"),
    "musicality": (["error.danced_through_break", "mus.breaks"], "drill.break_hits"),
    "footwork": (["error.weight_on_tap", "tech.weight_transfer"], "drill.tap_freeze"),
    "posture": (["tech.posture"], "drill.spotting"),
    "smoothness": (["tech.smoothness"], "drill.isolation_ladder"),
    "body_movement": (["tech.isolation", "error.stiff_knees"], "drill.weight_change_isolation"),
    "turns": (["error.late_turn_exit", "tech.spotting"], "drill.turn_on_count"),
    "partnering": (["tech.frame"], "drill.frame_push_pull"),
    "variety": (["tech.variety"], "drill.random_song"),
}


def _entry_ref(key):
    e = kb.get(key)
    return {"key": key, "title": e["title"], "summary": e["summary"]} if e else None


def findings(profile: dict, timing: dict | None = None, limit: int = 3) -> list[dict]:
    """Top improvement areas, most impactful first, each with evidence and a drill."""
    out = []
    t = timing if timing and timing.get("available") else None
    sk = profile["skills"]

    if t:
        med = t["median_offset_ms"]
        if abs(med) > 40:
            key = "error.late_steps" if med > 0 else "error.rushing"
            out.append({"skill": "timing", "priority": 0.9 + min(abs(med), 200) / 1000,
                        "title": "You land your steps " + ("after" if med > 0 else "before") + " the beat",
                        "evidence": f"Median step offset {med:+.0f} ms across {t['steps']} steps "
                                    f"({round(100 * t['on_beat_ratio'])}% within ±70 ms).",
                        "advice": "Start the weight transfer earlier and keep steps small." if med > 0
                                  else "Wait for the bass and use the whole beat for each step.",
                        "knowledge": [_entry_ref(key)], "drill": _entry_ref("drill.metronome_basic")})
        missed = [b for b in t.get("breaks", []) if not b["marked"]]
        if missed:
            out.append({"skill": "musicality", "priority": 0.8,
                        "title": "Breaks in the music went unmarked",
                        "evidence": f"{len(missed)} of {len(t['breaks'])} breaks danced through "
                                    f"(movement stayed above {int(100 * 0.6)}% of your usual activity).",
                        "advice": "Freeze, pose or slow down when the music stops.",
                        "knowledge": [_entry_ref("mus.breaks")], "drill": _entry_ref("drill.break_hits")})
        if t.get("tap_on_4_8_ratio") is not None and t["tap_on_4_8_ratio"] < 0.5 and t.get("taps", 0) >= 3:
            out.append({"skill": "footwork", "priority": 0.7,
                        "title": "Your taps drift away from 4 and 8",
                        "evidence": f"{round(100 * t['tap_on_4_8_ratio'])}% of detected taps landed on 4 or 8.",
                        "advice": "Count out loud and keep the weight on the standing leg on the tap.",
                        "knowledge": [_entry_ref("mus.the_tap"), _entry_ref("error.weight_on_tap")],
                        "drill": _entry_ref("drill.tap_freeze")})

    for skill in sorted((k for k, v in sk.items() if v["available"]), key=lambda k: sk[k]["score"]):
        if any(f["skill"] == skill for f in out):
            continue
        v = sk[skill]
        shown = ", ".join(map(str, v["value"])) if isinstance(v["value"], list) else v["value"]
        if v["score"] >= 70 or v.get("reliability") == "unavailable":
            continue
        keys, drill = _SKILL_KB[skill]
        out.append({"skill": skill, "priority": (100 - v["score"]) / 100 * 0.75,
                    "title": f"{skill.replace('_', ' ').capitalize()} has the most room to grow",
                    "evidence": f"{shown} {v['unit'] or ''} → {v['score']:.0f}/100 ({v['basis']}).".replace("  ", " "),
                    "advice": (kb.get(keys[0]) or {}).get("summary", ""),
                    "knowledge": [x for x in (_entry_ref(k) for k in keys) if x], "drill": _entry_ref(drill),
                    "reliability": v.get("reliability")})
    out.sort(key=lambda f: -f["priority"])
    return out[:limit]


def strengths(profile: dict, limit: int = 2) -> list[dict]:
    sk = profile["skills"]
    best = sorted((k for k, v in sk.items() if v["available"] and v["score"] >= 70), key=lambda k: -sk[k]["score"])
    return [{"skill": k, "score": sk[k]["score"], "evidence": f"{sk[k]['value']} {sk[k]['unit'] or ''}".strip()} for k in best[:limit]]
