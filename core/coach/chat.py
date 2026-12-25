"""Coach conversation: intent detection, grounded offline answers, and the LLM prompt.

Offline answers only state facts that are in the analysis bundle (with their values) or in a
knowledge-base entry; when the data cannot answer, they say so. The LLM path receives the same
bundle and knowledge excerpts and the same rules.
"""

from __future__ import annotations

import json
import re

from core.insights.profile import SKILL_LABELS
from core.knowledge import base as kb

# Quantities PASO does not measure from 2D video: never answer them with numbers.
UNMEASURED = {
    "weight distribution": r"\bweight (distribution|split|percentage|%)|how much weight|percent of (my )?weight",
    "force or pressure": r"\b(force|pressure|newton|how hard)\b",
    "absolute distances": r"\b(cm|centimet|millimet|inches|inch|metres|meters|feet apart)\b",
    "balance as a number": r"\bbalance (score|percentage|%)\b",
    "heart rate or calories": r"\b(heart rate|calorie|bpm of my heart)\b",
    "body weight, height or age": r"\b(how much do i weigh|my (body )?weight (in|is)|how tall|my height|how old|my age|kilos?|kg|pounds|lbs)\b",
}

SKILL_WORDS = {
    "timing": ["timing", "on time", "on beat", "on the beat", "the beat", "in time", "with the music", "my rhythm", "offbeat", "off beat", "late", "early", "rushing", "behind the beat", "ahead of the beat"],
    "consistency": ["consistent", "consistency", "steady", "spread"],
    "musicality": ["musicality", "musical", "phrasing", "phrase"],
    "footwork": ["footwork", "feet", "foot", "tap", "taps", "steps"],
    "posture": ["posture", "lean", "leaning", "upright", "axis", "back straight"],
    "smoothness": ["smooth", "smoothness", "jerky", "jerk", "flow"],
    "body_movement": ["body movement", "hips", "hip", "isolation", "body roll", "wave", "sensual movement"],
    "turns": ["turn", "turns", "spin", "spinning", "spotting"],
    "partnering": ["partner", "connection", "lead", "follow", "frame", "sync"],
    "variety": ["variety", "boring", "repetitive", "same moves"],
}

METRIC_EXPLAIN = {
    "on_beat": ("steps on the beat", "The share of detected steps that land within ±70 ms of a beat in the song's beat grid."),
    "spread": ("timing spread", "How much your step timing varies around your own average offset, in milliseconds (median absolute deviation). Smaller is steadier."),
    "median offset": ("median offset", "The typical time between a beat and your step landing. Positive means after the beat (late), negative before (early)."),
    "musicality score": ("musicality score", "0–100 estimate: on-beat steps 55%, consistency 25%, breaks marked 12%, taps on 4/8 8%; parts that can't be measured are left out."),
    "smoothness": ("smoothness", "Log dimensionless jerk of the hip centre: how abruptly movement speeds up and slows down. Scored relative to a fixed range; compare with yourself over time."),
    "isolation": ("hip isolation range", "How far the hips move side to side relative to body size (body units)."),
    "overall": ("overall indicator", "The average of the skill indicators that could be measured in this clip. An estimate, not a grade."),
    "reliability": ("reliability", "Each measurement is marked ok, degraded or unavailable depending on how visible the body parts were (occlusion, framing, jitter)."),
}


