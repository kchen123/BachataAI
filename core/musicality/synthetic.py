"""Synthetic bachata-like audio with known beats, counts and breaks (tests and demos only).

Original procedural sound (sine/noise drums), not a recording: no licensing questions.
Pattern per 8-count: strong bass + kick on 1 and 5, softer bass on 3 and 7, bongo on every beat,
güira on every eighth note, a high "tap" accent on 4 and 8. Optional breaks silence everything.
"""

from __future__ import annotations

import numpy as np

SR = 11025


def _hit(buf, t, sr, wave):
    i = int(round(t * sr))
    if i >= len(buf):
        return
    n = min(len(wave), len(buf) - i)
    buf[i:i + n] += wave[:n]


def _tone(freq, dur, sr, decay, amp):
    t = np.arange(int(dur * sr)) / sr
    return (amp * np.sin(2 * np.pi * freq * t) * np.exp(-t / decay)).astype(np.float32)


def _noise(dur, sr, decay, amp, seed):
    rng = np.random.default_rng(seed)
    t = np.arange(int(dur * sr)) / sr
    n = rng.standard_normal(len(t)).astype(np.float32)
    n = np.diff(n, prepend=0)  # crude high-pass
    return (amp * n * np.exp(-t / decay)).astype(np.float32)


def bachata_track(bpm: float = 128.0, duration: float = 40.0, sr: int = SR, start: float = 0.5,
                  breaks: list[tuple[int, int]] | None = None, loud_phrases: list[int] | None = None,
                  seed: int = 3) -> tuple[np.ndarray, dict]:
    """Returns (pcm float32, truth{beats, counts, breaks}). breaks: (first_beat, n_beats) silenced.
    loud_phrases: 8-count phrase indices played with denser, louder percussion (a 'mambo')."""
    period = 60.0 / bpm
    n_beats = int((duration - start) / period)
    buf = np.zeros(int(duration * sr) + sr, dtype=np.float32)
    kick = _tone(55, 0.25, sr, 0.08, 0.9)
    bass1 = _tone(98, 0.35, sr, 0.15, 0.6)
    bass3 = _tone(82, 0.3, sr, 0.12, 0.3)
    bongo = _tone(420, 0.08, sr, 0.03, 0.25)
    tap = _tone(880, 0.06, sr, 0.02, 0.2)
    silenced = set()
    for b0, n in (breaks or []):
        silenced.update(range(b0, b0 + n))
    loud = set(loud_phrases or [])
    beats, counts = [], []
    for i in range(n_beats):
        t = start + i * period
        c = i % 8 + 1
        beats.append(round(t, 4))
        counts.append(c)
        if i in silenced:
            continue
        gain = 1.6 if (i // 8) in loud else 1.0
        if c in (1, 5):
            _hit(buf, t, sr, kick * gain)
            _hit(buf, t, sr, bass1 * (1.0 if c == 1 else 0.7))
        if c in (3, 7):
            _hit(buf, t, sr, bass3)
        _hit(buf, t, sr, bongo * gain)
        if c in (4, 8):
            _hit(buf, t, sr, tap)
        for k in range(2):
            g = _noise(0.05, sr, 0.012, 0.08 * gain * (1.8 if (i // 8) in loud else 1.0), seed + i * 2 + k)
            _hit(buf, t + k * period / 2, sr, g)
    buf = buf[:int(duration * sr)]
    buf /= max(1e-6, float(np.abs(buf).max())) / 0.8
    truth_breaks = [{"start": start + b0 * period, "end": start + (b0 + n) * period} for b0, n in (breaks or [])]
    return buf, {"beats": beats, "counts": counts, "breaks": truth_breaks, "bpm": bpm}


def to_int16_bytes(x: np.ndarray) -> bytes:
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
