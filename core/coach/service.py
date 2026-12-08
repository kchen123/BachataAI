"""Coach persistence (repository-level, no Flask): threads, messages, cached reports, usage."""

from __future__ import annotations

from core.shared.db import clean_text, decode_row, to_jsonb

T_THREADS = "bachata.coach_threads"
T_MESSAGES = "bachata.coach_messages"
T_REPORTS = "bachata.coach_reports"
T_USAGE = "bachata.llm_usage"


def cached_report(repo, user_id: int, video_id: int, key: str) -> dict | None:
    rows = [r for r in repo.select(T_REPORTS, {"user_id": user_id, "video_id": video_id}) if r.get("cache_key") == key]
    if not rows:
        return None
    row = decode_row(max(rows, key=lambda r: r["id"]), ("report",))
    return row["report"]


def save_report(repo, user_id: int, video_id: int, key: str, report: dict, provider: str, model: str | None) -> None:
    repo.add(T_REPORTS, {"user_id": user_id, "video_id": video_id, "cache_key": key, "provider": provider,
                         "model": model, "report": to_jsonb(report)})


def threads(repo, user_id: int) -> list[dict]:
    rows = [decode_row(r) for r in repo.select(T_THREADS, {"user_id": user_id})]
    return sorted(rows, key=lambda r: (str(r.get("updated_at") or ""), r["id"]), reverse=True)


def create_thread(repo, user_id: int, video_id: int | None, title: str | None) -> dict:
    return decode_row(repo.add(T_THREADS, {"user_id": user_id, "video_id": video_id,
                                           "title": clean_text(title, 120) or "New conversation"}))


def messages(repo, thread_id: int) -> list[dict]:
    rows = [decode_row(r, ("grounding",)) for r in repo.select(T_MESSAGES, {"thread_id": thread_id})]
    return sorted(rows, key=lambda r: r["id"])


def add_message(repo, thread_id: int, user_id: int, role: str, content: str, **extra) -> dict:
    data = {"thread_id": thread_id, "user_id": user_id, "role": role, "content": content}
    for k in ("provider", "model", "tokens_in", "tokens_out", "cost_usd"):
        if extra.get(k) is not None:
            data[k] = extra[k]
    if extra.get("grounding") is not None:
        data["grounding"] = to_jsonb(extra["grounding"])
    return decode_row(repo.add(T_MESSAGES, data), ("grounding",))


def touch_thread(repo, thread_id: int, title: str | None = None) -> None:
    repo.update(T_THREADS, thread_id, {"title": clean_text(title, 120)} if title else {"title": repo.get(T_THREADS, thread_id)["title"]})


def delete_thread(repo, thread_id: int) -> None:
    for m in repo.select(T_MESSAGES, {"thread_id": thread_id}):  # fakes have no FK cascade
        repo.delete(T_MESSAGES, m["id"])
    repo.delete(T_THREADS, thread_id)


def usage_totals(repo, user_id: int) -> dict:
    rows = repo.select(T_USAGE, {"user_id": user_id})
    tot = {"calls": len(rows), "tokens_in": 0, "tokens_out": 0, "cached_tokens": 0, "cost_usd": 0.0, "by_feature": {}}
    for r in rows:
        for k in ("tokens_in", "tokens_out", "cached_tokens"):
            tot[k] += int(r.get(k) or 0)
        c = float(r.get("cost_usd") or 0)
        tot["cost_usd"] += c
        f = tot["by_feature"].setdefault(r.get("feature") or "other", {"calls": 0, "cost_usd": 0.0})
        f["calls"] += 1
        f["cost_usd"] = round(f["cost_usd"] + c, 6)
    tot["cost_usd"] = round(tot["cost_usd"], 6)
    return tot