def detect_intent(text: str, has_bundle: bool, t_sec: float | None) -> dict:
    s = (text or "").lower()
    out = {"intent": "general", "skill": None, "move": None, "metric": None, "unmeasured": None}
    for name, pat in UNMEASURED.items():
        if re.search(pat, s):
            out["unmeasured"] = name
            break
    if re.search(r"\b(explain|what (does|is|are)|meaning|mean)\b", s):
        for k in METRIC_EXPLAIN:
            if k in s or (k == "on_beat" and ("on the beat" in s or "on-beat" in s)):
                out["intent"], out["metric"] = "metric", k
                return out
    if t_sec is not None and re.search(r"\b(here|this (moment|part|bit|point|turn|step)|right now|at this)\b", s):
        out["intent"] = "moment"
        return out
    if re.search(r"\b(break|breaks|stop in the music|music stops)\b", s):
        out["intent"] = "breaks"
        return out
    if re.search(r"\b(practi[cs]e|drill|drills|plan|work on|improve|get better|focus on|what should i)\b", s):
        out["intent"] = "practice"
    flat = s.replace("-", " ")
    for m in kb.moves():
        t = m["title"].lower().replace("-", " ")
        names = [t, t.split(" (")[0]]
        if any(n and n in flat for n in names):
            out["move"] = m["key"]
            if out["intent"] == "general":
                out["intent"] = "move"
            break
    for skill, words in SKILL_WORDS.items():
        if any(re.search(r"\b" + re.escape(w) + r"\b", s) for w in words):
            out["skill"] = skill
            if out["intent"] == "general":
                out["intent"] = "timing" if skill == "timing" else "skill"
            break
    return out


def _dancers(bundle: dict | None) -> list[dict]:
    return (bundle or {}).get("dancers") or []


def _who(d: dict) -> str:
    return f"Dancer {d['dancer'] + 1}" + (f" ({d['role']})" if d.get("role") else "")


def _fact(path: str, value) -> dict:
    return {"source": "analysis", "path": path, "value": value}


def _kb_line(key: str) -> tuple[str, str] | None:
    e = kb.get(key)
    if not e:
        return None
    pts = " ".join(e.get("points", [])[:2])
    return key, f"{e['title']}: {e['summary']}" + (f" {pts}" if pts else "")


