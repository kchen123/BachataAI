"""Load the knowledge base and search it (BM25 over title, summary, points and tags).

Content is original PASO writing in core/knowledge/data/*.json (no third-party text).
Entries share one shape: key, category, title, summary, points[], plus optional family,
level, style[], roles[], skills[], drills[], errors[], tags[], measure{}.
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
CATEGORIES = ("move", "technique", "error", "drill", "musicality", "style", "term")
SKILLS = ("timing", "consistency", "footwork", "posture", "smoothness", "body_movement",
          "turns", "partnering", "musicality", "variety")
_STOP = set("a an the and or of to in on for with is are be it as at by this that your you from into not".split())


def _tok(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-záéíóúñü0-9]+", (text or "").lower()) if w not in _STOP and len(w) > 1]


@lru_cache(maxsize=1)
def _load() -> tuple[dict, list[dict], str]:
    entries, versions = {}, []
    for f in sorted(DATA.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        versions.append(d.get("version", f.stem))
        for e in d["entries"]:
            e = dict(e)
            e.setdefault("category", e["key"].split(".", 1)[0])
            if e["category"] == "move" or e["key"].startswith("move."):
                e["category"] = "move"
            for k in ("points", "skills", "drills", "errors", "tags", "style", "roles"):
                e.setdefault(k, [])
            if e["key"] in entries:
                raise ValueError(f"duplicate knowledge key {e['key']}")
            entries[e["key"]] = e
    docs = []
    for e in entries.values():
        text = " ".join([e["title"]] * 3 + [e["summary"]] + e["points"] + e["tags"] * 2 + e["skills"] + e["style"]
                        + [e.get("family") or "", e["category"]])
        docs.append({"key": e["key"], "tokens": _tok(text)})
    return entries, docs, "+".join(versions)


def version() -> str:
    return _load()[2]


def get(key: str) -> dict | None:
    e = _load()[0].get(key)
    return dict(e) if e else None


def all_entries(category: str | None = None) -> list[dict]:
    return [dict(e) for e in _load()[0].values() if category is None or e["category"] == category]


def moves() -> list[dict]:
    return all_entries("move")


def search(query: str = "", category: str | None = None, limit: int = 8, skill: str | None = None) -> list[dict]:
    entries, docs, _ = _load()
    pool = [d for d in docs if (category is None or entries[d["key"]]["category"] == category)
            and (skill is None or skill in entries[d["key"]]["skills"])]
    q = _tok(query)
    if not q:
        return [dict(entries[d["key"]]) for d in pool][:limit]
    n = len(docs)
    avg = sum(len(d["tokens"]) for d in docs) / max(1, n)
    df = {}
    for d in docs:
        for t in set(d["tokens"]):
            df[t] = df.get(t, 0) + 1
    scored = []
    for d in pool:
        tf = {}
        for t in d["tokens"]:
            tf[t] = tf.get(t, 0) + 1
        s = 0.0
        for t in q:
            # prefix match lets "turn" find "turns", "spinning" find "spin"
            f = tf.get(t, 0) or sum(v for k, v in tf.items() if len(t) > 3 and (k.startswith(t[:5]) or t.startswith(k)) and len(k) > 3)
            if not f:
                continue
            idf = math.log(1 + (n - df.get(t, 1) + 0.5) / (df.get(t, 1) + 0.5))
            s += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * len(d["tokens"]) / avg))
        if s > 0:
            scored.append((s, d["key"]))
    scored.sort(key=lambda x: -x[0])
    return [dict(entries[k]) | {"score": round(s, 3)} for s, k in scored[:limit]]


def for_skill(skill: str, categories: tuple[str, ...] = ("drill", "technique", "error")) -> list[dict]:
    return [dict(e) for e in _load()[0].values() if skill in e["skills"] and e["category"] in categories]


def related(key: str) -> list[dict]:
    e = get(key)
    if not e:
        return []
    keys = list(e.get("drills", [])) + list(e.get("errors", []))
    return [x for x in (get(k) for k in keys) if x]


def validate() -> list[str]:
    """Problems in the content (dangling references, unknown skills). Used by tests."""
    entries = _load()[0]
    problems = []
    for e in entries.values():
        for ref in e.get("drills", []) + e.get("errors", []):
            if ref not in entries:
                problems.append(f"{e['key']} → missing {ref}")
        for s in e.get("skills", []):
            if s not in SKILLS:
                problems.append(f"{e['key']} → unknown skill {s}")
        if e["category"] not in CATEGORIES:
            problems.append(f"{e['key']} → unknown category {e['category']}")
    return problems
