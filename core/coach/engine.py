"""Coach engine: grounded analysis bundle → deterministic coach report and practice plan.

Pure functions (no Flask, DB, GCS or network). Every statement in a report comes from the
bundle (measured or derived values with their basis) or from a knowledge-base entry.
"""

from __future__ import annotations

import hashlib
import json

from core.insights.findings import findings, strengths
from core.insights.profile import SKILL_LABELS, skill_profile
from core.knowledge import base as kb

ENGINE_VERSION = "paso.coach.v1"

REMEASURE = {
    "timing": "Film 30–60 s of basics to a song, analyse the song in Musicality and check 'steps on the beat'.",
    "consistency": "Re-film the same song and compare the timing spread (ms) in Musicality.",
    "musicality": "Dance a song with breaks, analyse it in Musicality and check how many breaks were marked.",
    "footwork": "Film basics from the front with feet in frame and compare the footwork indicator in Progress.",
    "posture": "Film side-on and compare the mean torso lean in Coach or Progress.",
    "smoothness": "Film the same pattern again at the same tempo and compare smoothness.",
    "body_movement": "Film body-movement drills from the front and compare the hip isolation range.",
    "turns": "Film turns from the front and use Studio's A–B loop and counts to check the exit lands on 8.",
    "partnering": "Film both partners fully in frame and compare movement sync.",
    "variety": "Dance a full song and check which kinds of movement were detected.",
}

WHY = {
    "timing": "Landing on the beat is what makes the dance read as bachata to partners and judges.",
    "consistency": "A steady relationship with the beat is easier to follow than one that keeps changing.",
    "musicality": "Marking breaks and phrases is the most visible sign of listening to the music.",
    "footwork": "Clean weight changes and taps on 4 and 8 keep you on the right foot for every phrase.",
    "posture": "An upright, stable axis makes turns easier and keeps the connection clear.",
    "smoothness": "Controlled acceleration looks calm and confident; jerky movement looks rushed.",
    "body_movement": "Hip and body movement come from weight changes and soft knees; they give bachata its character.",
    "turns": "Turns that start and finish on the count keep the dance musical and safe.",
    "partnering": "When both partners move together the lead is clearer and the dance looks connected.",
    "variety": "Mixing movement kinds across the song keeps the dance interesting and matches the music's sections.",
}


# ── Bundle ───────────────────────────────────────────────────────────────────

def _timing_summary(t: dict | None) -> dict | None:
    if not t:
        return None
    keep = ("available", "reason", "steps", "taps", "median_offset_ms", "spread_ms", "on_beat_ratio", "verdict",
            "by_section", "tap_on_4_8_ratio", "steps_on_4_8_ratio", "breaks", "score", "score_parts")
    return {k: t[k] for k in keep if k in t}


def build_bundle(result: dict | None, music: dict | None, video: dict | None = None, timing: dict | None = None) -> dict:
    """Structured, size-bounded facts about one video. `timing` is a timing_report (or None)."""
    vid = {"id": video.get("id"), "title": video.get("title")} if video else None
    if result is None:
        return {"engine": ENGINE_VERSION, "kb_version": kb.version(), "video": vid, "available": False,
                "reason": "This video has no pose analysis yet (press Analyze in Studio).",
                "music": _music_summary(music)}
    dancers = []
    for i, d in enumerate(result.get("dancers", [])):
        t = timing["dancers"][i] if timing and i < len(timing.get("dancers", [])) else None
        t_ok = t if t and t.get("available") else None
        prof = skill_profile(result, i, t_ok)
        dancers.append({
            "dancer": i, "role": d.get("role"),
            "reliability": (d.get("quality") or {}).get("reliability", {}),
            "quality_flags": (d.get("quality") or {}).get("flags", []),
            "profile": {"overall": prof["overall"], "music_used": prof["music_used"],
                        "skills": {k: {kk: v[kk] for kk in ("score", "value", "unit", "basis", "available", "reliability")}
                                   for k, v in prof["skills"].items()}},
            "timing": _timing_summary(t),
            "findings": findings(prof, t_ok),
            "strengths": strengths(prof),
            "summary": {k: (d.get("summary") or {}).get(k) for k in
                        ("cadence_steps_per_min", "steps", "taps", "turns", "torso_inclination_mean_deg")},
        })
    return {
        "engine": ENGINE_VERSION, "kb_version": kb.version(), "video": vid, "available": True,
        "clip": {"duration_sec": (result.get("input") or {}).get("timestamps", {}).get("duration_sec"),
                 "dancers": len(dancers)},
        "global_quality_flags": (result.get("quality") or {}).get("flags", []),
        "music": _music_summary(music),
        "dancers": dancers,
        "caveats": list(result.get("caveats", []))[:6],
    }


