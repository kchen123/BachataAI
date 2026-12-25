"""Judge-style practice rubric for a J&J run (0–10 per criterion, 0–100 total).

PRACTICE ESTIMATE, not official judging. Each criterion states its formula and whether it was
measured from the video, taken from the dancer's self-assessment, or a mix.
"""

from __future__ import annotations

import numpy as np

RUBRIC_VERSION = "paso.arena.rubric.v1"
CRITERIA = {
    "timing": {"label": "Timing", "weight": 0.25},
    "musicality": {"label": "Musicality", "weight": 0.25},
    "technique": {"label": "Technique", "weight": 0.20},
    "connection": {"label": "Connection", "weight": 0.15},
    "variety": {"label": "Variety & showmanship", "weight": 0.15},
}


def _self(self_scores: dict | None, key: str) -> float | None:
    try:
        v = float((self_scores or {}).get(key))
    except (TypeError, ValueError):
        return None
    return float(np.clip(v, 0, 10)) if np.isfinite(v) else None


def _crit(score, source, formula, measured=None, self_score=None):
    return {"score": None if score is None else round(float(score), 1), "source": source, "formula": formula,
            "measured": None if measured is None else round(float(measured), 1), "self": self_score}


def score_run(profile: dict, timing: dict | None, self_scores: dict | None = None) -> dict:
    """profile: core.insights.profile.skill_profile output; timing: that dancer's timing entry or None."""
    sk = profile["skills"]
    t = timing if timing and timing.get("available") else None
    s = lambda k: _self(self_scores, k)  # noqa: E731
    out = {}

    if t:
        cons = float(np.clip(1 - t["spread_ms"] / 120, 0, 1))
        m = 10 * (0.7 * t["on_beat_ratio"] + 0.3 * cons)
        out["timing"] = _crit(m, "measured", "10 × (70% share of steps within ±70 ms of the beat + 30% consistency, "
                                             "1 − spread/120 ms)", m, s("timing"))
    elif sk["consistency"]["available"]:
        m = sk["consistency"]["score"] / 10
        out["timing"] = _crit(m, "partial", "no beat grid: 10 × step regularity only (analyse the song for full timing)",
                              m, s("timing"))
    else:
        out["timing"] = _crit(s("timing"), "self" if s("timing") is not None else "missing", "self-assessment", None, s("timing"))

    if t:
        m = t["score"] / 10
        out["musicality"] = _crit(m, "measured", "musicality score / 10 (on-beat 55%, consistency 25%, breaks 12%, "
                                                 "taps on 4/8 8%)", m, s("musicality"))
    else:
        out["musicality"] = _crit(s("musicality"), "self" if s("musicality") is not None else "missing",
                                  "self-assessment (no beat grid for this video)", None, s("musicality"))

    tech = [sk[k]["score"] for k in ("posture", "smoothness", "footwork", "body_movement") if sk[k]["available"]]
    if tech:
        m = float(np.mean(tech)) / 10
        out["technique"] = _crit(m, "measured", "mean of posture, smoothness, footwork and body-movement indicators / 10",
                                 m, s("technique"))
    else:
        out["technique"] = _crit(s("technique"), "self" if s("technique") is not None else "missing", "self-assessment",
                                 None, s("technique"))

    if sk["partnering"]["available"]:
        m = sk["partnering"]["score"] / 10
        out["connection"] = _crit(m, "measured", "partnering indicator / 10 (movement sync and partner step timing)",
                                  m, s("connection"))
    else:
        out["connection"] = _crit(s("connection"), "self" if s("connection") is not None else "missing",
                                  "self-assessment (needs both dancers in the video to measure)", None, s("connection"))

    var = sk["variety"]["score"] / 10 if sk["variety"]["available"] else None
    show = s("variety")
    if var is not None and show is not None:
        out["variety"] = _crit(0.7 * var + 0.3 * show, "mixed", "70% measured variety (movement kinds, turns) + "
                                                               "30% self-assessed showmanship", var, show)
    elif var is not None:
        out["variety"] = _crit(var, "measured", "measured variety (movement kinds, turns) / 10", var, None)
    else:
        out["variety"] = _crit(show, "self" if show is not None else "missing", "self-assessment", None, show)

    avail = {k: v["score"] for k, v in out.items() if v["score"] is not None}
    wsum = sum(CRITERIA[k]["weight"] for k in avail)
    total = round(10 * sum(CRITERIA[k]["weight"] * v for k, v in avail.items()) / wsum, 1) if wsum else None
    measured = sum(1 for v in out.values() if v["source"] in ("measured", "mixed"))
    flags = profile.get("quality_flags") or []
    if measured >= 4 and t and not flags:
        confidence = "high"
    elif measured >= 2:
        confidence = "medium"
    else:
        confidence = "low"
    for k in out:
        out[k]["label"] = CRITERIA[k]["label"]
        out[k]["weight"] = CRITERIA[k]["weight"]
    return {"version": RUBRIC_VERSION, "criteria": out, "total": total, "confidence": confidence,
            "measured_criteria": measured, "quality_flags": flags, "music_used": bool(t),
            "note": "Practice estimate from 2D video and your self-assessment, not an official judge's score."}


