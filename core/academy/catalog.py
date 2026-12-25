"""Course catalog: load, index and validate the Academy content (pure, no I/O beyond the JSON files)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
SOURCES = ("timing", "music", "movement", "profile", "turn_timing", "self")
OPS = (">=", "<=", "between")


@lru_cache(maxsize=1)
def _load() -> dict:
    courses = {}
    for f in sorted(DATA.glob("*.json")):
        c = json.loads(f.read_text(encoding="utf-8"))
        courses[c["key"]] = c
    return courses


def courses() -> list[dict]:
    return list(_load().values())


def course(key: str) -> dict | None:
    return _load().get(key)


def lessons(course_key: str) -> list[dict]:
    """Lessons in course order, each with its module key/title attached."""
    c = course(course_key)
    if not c:
        return []
    out = []
    for m in c["modules"]:
        for lesson in m["lessons"]:
            out.append({**lesson, "module_key": m["key"], "module_title": m["title"]})
    return out


def lesson(course_key: str, lesson_key: str) -> dict | None:
    return next((x for x in lessons(course_key) if x["key"] == lesson_key), None)


def drill(course_key: str, lesson_key: str, drill_key: str) -> dict | None:
    ls = lesson(course_key, lesson_key)
    if not ls:
        return None
    return next((d for d in ls["drills"] if d["key"] == drill_key), None)


def is_measurable(d: dict) -> bool:
    return any(c["source"] != "self" for c in d["criteria"])


def summary(c: dict) -> dict:
    ls = lessons(c["key"])
    return {"key": c["key"], "title": c["title"], "level": c.get("level"), "summary": c["summary"],
            "version": c.get("version"), "modules": len(c["modules"]), "lessons": len(ls),
            "drills": sum(len(x["drills"]) for x in ls)}


def validate(kb_get) -> list[str]:
    """Content problems: unknown KB keys, malformed criteria, duplicate keys. kb_get(key) -> entry|None."""
    problems = []
    for c in courses():
        seen = set()
        for ls in lessons(c["key"]):
            where = f"{c['key']}/{ls['key']}"
            if ls["key"] in seen:
                problems.append(f"{where}: duplicate lesson key")
            seen.add(ls["key"])
            for k in ls.get("mistakes", []) + ls.get("knowledge", []):
                if not kb_get(k):
                    problems.append(f"{where}: unknown knowledge key {k}")
            if not ls.get("drills"):
                problems.append(f"{where}: no drills")
            dkeys = set()
            for d in ls.get("drills", []):
                if d["key"] in dkeys:
                    problems.append(f"{where}/{d['key']}: duplicate drill key")
                dkeys.add(d["key"])
                if d.get("kb_drill") and not kb_get(d["kb_drill"]):
                    problems.append(f"{where}/{d['key']}: unknown kb_drill {d['kb_drill']}")
                if not d.get("criteria"):
                    problems.append(f"{where}/{d['key']}: no criteria")
                for cr in d.get("criteria", []):
                    if cr.get("source") not in SOURCES:
                        problems.append(f"{where}/{d['key']}/{cr.get('id')}: bad source")
                    if cr.get("source") != "self":
                        if cr.get("op") not in OPS or "metric" not in cr or "target" not in cr:
                            problems.append(f"{where}/{d['key']}/{cr.get('id')}: incomplete measurable criterion")
                        if cr.get("op") == "between" and not (isinstance(cr["target"], list) and len(cr["target"]) == 2):
                            problems.append(f"{where}/{d['key']}/{cr.get('id')}: 'between' needs [lo, hi]")
    return problems
