"""Round draws for Jack & Jill practice: song (or procedural rhythm), role, spotlight challenge
and time limit. Pure and seedable: the same seed and inputs give the same round."""

from __future__ import annotations

import random

DRAW_VERSION = "paso.arena.draw.v1"
PRELIM_SEC, FINAL_SEC = 90, 120
RHYTHM_BPM = (105, 155)

# check: how the challenge is verified from the analysis (None = self-check by the dancer).
# needs: what the music must contain for the challenge to make sense.
CHALLENGES = [
    {"key": "hit_breaks", "text": "Mark every break in the music: freeze, pose or dip.",
     "check": {"type": "breaks_marked", "min_ratio": 1.0}, "needs": "breaks"},
    {"key": "footwork_mambo", "text": "Show footwork in the mambo section.",
     "check": {"type": "steps_in_section", "section": "mambo", "min": 8}, "needs": "mambo"},
    {"key": "two_turns", "text": "Use at least two turns.", "check": {"type": "turns", "min": 2}, "needs": None},
    {"key": "one_pause", "text": "Include at least one deliberate pause on the music.",
     "check": {"type": "pauses", "min": 1}, "needs": None},
    {"key": "on_beat_70", "text": "Keep at least 70% of your steps on the beat.",
     "check": {"type": "on_beat", "min": 0.7}, "needs": "grid"},
    {"key": "closed_phrase", "text": "Stay in closed position for one full 8-count.", "check": None, "needs": None},
    {"key": "majao_body", "text": "Use body movement when the music softens (majao).", "check": None, "needs": "majao"},
    {"key": "styling_accents", "text": "Hit three musical accents with styling.", "check": None, "needs": None},
]


def challenge_by_key(key: str) -> dict | None:
    return next((dict(c) for c in CHALLENGES if c["key"] == key), None)


def rhythm_track(rng: random.Random, seconds: int, density: float = 0.25) -> dict:
    """Procedural PASO rhythm (played in the browser by PasoAudio.Metronome, mode 'rhythm')."""
    bpm = rng.randint(*RHYTHM_BPM)
    beats = int(seconds * bpm / 60)
    breaks = []
    for phrase in range(2, beats // 8):
        if rng.random() < density:
            b0 = phrase * 8
            breaks += [b0, b0 + 1] + ([b0 + 2, b0 + 3] if rng.random() < 0.4 else [])
    return {"type": "rhythm", "title": f"PASO rhythm at {bpm} BPM", "bpm": bpm, "beats": beats, "breaks": breaks,
            "sections": ["derecho"] + (["break"] if breaks else []), "has_breaks": bool(breaks)}


def _song(s: dict) -> dict:
    kinds = list(s.get("sections") or [])
    return {"type": "song", "analysis_id": s["id"], "title": s.get("title") or "Untitled song", "bpm": s.get("bpm"),
            "video_id": s.get("video_id"), "duration_sec": s.get("duration_sec"), "sections": kinds,
            "has_breaks": (s.get("breaks") or 0) > 0, "playable": bool(s.get("video_id"))}


def _fits(ch: dict, song: dict) -> bool:
    need = ch.get("needs")
    if need is None:
        return True
    if need == "breaks":
        return bool(song.get("has_breaks"))
    if need == "grid":
        return song["type"] == "song"
    return need in (song.get("sections") or [])


def draw_round(seed: int, songs: list[dict], mode: str = "auto", role_pref: str = "either",
               round_no: int = 1, used_song_ids: list[int] | None = None, used_challenges: list[str] | None = None) -> dict:
    """songs: Musicality summaries ({id, title, bpm, duration_sec, video_id, sections[], breaks})."""
    rng = random.Random(seed)
    limit = FINAL_SEC if round_no >= 3 else PRELIM_SEC
    used = set(used_song_ids or [])
    pool = [s for s in songs if s.get("bpm")]
    with_video = [s for s in pool if s.get("video_id")]
    # prefer unused playable songs, then any playable song, then unused/any song the user plays themselves
    playable = ([s for s in with_video if s["id"] not in used] or with_video
                or [s for s in pool if s["id"] not in used] or pool)
    if mode == "rhythm" or (mode == "auto" and not playable) or (mode == "songs" and not playable):
        song = rhythm_track(rng, limit)
        if mode == "songs":
            song["note"] = "No analysed songs yet: using the PASO rhythm. Analyse songs in Musicality."
    else:
        song = _song(rng.choice(sorted(playable, key=lambda s: s["id"])))
    options = [c for c in CHALLENGES if _fits(c, song)]
    unused = [c for c in options if c["key"] not in set(used_challenges or [])] or options
    challenge = dict(rng.choice(unused))
    role = role_pref if role_pref in ("lead", "follow") else rng.choice(["lead", "follow"])
    return {"version": DRAW_VERSION, "seed": seed, "round_no": round_no, "song": song, "challenge": challenge,
            "role": role, "time_limit_sec": limit, "stage": "final" if round_no >= 3 else "prelim"}