def offline_answer(question: str, bundle: dict | None, t_sec: float | None = None, moment: dict | None = None) -> dict:
    intent = detect_intent(question, bool(bundle and bundle.get("available")), t_sec)
    lines, facts, kb_keys = [], [], []

    def add_kb(key):
        kl = _kb_line(key)
        if kl and key not in kb_keys:
            kb_keys.append(key)
            lines.append(kl[1])

    has = bool(bundle and bundle.get("available"))
    if intent["unmeasured"]:
        lines.append(f"PASO can't measure {intent['unmeasured']} from a 2D video, so I won't give you a number for it. "
                     "What I can measure: timing against the beat, footwork balance, posture (torso lean), smoothness, "
                     "hip isolation range, turns and partner sync.")

    if intent["intent"] == "metric":
        name, text = METRIC_EXPLAIN[intent["metric"]]
        lines.append(f"{name[0].upper() + name[1:]}: {text}")
        kb_keys.append("paso.metrics")
    elif intent["intent"] in ("timing", "breaks"):
        tds = [d for d in _dancers(bundle) if d.get("timing") and d["timing"].get("available")]
        if not has:
            lines.append("I need a video with a pose analysis to talk about your timing. Pick a video for this conversation.")
        elif not tds:
            lines.append("This video's song hasn't been analysed in Musicality yet (or too few steps were detected), "
                         "so I can't measure your timing against the beat. Open Musicality and analyse the soundtrack first.")
        for d in tds:
            t = d["timing"]
            i = d["dancer"]
            if intent["intent"] == "timing":
                lines.append(f"{_who(d)}: {t['verdict']}: median offset {t['median_offset_ms']:+.0f} ms, "
                             f"{round(100 * t['on_beat_ratio'])}% of {t['steps']} steps within ±70 ms, spread ±{t['spread_ms']:.0f} ms.")
                facts += [_fact(f"dancers[{i}].timing.median_offset_ms", t["median_offset_ms"]),
                          _fact(f"dancers[{i}].timing.on_beat_ratio", t["on_beat_ratio"]),
                          _fact(f"dancers[{i}].timing.spread_ms", t["spread_ms"])]
                worst = sorted(t.get("by_section", {}).items(), key=lambda kv: -abs(kv[1]["median_ms"]))
                if worst:
                    k, v = worst[0]
                    lines.append(f"  Largest offset by section: {k} ({v['median_ms']:+.0f} ms over {v['steps']} steps).")
                    facts.append(_fact(f"dancers[{i}].timing.by_section.{k}.median_ms", v["median_ms"]))
            else:
                brs = t.get("breaks") or []
                if not brs:
                    lines.append(f"{_who(d)}: no breaks were detected in this song, so there was nothing to mark.")
                else:
                    marked = sum(b["marked"] for b in brs)
                    lines.append(f"{_who(d)}: marked {marked} of {len(brs)} breaks "
                                 f"(a break counts as marked when movement drops below 60% of your usual activity).")
                    facts.append(_fact(f"dancers[{i}].timing.breaks", [{"start": b["start"], "marked": b["marked"]} for b in brs]))
        if intent["intent"] == "timing":
            med = [d["timing"]["median_offset_ms"] for d in tds]
            if med and max(med) > 40:
                add_kb("error.late_steps")
            elif med and min(med) < -40:
                add_kb("error.rushing")
            add_kb("drill.metronome_basic")
        else:
            add_kb("mus.breaks")
            add_kb("drill.break_hits")
    elif intent["intent"] == "moment":
        if not moment:
            lines.append("I don't have analysis data for that moment.")
        else:
            bits = [f"At {moment['t_sec']:.1f} s"]
            if moment.get("count"):
                bits.append(f"the music is on count {moment['count']}")
                facts.append(_fact("moment.count", moment["count"]))
            if moment.get("section"):
                bits.append(f"in the {moment['section']} section")
                facts.append(_fact("moment.section", moment["section"]))
            if moment.get("in_break"):
                bits.append("during a break in the music")
            lines.append(", ".join(bits) + ".")
            ev = moment.get("events_nearby") or []
            if ev:
                kinds = {}
                for e in ev:
                    kinds[e["type"]] = kinds.get(e["type"], 0) + 1
                lines.append("Detected within ±2 s: " + ", ".join(f"{n} {k}{'s' if n > 1 else ''}" for k, n in kinds.items()) + ".")
                facts.append(_fact("moment.events_nearby", len(ev)))
                if "turn" in kinds:
                    add_kb("error.late_turn_exit")
            else:
                lines.append("No steps, taps or turns were detected within two seconds of this moment.")
            if not moment.get("count"):
                lines.append("Analyse the song in Musicality to see which count this moment falls on.")
    elif intent["intent"] == "practice":
        found = False
        for d in _dancers(bundle):
            for f in d.get("findings", [])[:3]:
                found = True
                dr = (f.get("drill") or {})
                lines.append(f"{_who(d)}: {f['title']} ({f['evidence']}) → {dr.get('title', 'practice')}: {dr.get('summary', '')}")
                facts.append(_fact(f"dancers[{d['dancer']}].findings.{f['skill']}", f["evidence"]))
                if dr.get("key") and dr["key"] not in kb_keys:
                    kb_keys.append(dr["key"])
        if not found:
            skill = intent["skill"]
            if skill:
                for e in kb.for_skill(skill, ("drill",))[:2]:
                    add_kb(e["key"])
            else:
                lines.append("I don't have measured weak spots for you yet (choose an analysed video for this conversation). "
                             "A good general starting point:")
                add_kb("drill.metronome_basic")
                add_kb("drill.count_out_loud")
    elif intent["intent"] == "skill":
        skill = intent["skill"]
        for d in _dancers(bundle):
            v = d["profile"]["skills"].get(skill)
            if v and v["available"]:
                shown = ", ".join(map(str, v["value"])) if isinstance(v["value"], list) else v["value"]
                lines.append(f"{_who(d)}: {SKILL_LABELS[skill]} {v['score']:.0f}/100 (estimate) from {shown} {v['unit'] or ''}: {v['basis']}.".replace(" .", "."))
                facts.append(_fact(f"dancers[{d['dancer']}].profile.skills.{skill}", {"score": v["score"], "value": v["value"]}))
            elif v:
                lines.append(f"{_who(d)}: {SKILL_LABELS[skill]} couldn't be measured in this clip ({v['basis']}).")
        tech = [e for e in kb.search(question, limit=6, skill=skill) if e["category"] in ("technique", "error", "drill", "musicality")]
        for e in (tech or kb.for_skill(skill))[:2]:
            add_kb(e["key"])
    if intent["move"]:
        add_kb(intent["move"])
        for r in kb.related(intent["move"])[:2]:
            add_kb(r["key"])
    if not lines or (intent["intent"] == "general" and not kb_keys):
        hits = kb.search(question, limit=3)
        if hits:
            for e in hits[:2]:
                add_kb(e["key"])
        else:
            lines.append("I don't have anything in the PASO knowledge base about that yet. Try asking about timing, "
                         "breaks, a move (for example 'cross-body lead'), a skill, or what to practise.")
    if has and not facts and intent["intent"] == "general":
        lines.append("Ask about your timing, breaks, a skill or what to practise to get answers from this video's analysis.")
    return {"content": "\n".join(lines).strip(), "intent": intent["intent"],
            "grounding": {"facts": facts, "kb": [k for k in kb_keys if k != "paso.metrics"],
                          "metric_definition": intent["metric"]}}


