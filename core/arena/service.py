"""Arena persistence (generic repository operations only, no Flask)."""

from __future__ import annotations

from core.shared.db import clean_text, decode_row, to_jsonb

T_SESSIONS = "bachata.arena_sessions"
T_RUNS = "bachata.arena_runs"
SESSION_JSON = ("settings",)
RUN_JSON = ("song", "challenge", "self_scores", "rubric")
KINDS = ("jnj_practice", "competition")
LEVELS = ("beginner", "improver", "intermediate", "advanced")
ROLES = ("lead", "follow", "either")
MODES = ("auto", "songs", "rhythm")


def session_row(row):
    return decode_row(row, SESSION_JSON)


def run_row(row):
    return decode_row(row, RUN_JSON)


def list_sessions(repo, user_id: int) -> list[dict]:
    rows = sorted(repo.select(T_SESSIONS, {"user_id": user_id}), key=lambda r: r["id"], reverse=True)
    out = []
    for r in rows:
        s = session_row(r)
        runs = repo.select(T_RUNS, {"session_id": r["id"]})
        s["runs"] = len(runs)
        s["scored_runs"] = sum(1 for x in runs if x.get("total_score") is not None)
        out.append(s)
    return out


def runs_for(repo, session_id: int) -> list[dict]:
    return [run_row(r) for r in sorted(repo.select(T_RUNS, {"session_id": session_id}), key=lambda r: (r.get("round_no") or 0, r["id"]))]


def validate_session(body: dict) -> tuple[dict, str | None]:
    kind = body.get("kind") or "jnj_practice"
    if kind not in KINDS:
        return {}, "kind must be jnj_practice or competition"
    level = body.get("level") or None
    if level and level not in LEVELS:
        return {}, "unknown level"
    role = body.get("role") or "either"
    if role not in ROLES:
        return {}, "role must be lead, follow or either"
    settings = body.get("settings") if isinstance(body.get("settings"), dict) else {}
    mode = settings.get("mode") or "auto"
    if mode not in MODES:
        return {}, "mode must be auto, songs or rhythm"
    data = {"kind": kind, "level": level, "role": role,
            "title": clean_text(body.get("title"), 120) or ("Competition prep" if kind == "competition" else "Jack & Jill practice"),
            "settings": {"mode": mode}}
    if kind == "competition":
        from core.arena.plan import _d
        d = _d(body.get("competition_date"))
        if not d:
            return {}, "competition_date (YYYY-MM-DD) is required"
        data["competition_date"] = d.isoformat()
        data["competition_name"] = clean_text(body.get("competition_name"), 160)
    return data, None


def create_session(repo, user_id: int, data: dict) -> dict:
    row = dict(data)
    row["settings"] = to_jsonb(row.get("settings") or {})
    row["user_id"] = user_id
    row["status"] = "active"
    return session_row(repo.add(T_SESSIONS, row))


def update_settings(repo, session: dict, patch: dict) -> dict:
    settings = dict(session.get("settings") or {})
    settings.update(patch)
    return session_row(repo.update(T_SESSIONS, session["id"], {"settings": to_jsonb(settings)}))


def add_run(repo, session: dict, user_id: int, drawn: dict) -> dict:
    challenge = dict(drawn["challenge"])
    challenge.update({"role": drawn["role"], "time_limit_sec": drawn["time_limit_sec"], "stage": drawn["stage"],
                      "seed": drawn["seed"], "draw_version": drawn["version"]})
    return run_row(repo.add(T_RUNS, {"session_id": session["id"], "user_id": user_id, "round_no": drawn["round_no"],
                                     "song": to_jsonb(drawn["song"]), "challenge": to_jsonb(challenge)}))


def sanitize_self_scores(raw) -> dict:
    out = {}
    if not isinstance(raw, dict):
        return out
    for k in ("timing", "musicality", "technique", "connection", "variety"):
        try:
            v = float(raw.get(k))
        except (TypeError, ValueError):
            continue
        if 0 <= v <= 10:
            out[k] = round(v, 1)
    if "challenge_done" in raw:
        out["challenge_done"] = bool(raw["challenge_done"])
    return out