def check_challenge(challenge: dict, result: dict | None, dancer: int, timing: dict | None,
                    music: dict | None, self_done: bool | None = None) -> dict:
    chk = (challenge or {}).get("check")
    t = timing if timing and timing.get("available") else None
    if not chk:
        if self_done is None:
            return {"status": "self_check", "evidence": "Not measurable from video: tick it yourself."}
        return {"status": "passed" if self_done else "missed", "evidence": "Self-reported."}
    kind = chk["type"]
    evs = [e for e in (result or {}).get("events", []) if e.get("dancer") == dancer]
    if kind == "turns":
        n = sum(1 for e in evs if e["type"] == "turn")
        return {"status": "passed" if n >= chk["min"] else "missed", "evidence": f"{n} turn(s) detected (need {chk['min']})."}
    if kind == "pauses":
        n = sum(1 for e in evs if e["type"] == "pause")
        return {"status": "passed" if n >= chk["min"] else "missed", "evidence": f"{n} pause(s) detected (need {chk['min']})."}
    if kind == "on_beat":
        if not t:
            return {"status": "not_measurable", "evidence": "Analyse the video's song in Musicality to measure this."}
        r = t["on_beat_ratio"]
        return {"status": "passed" if r >= chk["min"] else "missed",
                "evidence": f"{round(100 * r)}% of steps on the beat (need {round(100 * chk['min'])}%)."}
    if kind == "breaks_marked":
        brs = (t or {}).get("breaks") or []
        if not brs:
            return {"status": "not_measurable", "evidence": "No breaks measured in this video's soundtrack."}
        ratio = sum(b["marked"] for b in brs) / len(brs)
        return {"status": "passed" if ratio >= chk["min_ratio"] else "missed",
                "evidence": f"{sum(b['marked'] for b in brs)} of {len(brs)} breaks marked."}
    if kind == "steps_in_section":
        secs = [s for s in (music or {}).get("sections") or [] if s["kind"] == chk["section"]]
        if not secs:
            return {"status": "not_measurable", "evidence": f"No {chk['section']} section found in this video's song."}
        n = sum(1 for e in evs if e["type"] in ("step", "tap") and any(s["start"] <= e["t"] < s["end"] for s in secs))
        return {"status": "passed" if n >= chk["min"] else "missed",
                "evidence": f"{n} steps detected in the {chk['section']} (need {chk['min']})."}
    return {"status": "not_measurable", "evidence": "Unknown challenge type."}


def consistency(runs: list[dict]) -> dict:
    """Mean and spread per criterion across scored runs (rubric dicts)."""
    scored = [r for r in runs if r and r.get("total") is not None]
    per = {}
    for k, meta in CRITERIA.items():
        vals = [r["criteria"][k]["score"] for r in scored if r["criteria"].get(k, {}).get("score") is not None]
        per[k] = {"label": meta["label"], "n": len(vals),
                  "mean": round(float(np.mean(vals)), 1) if vals else None,
                  "sd": round(float(np.std(vals)), 1) if len(vals) > 1 else None}
    totals = [r["total"] for r in scored]
    return {"runs": len(scored), "criteria": per,
            "total": {"mean": round(float(np.mean(totals)), 1) if totals else None,
                      "sd": round(float(np.std(totals)), 1) if len(totals) > 1 else None,
                      "series": totals},
            "most_consistent": min((k for k in per if per[k]["sd"] is not None), key=lambda k: per[k]["sd"], default=None),
            "least_consistent": max((k for k in per if per[k]["sd"] is not None), key=lambda k: per[k]["sd"], default=None)}
