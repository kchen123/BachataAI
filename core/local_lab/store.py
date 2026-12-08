"""Persistent local data store with the generic Repository interface (add/get/select/update/
delete/execute), saved to one file on disk after every write so demo data survives restarts.

Behaves like the Postgres schema in migrations/: every column present with its default,
JSON columns decoded, timestamps/dates typed, created_at/updated_at maintained, IN filters,
ORDER BY, LIMIT/OFFSET, and ON DELETE CASCADE / SET NULL.

The file is a pickle written only by this process to a local, git-ignored folder.
"""

from __future__ import annotations

import json
import os
import pickle
import threading
from datetime import date, datetime, timezone
from pathlib import Path

from core.local_lab.schema import Table, load_schema

FORMAT_VERSION = 1


def _now():
    return datetime.now(timezone.utc)


def _coerce(col, v):
    if col is None or v is None:
        return v
    t = col.type
    if "json" in t and isinstance(v, (str, bytes)):
        try:
            return json.loads(v)
        except ValueError:
            return v
    if t.startswith("timestamp") and isinstance(v, str):
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            return v
    if t == "date" and isinstance(v, str):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return v
    if t == "date" and isinstance(v, datetime):
        return v.date()
    return v


def _sort_key(v):
    # NULLs last (Postgres ASC default); mixed types compared by type name first
    if v is None:
        return (1, "", 0)
    if isinstance(v, datetime) and v.tzinfo is None:
        v = v.replace(tzinfo=timezone.utc)
    if isinstance(v, (int, float, bool)):
        return (0, "num", v)
    if isinstance(v, (datetime, date)):
        return (0, "time", v.isoformat())
    return (0, type(v).__name__, v if isinstance(v, str) else str(v))


class LocalStore:
    def __init__(self, path: Path, migrations_dir: Path):
        self.path = Path(path)
        self.schema: dict[str, Table] = load_schema(migrations_dir)
        self.lock = threading.RLock()
        self.tables: dict[str, dict[int, dict]] = {}
        self.seq: dict[str, int] = {}
        if self.path.exists():
            with open(self.path, "rb") as f:
                data = pickle.load(f)
            if data.get("format") == FORMAT_VERSION:
                self.tables, self.seq = data["tables"], data["seq"]

    # ── persistence ──────────────────────────────────────────────────────────
    def save(self):
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            with open(tmp, "wb") as f:
                pickle.dump({"format": FORMAT_VERSION, "tables": self.tables, "seq": self.seq}, f)
            os.replace(tmp, self.path)

    def is_empty(self) -> bool:
        return not any(self.tables.values())

    # ── helpers ──────────────────────────────────────────────────────────────
    def _t(self, table):
        return self.tables.setdefault(table.lower(), {})

    def _cols(self, table):
        t = self.schema.get(table.lower())
        return t.columns if t else {}

    def _row(self, table, data, existing=None):
        cols = self._cols(table)
        row = dict(existing or {})
        if existing is None:
            for name, c in cols.items():
                if name == "id":
                    continue
                d = c.default
                row[name] = _now() if d == "now" else date.today() if d == "today" else \
                    (json.loads(json.dumps(d)) if isinstance(d, (dict, list)) else d)
        for k, v in data.items():
            row[k] = _coerce(cols.get(k), v)
        return row

    # ── Repository interface ─────────────────────────────────────────────────
    def add(self, table, data):
        with self.lock:
            data = dict(data)
            rid = data.pop("id", None)
            key = table.lower()
            if rid is None:
                rid = self.seq.get(key, 0) + 1
            self.seq[key] = max(self.seq.get(key, 0), rid)
            row = self._row(table, data)
            row["id"] = rid
            if not row.get("created_at"):
                row["created_at"] = _now()
            self._t(table)[rid] = row
            self.save()
            return dict(row)

    def get(self, table, id):
        with self.lock:
            r = self._t(table).get(id)
            return dict(r) if r else None

    def select(self, table, filters=None, order_by=None, limit=None, offset=None):
        with self.lock:
            rows = []
            for r in self._t(table).values():
                ok = True
                for k, v in (filters or {}).items():
                    if isinstance(v, (list, tuple, set)):
                        ok = r.get(k) in v
                    else:
                        ok = r.get(k) == v
                    if not ok:
                        break
                if ok:
                    rows.append(dict(r))
        if order_by:
            for part in reversed([p.strip() for p in order_by.split(",") if p.strip()]):
                bits = part.split()
                col, desc = bits[0], len(bits) > 1 and bits[1].lower() == "desc"
                rows.sort(key=lambda r: _sort_key(r.get(col)), reverse=desc)
        else:
            rows.sort(key=lambda r: r.get("id") or 0)
        rows = rows[(offset or 0):]
        return rows[:limit] if limit else rows

    def update(self, table, id, data):
        with self.lock:
            r = self._t(table).get(id)
            if r is None:
                return None
            new = self._row(table, data, existing=r)
            new["updated_at"] = _now()
            self._t(table)[id] = new
            self.save()
            return dict(new)

    def delete(self, table, id):
        with self.lock:
            if self._t(table).pop(id, None) is None:
                return False
            self._on_delete(table.lower(), id)
            self.save()
            return True

    def _on_delete(self, table, id):
        for tname, t in self.schema.items():
            for c in t.columns.values():
                if c.ref_table != table or not c.on_delete:
                    continue
                for rid, row in list(self._t(tname).items()):
                    if row.get(c.name) != id:
                        continue
                    if c.on_delete == "cascade":
                        self._t(tname).pop(rid, None)
                        self._on_delete(tname, rid)
                    else:
                        row[c.name] = None

    def execute(self, sql, params=None, fetch=None):
        return [] if fetch in ("all", "all_dicts") else None
