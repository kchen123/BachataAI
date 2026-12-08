"""Read table columns, types, defaults and foreign keys from migrations/*.sql.

Lets the local store behave like Postgres (every column present, defaults applied, JSON
decoded, ON DELETE CASCADE / SET NULL honoured) without a database server.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

_SKIP = ("primary key", "unique", "foreign key", "constraint", "check", "exclude")


@dataclass
class Column:
    name: str
    type: str
    default: object = None          # python value, or "now" / "today" sentinels
    ref_table: str | None = None
    on_delete: str | None = None    # "cascade" | "set null" | None


@dataclass
class Table:
    name: str
    columns: dict[str, Column] = field(default_factory=dict)


def _split_top(body: str) -> list[str]:
    out, depth, cur = [], 0, []
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur)); cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        out.append("".join(cur))
    return out


def _default(expr: str | None, typ: str):
    if expr is None:
        return None
    e = expr.strip()
    low = e.lower()
    if low.startswith(("now()", "current_timestamp")):
        return "now"
    if low.startswith("current_date"):
        return "today"
    if low in ("true", "false"):
        return low == "true"
    if low == "null":
        return None
    m = re.match(r"'(.*)'(::\w+)?$", e, re.S)
    if m:
        s = m.group(1).replace("''", "'")
        if "json" in typ:
            try:
                return json.loads(s)
            except ValueError:
                return s
        return s
    try:
        return int(e)
    except ValueError:
        try:
            return float(e)
        except ValueError:
            return None


def _column(defn: str) -> Column | None:
    d = " ".join(defn.split())
    if not d or d.lower().startswith(_SKIP):
        return None
    m = re.match(r'"?(\w+)"?\s+(.+)$', d)
    if not m:
        return None
    name, rest = m.group(1), m.group(2)
    typ = re.split(r"\s+(?:not|null|default|references|primary|unique|check|constraint)\b", rest, 1, re.I)[0].lower().strip()
    dm = re.search(r"\bdefault\s+('(?:[^']|'')*'(?:::\w+)?|\w+\(\)|[\w.\-]+)", rest, re.I)
    rm = re.search(r"\breferences\s+([\w.]+)", rest, re.I)
    od = re.search(r"\bon\s+delete\s+(cascade|set\s+null)", rest, re.I)
    return Column(name=name, type=typ, default=_default(dm.group(1) if dm else None, typ),
                  ref_table=rm.group(1).lower() if rm else None,
                  on_delete=" ".join(od.group(1).lower().split()) if od else None)


def load_schema(migrations_dir: Path) -> dict[str, Table]:
    tables: dict[str, Table] = {}
    for f in sorted(Path(migrations_dir).glob("*.sql")):
        sql = re.sub(r"--[^\n]*", "", f.read_text(encoding="utf-8"))
        for m in re.finditer(r"create\s+table\s+(?:if\s+not\s+exists\s+)?([\w.]+)\s*\(", sql, re.I):
            start, depth, i = m.end(), 1, m.end()
            while depth and i < len(sql):
                depth += {"(": 1, ")": -1}.get(sql[i], 0)
                i += 1
            t = tables.setdefault(m.group(1).lower(), Table(m.group(1).lower()))
            for part in _split_top(sql[start:i - 1]):
                c = _column(part)
                if c:
                    t.columns[c.name] = c
        for m in re.finditer(r"alter\s+table\s+([\w.]+)\s+add\s+column\s+(?:if\s+not\s+exists\s+)?([^;]+);", sql, re.I):
            c = _column(m.group(2))
            if c:
                tables.setdefault(m.group(1).lower(), Table(m.group(1).lower())).columns[c.name] = c
        for m in re.finditer(r"alter\s+table\s+([\w.]+)\s+drop\s+column\s+(?:if\s+exists\s+)?(\w+)", sql, re.I):
            tables.get(m.group(1).lower(), Table("")).columns.pop(m.group(2), None)
        for m in re.finditer(r"drop\s+table\s+(?:if\s+exists\s+)?([\w.]+)", sql, re.I):
            tables.pop(m.group(1).lower(), None)
    return tables
