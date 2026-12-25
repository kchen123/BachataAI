"""Compact pose storage and content-addressed caching of analysis artefacts.

Compact format ("paso.pose.c1"): landmarks quantised to uint16 (1/65535 of the image
axis ≈ 0.03 px at 1080p) and confidence to uint8, stored as a gzip'd npz. Typically
~10-20× smaller than the pose JSON, lossless for practical purposes.

Cache keys are content-addressed: sha256(pose bytes) + config hash + algorithm
versions, so a result is recomputed only when the input, config or code changes.
Backends: in-memory (tests), local directory (dev/benchmark), GCS (existing bucket;
no new infrastructure).
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import threading

import numpy as np

from core.movement.schema import PoseSequence, config_hash, versions

COMPACT_FORMAT = "paso.pose.c1"


# ── compact pose encoding ───────────────────────────────────────────────────

def encode_compact(seq: PoseSequence) -> bytes:
    """PoseSequence → gzip'd npz bytes (x stored normalised by width, as in pose JSON)."""
    xy = seq.xy.copy()
    xy[..., 0] = xy[..., 0] / seq.aspect
    missing = ~np.isfinite(xy).all(axis=-1)
    q = np.clip(np.nan_to_num(xy, nan=0.0), 0, 1) * 65534
    q = np.round(q).astype(np.uint16) + 1
    q[missing] = 0                                  # 0 = missing
    c = np.round(np.clip(seq.conf, 0, 1) * 255).astype(np.uint8)
    meta = {"format": COMPACT_FORMAT, "layout": seq.layout, "track_ids": seq.track_ids, "roles": seq.roles,
            "aspect": seq.aspect, "aspect_known": seq.aspect_known, "fps": seq.fps, "source": seq.source}
    buf = io.BytesIO()
    np.savez(buf, xy=q, conf=c, ts=seq.timestamps.astype(np.float64), fn=seq.frame_nums.astype(np.int64),
             meta=np.frombuffer(json.dumps(meta).encode(), dtype=np.uint8))
    return gzip.compress(buf.getvalue(), compresslevel=6)


def decode_compact(data: bytes) -> PoseSequence:
    z = np.load(io.BytesIO(gzip.decompress(data)), allow_pickle=False)
    meta = json.loads(bytes(z["meta"]).decode())
    if meta.get("format") != COMPACT_FORMAT:
        raise ValueError("unknown compact pose format")
    q = z["xy"].astype(np.float64)
    xy = (q - 1) / 65534
    xy[q == 0] = np.nan
    xy[..., 0] *= meta["aspect"]
    return PoseSequence(layout=meta["layout"], timestamps=z["ts"], frame_nums=z["fn"], xy=xy,
                        conf=z["conf"].astype(np.float64) / 255, track_ids=meta["track_ids"],
                        roles=meta["roles"], aspect=meta["aspect"], aspect_known=meta["aspect_known"],
                        fps=meta["fps"], source=meta.get("source", {}))


def size_report(pose_json_bytes: int, seq: PoseSequence) -> dict:
    compact = len(encode_compact(seq))
    return {"pose_json_bytes": pose_json_bytes, "compact_bytes": compact,
            "ratio": round(pose_json_bytes / max(compact, 1), 1),
            "bytes_per_frame_json": round(pose_json_bytes / max(seq.n_frames, 1)),
            "bytes_per_frame_compact": round(compact / max(seq.n_frames, 1))}


# ── content-addressed keys ───────────────────────────────────────────────────

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def analysis_key(pose_hash: str, cfg: dict, extra: dict | None = None) -> str:
    """Key for a movement-analysis result."""
    v = versions()
    tag = json.dumps({"v": v, "cfg": config_hash(cfg), "x": extra or {}}, sort_keys=True)
    return f"{pose_hash[:32]}-{hashlib.sha256(tag.encode()).hexdigest()[:16]}"


def pose_key(video_sha256: str, model_id: str, pose_cfg: dict) -> str:
    """Key for pose inference output: same video bytes + same model + same inference config
    → the GPU result can be reused instead of re-running inference."""
    tag = json.dumps({"m": model_id, "c": pose_cfg}, sort_keys=True)
    return f"{video_sha256[:32]}-{hashlib.sha256(tag.encode()).hexdigest()[:12]}"


# ── cache backends ───────────────────────────────────────────────────────────

class MemoryCache:
    def __init__(self):
        self._d: dict[str, bytes] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        with self._lock:
            return self._d.get(key)

    def put(self, key: str, data: bytes) -> None:
        with self._lock:
            self._d[key] = data


class LocalCache:
    def __init__(self, root: str):
        self.root = root
        os.makedirs(root, exist_ok=True)

    def _path(self, key: str) -> str:
        safe = "".join(ch for ch in key if ch.isalnum() or ch in "-_.")
        return os.path.join(self.root, safe + ".json.gz")

    def get(self, key: str) -> bytes | None:
        p = self._path(key)
        if not os.path.exists(p):
            return None
        with open(p, "rb") as f:
            return f.read()

    def put(self, key: str, data: bytes) -> None:
        tmp = self._path(key) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, self._path(key))


class GCSCache:
    """Stores artefacts in the existing bucket under a prefix. Objects are private;
    only the server reads them. Never deletes anything."""

    def __init__(self, bucket, prefix: str = "movement/v1/"):
        self.bucket = bucket
        self.prefix = prefix

    def get(self, key: str) -> bytes | None:
        blob = self.bucket.blob(self.prefix + key + ".json.gz")
        try:
            return blob.download_as_bytes()
        except Exception:
            return None

    def put(self, key: str, data: bytes) -> None:
        blob = self.bucket.blob(self.prefix + key + ".json.gz")
        blob.upload_from_string(data, content_type="application/gzip")


def dumps_result(result: dict) -> bytes:
    return gzip.compress(json.dumps(result, separators=(",", ":"), allow_nan=False).encode(), compresslevel=6)


def loads_result(data: bytes) -> dict:
    return json.loads(gzip.decompress(data))


def cached_analysis(cache, pose_bytes: bytes, compute, cfg: dict, extra: dict | None = None) -> tuple[dict, bool]:
    """Return (result, cache_hit). `compute()` runs only on a miss."""
    key = analysis_key(sha256_bytes(pose_bytes), cfg, extra)
    data = cache.get(key) if cache is not None else None
    if data is not None:
        try:
            return loads_result(data), True
        except Exception:
            pass  # corrupt entry → recompute and overwrite
    result = compute()
    if cache is not None:
        try:
            cache.put(key, dumps_result(result))
        except Exception:
            pass  # caching is best-effort
    return result, False
