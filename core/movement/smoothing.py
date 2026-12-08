"""Temporal processing of landmarks: confidence gating, gap filling, smoothing.

Two smoothing modes:
- Offline (recorded video): confidence-weighted, zero-phase Gaussian. Symmetric
  kernel → no timing delay, which matters for beat alignment later.
- Causal (future real-time): One-Euro filter (Casiez et al. 2012). Uses only past
  samples; adapts its cutoff to speed, so it lags less than a fixed EMA.

Raw landmarks are never overwritten: every function returns new arrays.
"""

from __future__ import annotations

import numpy as np

from core.movement.schema import PoseSequence


def gate_confidence(seq: PoseSequence, min_conf: float) -> PoseSequence:
    """Treat landmarks below min_conf as missing (NaN, conf 0)."""
    out = seq.copy()
    low = out.conf < min_conf
    out.xy[low] = np.nan
    out.conf[low] = 0.0
    return out


def _runs(mask: np.ndarray):
    """Yield (start, end_exclusive) runs of True in a 1-D bool array."""
    if not mask.any():
        return
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    for s, e in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
        yield int(s), int(e)


def fill_gaps(seq: PoseSequence, max_gap_sec: float) -> tuple[PoseSequence, np.ndarray]:
    """Linearly interpolate interior gaps no longer than max_gap_sec.

    Returns (filled sequence, interpolated mask [T,P,K]). Interpolated points get
    confidence = 0.5 × min(confidence at both ends) so they are visibly weaker.
    Leading/trailing gaps and long occlusions stay missing.
    """
    out = seq.copy()
    T, P, K = out.conf.shape
    interp = np.zeros((T, P, K), dtype=bool)
    ts = out.timestamps
    for j in range(P):
        for k in range(K):
            missing = ~np.isfinite(out.xy[:, j, k, 0])
            for s, e in _runs(missing):
                if s == 0 or e >= T:
                    continue
                if ts[e] - ts[s - 1] > max_gap_sec + 1e-9:
                    continue
                w = (ts[s:e] - ts[s - 1]) / max(ts[e] - ts[s - 1], 1e-9)
                out.xy[s:e, j, k] = out.xy[s - 1, j, k] + w[:, None] * (out.xy[e, j, k] - out.xy[s - 1, j, k])
                out.conf[s:e, j, k] = 0.5 * min(out.conf[s - 1, j, k], out.conf[e, j, k])
                interp[s:e, j, k] = True
    return out, interp


def zero_phase_smooth(values: np.ndarray, weights: np.ndarray, timestamps: np.ndarray,
                      sigma_sec: float) -> np.ndarray:
    """Confidence-weighted Gaussian smoothing along axis 0 (time). Zero phase lag.

    values: [T, ...], weights: broadcastable to values' leading dims [T, ...].
    Missing samples (NaN) get zero weight. Output is NaN where no support exists.
    """
    T = values.shape[0]
    if T == 0 or sigma_sec <= 0:
        return values.copy()
    dt = np.median(np.diff(timestamps)) if T > 1 else 1.0
    dt = dt if dt > 0 else 1.0
    sigma = max(sigma_sec / dt, 1e-6)
    radius = int(np.ceil(3 * sigma))
    offs = np.arange(-radius, radius + 1)
    kern = np.exp(-0.5 * (offs / sigma) ** 2)

    v = np.nan_to_num(values, nan=0.0)
    w = np.where(np.isfinite(values), weights, 0.0) if values.ndim == weights.ndim else \
        np.where(np.isfinite(values), weights[..., None], 0.0)
    num = np.zeros_like(v, dtype=float)
    den = np.zeros_like(v, dtype=float)
    for o, kv in zip(offs, kern):
        lo, hi = max(0, -o), min(T, T - o)
        if lo >= hi:
            continue
        num[lo:hi] += kv * w[lo + o:hi + o] * v[lo + o:hi + o]
        den[lo:hi] += kv * w[lo + o:hi + o]
    out = np.where(den > 1e-9, num / np.maximum(den, 1e-12), np.nan)
    out[~np.isfinite(values)] = np.nan  # don't invent values where the landmark is missing
    return out


def smooth_sequence(seq: PoseSequence, sigma_sec: float) -> PoseSequence:
    out = seq.copy()
    out.xy = zero_phase_smooth(seq.xy, seq.conf, seq.timestamps, sigma_sec)
    return out


class OneEuroFilter:
    """Causal One-Euro filter for streaming landmarks (vectorised over a sample shape)."""

    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.5, d_cutoff: float = 1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self._x = None
        self._dx = None
        self._t = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * np.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, t: float, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        if self._x is None:
            self._x, self._dx, self._t = x.copy(), np.zeros_like(x), t
            return x.copy()
        dt = max(t - self._t, 1e-6)
        valid = np.isfinite(x)
        prev = np.where(np.isfinite(self._x), self._x, x)
        dx = np.where(valid, (x - prev) / dt, 0.0)
        a_d = self._alpha(self.d_cutoff, dt)
        self._dx = a_d * dx + (1 - a_d) * self._dx
        cutoff = self.min_cutoff + self.beta * np.abs(self._dx)
        a = self._alpha(cutoff, dt)
        filt = a * x + (1 - a) * prev
        self._x = np.where(valid, filt, self._x)
        self._t = t
        return np.where(valid, filt, np.nan)


def causal_smooth(values: np.ndarray, timestamps: np.ndarray, **kw) -> np.ndarray:
    f = OneEuroFilter(**kw)
    return np.stack([f(float(t), values[i]) for i, t in enumerate(timestamps)])


def ema(values: np.ndarray, alpha: float) -> np.ndarray:
    """The legacy pose-service smoothing (for comparison in tests/benchmarks)."""
    out = values.astype(float).copy()
    for i in range(1, len(out)):
        out[i] = alpha * values[i] + (1 - alpha) * out[i - 1]
    return out
