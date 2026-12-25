"""Dancer timing against the music: step-to-beat offsets, consistency, taps on 4/8,
break marking and a musicality score. Inputs are the movement analysis (paso.movement.v1)
and the compact beat grid; nothing here touches video, audio, Flask or the database.

All outputs are estimates: step times come from 2D pose (typically ±1–2 frames) and the
beat grid is estimated from audio. Thresholds are stated in the result.
"""

from __future__ import annotations

import numpy as np

TIMING_VERSION = "paso.timing.v1"
ON_BEAT_MS = 70.0         # |offset| within this counts as on the beat
STEADY_MS = 30.0          # median within ±this reads as "on the beat" overall
BREAK_STILL_RATIO = 0.6   # activity during a break below this × typical = break marked


def _nearest(beats: np.ndarray, t: float) -> int:
    return int(np.argmin(np.abs(beats - t)))


def _activity(result: dict, dancer: int):
    d = result["dancers"][dancer]
    s = (d.get("series") or {}).get("activity")
    if not s:
        return None, None
    v = np.array([np.nan if x is None else x for x in s["values"]], dtype=float)
    t = np.asarray(result.get("timeline", {}).get("t") or [], dtype=float)
    if len(t) != len(v):
        return None, None
    return t, v


def dancer_timing(result: dict, music: dict, dancer: int) -> dict:
    beats = np.asarray(music.get("beats") or [], dtype=float)
    counts = music.get("counts") or []
    sections = music.get("sections") or []
    if len(beats) < 8:
        return {"dancer": dancer, "available": False, "reason": "not enough beats"}
    period = float(np.median(np.diff(beats)))
    evs = [e for e in result.get("events", []) if e.get("dancer") == dancer and e.get("type") in ("step", "tap")]
    rows = []
    for e in evs:
        t = float(e["t"])
        if t < beats[0] - period / 2 or t > beats[-1] + period / 2:
            continue
        k = _nearest(beats, t)
        off = (t - beats[k]) * 1000.0
        if abs(off) > period * 500.0:  # more than half a beat away: not attributable
            continue
        sec = next((s for s in sections if s["start"] <= beats[k] < s["end"]), None)
        rows.append({"t": round(t, 3), "type": e["type"], "count": counts[k] if k < len(counts) else None,
                     "offset_ms": round(off, 1), "section": sec["kind"] if sec else None})
    steps = [r for r in rows if r["type"] == "step"]
    if len(steps) < 4:
        return {"dancer": dancer, "role": result["dancers"][dancer].get("role"), "available": False,
                "reason": "too few detected steps to judge timing", "events": rows}
    offs = np.array([r["offset_ms"] for r in steps])
    median = float(np.median(offs))
    mad = float(np.median(np.abs(offs - median)))
    on_ratio = float(np.mean(np.abs(offs) <= ON_BEAT_MS))
    if abs(median) <= STEADY_MS:
        verdict = "on the beat"
    elif median > 0:
        verdict = f"late by about {abs(median):.0f} ms ({abs(median) / (period * 10):.0f}% of a beat)"
    else:
        verdict = f"early by about {abs(median):.0f} ms ({abs(median) / (period * 10):.0f}% of a beat)"

    by_section = {}
    for kind in sorted({r["section"] for r in steps if r["section"]}):
        o = np.array([r["offset_ms"] for r in steps if r["section"] == kind])
        if len(o) >= 3:
            by_section[kind] = {"median_ms": round(float(np.median(o)), 1), "steps": int(len(o)),
                                "on_beat_ratio": round(float(np.mean(np.abs(o) <= ON_BEAT_MS)), 3)}

    taps = [r for r in rows if r["type"] == "tap"]
    tap_on_4_8 = round(float(np.mean([r["count"] in (4, 8) for r in taps])), 3) if taps else None
    steps_on_4_8 = round(float(np.mean([r["count"] in (4, 8) for r in steps])), 3)

    breaks_out = []
    t_act, act = _activity(result, dancer)
    if t_act is not None and np.isfinite(act).sum() > 10:
        typical = float(np.nanmedian(act))
        for br in music.get("breaks") or []:
            m = (t_act >= br["start"]) & (t_act < br["end"])
            if m.sum() >= 2 and typical > 0:
                ratio = float(np.nanmean(act[m]) / typical)
                breaks_out.append({"start": br["start"], "end": br["end"], "activity_ratio": round(ratio, 2),
                                   "marked": bool(ratio < BREAK_STILL_RATIO)})

    # Musicality score (0–100), an estimate with a stated formula.
    consistency = float(np.clip(1 - mad / 120.0, 0, 1))
    parts = {"on_beat": on_ratio, "consistency": consistency}
    weights = {"on_beat": 0.55, "consistency": 0.25}
    if breaks_out:
        parts["breaks"] = float(np.mean([b["marked"] for b in breaks_out]))
        weights["breaks"] = 0.12
    if taps:
        parts["taps_on_4_8"] = tap_on_4_8
        weights["taps_on_4_8"] = 0.08
    wsum = sum(weights.values())
    score = 100.0 * sum(parts[k] * weights[k] for k in parts) / wsum
    return {
        "dancer": dancer, "role": result["dancers"][dancer].get("role"), "available": True,
        "steps": len(steps), "taps": len(taps),
        "median_offset_ms": round(median, 1), "spread_ms": round(mad, 1),
        "on_beat_ratio": round(on_ratio, 3), "verdict": verdict,
        "by_section": by_section, "tap_on_4_8_ratio": tap_on_4_8, "steps_on_4_8_ratio": steps_on_4_8,
        "breaks": breaks_out,
        "score": round(score, 1), "score_parts": {k: round(v, 3) for k, v in parts.items()},
        "score_weights": weights,
        "events": rows[:400],
    }


def timing_report(result: dict, music: dict) -> dict:
    dancers = [dancer_timing(result, music, i) for i in range(len(result.get("dancers", [])))]
    return {
        "version": TIMING_VERSION, "bpm": music.get("bpm"),
        "thresholds": {"on_beat_ms": ON_BEAT_MS, "steady_ms": STEADY_MS, "break_still_ratio": BREAK_STILL_RATIO},
        "dancers": dancers,
        "caveats": [
            "Step times come from 2D pose and are usually accurate to one or two video frames.",
            "The beat grid and the count are estimated from the audio.",
            "The musicality score weights on-beat steps 55%, consistency 25%, breaks 12% and taps on 4/8 8% "
            "(parts that can't be measured are left out). It is a practice indicator, not a judge's score.",
        ],
    }
