"""Row helpers for feature tables, independent of Flask.

The generic Repository passes values straight to psycopg2, which does not adapt
dicts/lists to JSONB, so JSON columns are written as strings and parsed on read
(psycopg2 returns JSONB already decoded; fakes may return strings).
"""

from __future__ import annotations

import datetime as _dt
import json
from typing import Any


def to_jsonb(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, separators=(",", ":"), allow_nan=False, default=str)


def from_jsonb(value: Any, default: Any = None) -> Any:
    if value is None:
        return default
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return value


def decode_row(row: dict | None, json_cols: tuple[str, ...] = ()) -> dict | None:
    """Copy of a row with JSON columns parsed and datetimes/decimals made JSON-safe."""
    if row is None:
        return None
    out = {}
    for k, v in row.items():
        if k in json_cols:
            out[k] = from_jsonb(v)
        elif isinstance(v, (_dt.datetime, _dt.date)):
            out[k] = v.isoformat()
        elif v.__class__.__name__ == "Decimal":
            out[k] = float(v)
        else:
            out[k] = v
    return out


def as_datetime(v: Any) -> _dt.datetime | None:
    """Parse a stored timestamp (datetime or ISO string) to an aware UTC datetime."""
    if v is None or v == "":
        return None
    if isinstance(v, _dt.datetime):
        d = v
    elif isinstance(v, _dt.date):
        d = _dt.datetime(v.year, v.month, v.day)
    else:
        try:
            d = _dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=_dt.timezone.utc)


def utcnow() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def clean_text(v: Any, max_len: int = 2000) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s[:max_len] if s else None


def as_float(v: Any, lo: float | None = None, hi: float | None = None) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    if lo is not None and f < lo:
        return None
    if hi is not None and f > hi:
        return None
    return f