# ── LLM prompt ───────────────────────────────────────────────────────────────

SYSTEM_RULES = """You are PASO Coach, a bachata dance coach inside the PASO app.
Rules:
- Base every statement about the dancer on the ANALYSIS BUNDLE in the user's message. Quote values with their units.
- Values are estimates from 2D video. Treat 'reliability: degraded/unavailable' as "the video doesn't show enough to judge".
- Never state weight distribution, force, pressure, balance or absolute distances as facts: PASO doesn't measure them.
- If the bundle can't answer the question, say so plainly and suggest how to get the data (analyse the song in Musicality, film with feet in frame, run pose analysis in Studio).
- Technique advice must come from the PASO KNOWLEDGE excerpts below; name the drill you recommend by its title.
- Be concise: at most 3 short paragraphs or 5 bullets. Plain text, no markdown headings.

PASO KNOWLEDGE (original PASO content):
"""


def system_prompt() -> str:
    """Stable (cacheable) prefix: rules + a compact index of the whole knowledge base."""
    lines = [SYSTEM_RULES]
    for e in sorted(kb.all_entries(), key=lambda x: x["key"]):
        lines.append(f"[{e['key']}] {e['title']}: {e['summary']}")
    return "\n".join(lines)


def llm_messages(question: str, bundle: dict | None, history: list[dict], moment: dict | None = None) -> tuple[list[dict], list[str]]:
    """Messages for the gateway and the KB keys given in full detail."""
    hits = kb.search(question, limit=4)
    detail = [{"key": e["key"], "title": e["title"], "summary": e["summary"], "points": e.get("points", [])} for e in hits]
    msgs = []
    for m in history[-10:]:
        if m["role"] in ("user", "assistant") and m.get("content"):
            if msgs and msgs[-1]["role"] == m["role"]:
                msgs[-1]["content"] += "\n" + m["content"]
            else:
                msgs.append({"role": m["role"], "content": m["content"]})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    payload = {"analysis_bundle": bundle, "moment": moment, "relevant_knowledge": detail}
    msgs.append({"role": "user", "content": "ANALYSIS BUNDLE AND CONTEXT (JSON):\n"
                 + json.dumps(payload, separators=(",", ":"), default=str) + "\n\nQUESTION: " + question})
    return msgs, [d["key"] for d in detail]