def _music_summary(music: dict | None) -> dict | None:
    if not music:
        return None
    return {"bpm": music.get("bpm"), "count_confidence": music.get("count_confidence"),
            "sections": [{k: s[k] for k in ("start", "end", "kind", "label")} for s in music.get("sections") or []],
            "breaks": music.get("breaks") or []}


def bundle_key(bundle: dict, provider: str = "offline", model: str | None = None) -> str:
    raw = json.dumps(bundle, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{ENGINE_VERSION}|{provider}|{model}|{raw}".encode()).hexdigest()


# ── Moment facts (a timestamp in the video) ──────────────────────────────────

def moment_facts(result: dict | None, music: dict | None, t: float, window: float = 2.0) -> dict:
    out = {"t_sec": round(float(t), 2)}
    if music and music.get("beats"):
        beats = music["beats"]
        idx = max([i for i, b in enumerate(beats) if b <= t + 0.04] or [-1])
        if idx >= 0:
            out["count"] = music["counts"][idx]
        sec = next((s for s in music.get("sections") or [] if s["start"] <= t < s["end"]), None)
        if sec:
            out["section"] = sec["label"]
        out["in_break"] = any(b["start"] <= t < b["end"] for b in music.get("breaks") or [])
    if result:
        evs = [e for e in result.get("events", []) if abs(e["t"] - t) <= window and e["type"] in ("step", "tap", "turn", "pause")]
        out["events_nearby"] = [{"type": e["type"], "t": e["t"], "dancer": e.get("dancer")} for e in evs[:20]]
    return out


# ── Report ───────────────────────────────────────────────────────────────────

def _drill(ref: dict | None) -> dict | None:
    if not ref:
        return None
    e = kb.get(ref["key"]) or {}
    return {"key": ref["key"], "title": e.get("title", ref.get("title")), "summary": e.get("summary", ref.get("summary")),
            "points": e.get("points", []), "duration_min": e.get("duration_min")}


def _who(d: dict) -> str:
    return f"Dancer {d['dancer'] + 1}" + (f" ({d['role']})" if d.get("role") else "")


def offline_report(bundle: dict) -> dict:
    if not bundle.get("available"):
        return {"engine": ENGINE_VERSION, "generated_by": "offline", "available": False,
                "message": bundle.get("reason"), "dancers": [], "plan": [], "caveats": []}
    dancers = []
    for d in bundle["dancers"]:
        corrections = []
        for f in d["findings"]:
            corrections.append({
                "skill": f["skill"], "skill_label": SKILL_LABELS.get(f["skill"], f["skill"]),
                "title": f["title"], "evidence": f["evidence"], "advice": f.get("advice"),
                "why": WHY.get(f["skill"], ""), "drill": _drill(f.get("drill")),
                "knowledge": [k for k in f.get("knowledge") or [] if k],
                "remeasure": REMEASURE.get(f["skill"], ""),
                "reliability": f.get("reliability", "ok"),
            })
        st = [{"skill": s["skill"], "label": SKILL_LABELS.get(s["skill"], s["skill"]), "score": s["score"],
               "evidence": s["evidence"]} for s in d["strengths"]]
        prof = d["profile"]
        measured = [k for k, v in prof["skills"].items() if v["available"]]
        summary = (f"{_who(d)}: {len(measured)} of {len(prof['skills'])} skills could be measured"
                   + (f", overall indicator {prof['overall']:.0f}/100 (estimate)." if prof["overall"] is not None else "."))
        if d.get("timing") and d["timing"].get("available"):
            summary += f" Timing: {d['timing']['verdict']} ({round(100 * d['timing']['on_beat_ratio'])}% of steps within ±70 ms)."
        elif not prof["music_used"]:
            summary += " Timing against the music is not included: analyse this video's song in Musicality to add it."
        if st:
            summary += " Strongest: " + ", ".join(s["label"].lower() for s in st) + "."
        caveats = []
        if d["quality_flags"]:
            caveats.append("Data quality flags: " + ", ".join(d["quality_flags"]).replace("_", " ") + ".")
        weak = [k for k, v in (d.get("reliability") or {}).items() if v in ("degraded", "unavailable")]
        if weak:
            caveats.append("Less reliable in this clip: " + ", ".join(w.replace("_", " ") for w in weak) + ".")
        dancers.append({"dancer": d["dancer"], "role": d.get("role"), "summary": summary, "overall": prof["overall"],
                        "skills": {k: {"label": SKILL_LABELS.get(k, k), "score": v["score"], "value": v["value"],
                                       "unit": v["unit"], "basis": v["basis"], "available": v["available"]}
                                   for k, v in prof["skills"].items()},
                        "strengths": st, "corrections": corrections, "caveats": caveats})
    caveats = ["All numbers are estimates from 2D video; compare with your own earlier sessions."]
    if bundle.get("global_quality_flags"):
        caveats.append("Clip-level flags: " + ", ".join(bundle["global_quality_flags"]).replace("_", " ") + ".")
    return {"engine": ENGINE_VERSION, "generated_by": "offline", "available": True,
            "video": bundle.get("video"), "music": bundle.get("music"),
            "dancers": dancers, "plan": practice_plan(dancers), "caveats": caveats}


def practice_plan(report_dancers: list[dict], days: int = 7) -> list[dict]:
    """A one-week plan: rotate the drills of the top corrections, with re-measurement and rest."""
    drills, seen = [], set()
    for d in report_dancers:
        for c in d["corrections"]:
            dr = c.get("drill")
            if dr and dr["key"] not in seen:
                seen.add(dr["key"])
                drills.append({**dr, "skill": c["skill"], "for": _who(d)})
    if not drills:
        drills = [{**_drill({"key": "drill.metronome_basic"}), "skill": "timing", "for": "you"},
                  {**_drill({"key": "drill.count_out_loud"}), "skill": "musicality", "for": "you"}]
    plan = []
    for day in range(1, days + 1):
        if day == 4:
            plan.append({"day": day, "focus": "Rest or social dancing", "items": [
                "No drills today. If you dance socially, notice one thing from your corrections."]})
            continue
        if day == days:
            plan.append({"day": day, "focus": "Re-measure", "items": [
                "Film the same kind of clip as this one and analyse it.",
                "Generate a new coach report and compare in Progress."]})
            continue
        main = drills[(day - 1) % len(drills)]
        second = drills[day % len(drills)] if len(drills) > 1 else None
        items = [f"{main['title']} ({main.get('duration_min') or 8} min): {main['summary']}"]
        if second and second["key"] != main["key"]:
            items.append(f"{second['title']} ({second.get('duration_min') or 6} min, lighter)")
        items.append("Finish with one full song of free dancing.")
        plan.append({"day": day, "focus": SKILL_LABELS.get(main["skill"], main["skill"]), "drill_key": main["key"],
                     "items": items})
    return plan
