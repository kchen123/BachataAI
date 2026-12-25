"""Audio analysis for bachata: onset envelope, tempo, beat grid, 8-count, breaks and sections.

Pure numpy, no new dependencies. Input is mono PCM decoded by the browser (Web Audio),
downsampled to ~11 kHz, so the server never needs ffmpeg and the original audio is never stored.

Method (documented so results can be judged):
1. Log-compressed band energies (24 log-spaced bands, 40 Hz–5 kHz) from a short-time FFT;
   half-wave-rectified spectral flux → onset envelope (also a bass-band and a high-band envelope).
2. Tempo: autocorrelation of the onset envelope with a log-Gaussian prior centred on 125 BPM
   (bachata usually sits around 110–160 BPM), parabolic refinement.
3. Beats: dynamic-programming beat tracker (Ellis 2007) with the estimated period.
4. Counts: bachata is danced in 8 counts (two 4/4 bars; the tap falls on 4 and 8). The bar
   phase is the one whose beats carry the most bass onset + spectral change; the 8-count phase is
   chosen from phrase-level change. This is a heuristic: the UI shows it as an estimate and lets the
   dancer correct "which beat is 1".
5. Breaks: beats where broadband energy collapses (instrumental stops). Sections: per 8-count phrase,
   energy and percussion (high-band) intensity relative to the song → intro / derecho / majao /
   mambo / break / outro. Traditional names; detection by energy is an approximation.
"""

from __future__ import annotations

import hashlib

import numpy as np

ALGO_VERSION = "paso.audio.v1"
TARGET_SR = 11025
N_FFT = 1024
HOP = 128
MIN_BPM, MAX_BPM, PRIOR_BPM = 70.0, 200.0, 125.0
OCTAVE_CHECK_BELOW_BPM = 100.0  # bachata is rarely slower; prefer the double tempo if it is also strong
MAX_SECONDS = 15 * 60
MIN_SECONDS = 6
# Flux peaks slightly before the window centre reaches the onset; calibrated on synthetic
# percussive onsets at 100–160 BPM (median error −29 ms, sd ≈ 4 ms before correction).
ONSET_LATENCY_SEC = 0.029


def audio_hash(pcm: np.ndarray, sr: int) -> str:
    h = hashlib.sha256()
    h.update(str(int(sr)).encode())
    h.update(np.ascontiguousarray(pcm, dtype=np.int16).tobytes())
    return h.hexdigest()


def audio_hash_bytes(raw: bytes, sr: int) -> str:
    h = hashlib.sha256()
    h.update(str(int(sr)).encode())
    h.update(raw[: len(raw) - (len(raw) % 2)])
    return h.hexdigest()


def pcm_from_bytes(raw: bytes) -> np.ndarray:
    """Little-endian int16 mono → float32 in [-1, 1]."""
    if len(raw) % 2:
        raw = raw[:-1]
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def resample_linear(x: np.ndarray, sr: int, target: int = TARGET_SR) -> np.ndarray:
    if sr == target:
        return x
    n = int(round(len(x) * target / sr))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


# ── 1. Onset envelopes ───────────────────────────────────────────────────────

def _band_matrix(sr: int, n_fft: int, n_bands: int = 24, fmin: float = 40.0, fmax: float = 5000.0) -> tuple[np.ndarray, np.ndarray]:
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    edges = np.geomspace(fmin, min(fmax, sr / 2 - 1), n_bands + 1)
    M = np.zeros((n_bands, len(freqs)), dtype=np.float32)
    for b in range(n_bands):
        idx = (freqs >= edges[b]) & (freqs < edges[b + 1])
        if not idx.any():  # very narrow low bands: take the nearest bin
            idx = np.zeros_like(idx)
            idx[int(np.argmin(np.abs(freqs - np.sqrt(edges[b] * edges[b + 1]))))] = True
        M[b, idx] = 1.0 / idx.sum()
    centres = np.sqrt(edges[:-1] * edges[1:])
    return M, centres


def band_energies(x: np.ndarray, sr: int = TARGET_SR, n_fft: int = N_FFT, hop: int = HOP) -> tuple[np.ndarray, np.ndarray, float]:
    """(log band energies [frames, bands], band centre Hz, frames per second). Chunked to bound memory."""
    if len(x) < n_fft:
        x = np.pad(x, (0, n_fft - len(x)))
    n_frames = 1 + (len(x) - n_fft) // hop
    win = np.hanning(n_fft).astype(np.float32)
    M, centres = _band_matrix(sr, n_fft)
    out = np.empty((n_frames, M.shape[0]), dtype=np.float32)
    chunk = 2048
    for s in range(0, n_frames, chunk):
        e = min(n_frames, s + chunk)
        idx = (np.arange(s, e)[:, None] * hop) + np.arange(n_fft)[None, :]
        mag = np.abs(np.fft.rfft(x[idx] * win, axis=1)).astype(np.float32)
        out[s:e] = mag @ M.T
    return np.log1p(100.0 * out), centres, sr / hop


def _flux(E: np.ndarray) -> np.ndarray:
    d = np.diff(E, axis=0, prepend=E[:1])
    return np.maximum(d, 0).sum(axis=1)


def _normalise(env: np.ndarray, fps: float, win_sec: float = 0.5) -> np.ndarray:
    w = max(3, int(win_sec * fps) | 1)
    local = np.convolve(env, np.ones(w) / w, mode="same")
    e = np.maximum(env - local, 0)
    sd = e.std()
    return e / sd if sd > 1e-9 else e


def onset_envelopes(E: np.ndarray, centres: np.ndarray, fps: float) -> dict:
    low = centres < 160
    high = centres > 2500
    return {
        "all": _normalise(_flux(E), fps),
        "low": _normalise(_flux(E[:, low]), fps),
        "high": _normalise(_flux(E[:, high]), fps),
        "energy": E.mean(axis=1),
    }


# ── 2. Tempo ─────────────────────────────────────────────────────────────────

def estimate_tempo(env: np.ndarray, fps: float, prior_bpm: float = PRIOR_BPM) -> tuple[float, float]:
    """(bpm, confidence 0–1)."""
    e = env - env.mean()
    n = len(e)
    if n < 8:
        return prior_bpm, 0.0
    f = np.fft.rfft(e, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n]
    ac = ac / (ac[0] + 1e-9)
    lag_min = int(np.floor(60.0 * fps / MAX_BPM))
    lag_max = min(n - 2, int(np.ceil(60.0 * fps / MIN_BPM)))
    lags = np.arange(max(1, lag_min), lag_max + 1)
    bpms = 60.0 * fps / lags
    prior = np.exp(-0.5 * (np.log2(bpms / prior_bpm) / 0.9) ** 2)
    score = ac[lags] * prior
    k = int(np.argmax(score))
    lag = float(lags[k])
    if 0 < k < len(lags) - 1:  # parabolic refinement
        a, b, c = score[k - 1], score[k], score[k + 1]
        den = a - 2 * b + c
        if abs(den) > 1e-12:
            lag += 0.5 * (a - c) / den
    bpm = 60.0 * fps / lag
    if bpm < OCTAVE_CHECK_BELOW_BPM:
        half = int(round(lag / 2))
        if half >= 1 and 60.0 * fps / half <= MAX_BPM and ac[half] > 0.5 * ac[int(round(lag))]:
            lag = lag / 2
    srt = np.sort(score)[::-1]
    conf = float(np.clip((srt[0] - np.median(score)) / (abs(srt[0]) + 1e-9), 0, 1)) if len(srt) > 2 else 0.0
    return 60.0 * fps / lag, round(conf, 3)


# ── 3. Beat tracking (dynamic programming) ───────────────────────────────────

def track_beats(env: np.ndarray, fps: float, bpm: float, tightness: float = 100.0) -> np.ndarray:
    """Beat frame indices maximising onset strength + tempo consistency."""
    period = 60.0 * fps / bpm
    n = len(env)
    # light smoothing with a Gaussian matched to the period
    g = np.exp(-0.5 * (np.arange(-int(period), int(period) + 1) / (period / 32.0)) ** 2)
    local = np.convolve(env, g, mode="same")
    score = local.copy()
    back = -np.ones(n, dtype=int)
    lo_off, hi_off = int(round(period * 2)), max(1, int(round(period / 2)))
    offsets = np.arange(-lo_off, -hi_off + 1)
    penalty = -tightness * (np.log(-offsets / period)) ** 2
    for t in range(n):
        cand = t + offsets
        ok = cand >= 0
        if not ok.any():
            continue
        c = cand[ok]
        vals = score[c] + penalty[ok]
        k = int(np.argmax(vals))
        if vals[k] > 0:
            score[t] = local[t] + vals[k]
            back[t] = c[k]
    # start from the best-scoring frame in the last period
    tail = max(0, n - int(period) - 1)
    t = tail + int(np.argmax(score[tail:])) if n else 0
    beats = []
    while t >= 0:
        beats.append(t)
        t = back[t]
    beats = np.array(beats[::-1], dtype=int)
    # trim weak beats at the edges (silence before/after the music)
    if len(beats) > 4:
        strength = local[beats]
        thr = 0.15 * np.median(strength[strength > 0]) if (strength > 0).any() else 0
        keep = np.where(strength > thr)[0]
        if len(keep):
            beats = beats[keep[0]:keep[-1] + 1]
    return beats


# ── 4. Counts ────────────────────────────────────────────────────────────────

def _beat_sync(x: np.ndarray, beats: np.ndarray, radius: int) -> np.ndarray:
    return np.array([x[max(0, b - radius):b + radius + 1].max() if len(x) else 0.0 for b in beats])


def assign_counts(beats: np.ndarray, envs: dict, E: np.ndarray, fps: float) -> tuple[int, float]:
    """(index of the first beat that is count 1, confidence 0–1)."""
    nb = len(beats)
    if nb < 8:
        return 0, 0.0
    r = max(1, int(0.05 * fps))
    low = _beat_sync(envs["low"], beats, r)
    allo = _beat_sync(envs["all"], beats, r)
    # spectral change between consecutive inter-beat spans (harmony/bass changes on bar lines)
    seg = [E[beats[i]:beats[i + 1]].mean(axis=0) if beats[i + 1] > beats[i] else E[beats[i]] for i in range(nb - 1)]
    seg.append(seg[-1])
    seg = np.array(seg)
    change = np.r_[0.0, np.linalg.norm(np.diff(seg, axis=0), axis=1)]
    change = change / (change.std() + 1e-9)

    def z(v):
        return (v - v.mean()) / (v.std() + 1e-9)

    bar_strength = z(low) + 0.5 * z(allo) + 0.8 * z(change)
    bar_scores = np.array([bar_strength[p::4].mean() for p in range(4)])
    p4 = int(np.argmax(bar_scores))
    srt = np.sort(bar_scores)
    conf_bar = float(np.clip((srt[-1] - srt[-2]) / (np.abs(srt).max() + 1e-9), 0, 1))
    # 8-count phase: phrase starts (count 1) carry larger change than the bar in between (count 5)
    # 8-count phase (1 vs 5). Sections and phrases start on count 1, so 8-beat blocks aligned with
    # the true 1 change more sharply between neighbours (squared block differences separate the
    # aligned phase from the half-shifted one). Fall back to beat-level strength when undecided.
    def phrase_novelty(q):
        feats = []
        for s0 in range(q, nb - 8 + 1, 8):
            a0, b0 = beats[s0], beats[s0 + 7]
            feats.append([envs["energy"][a0:b0].mean(), envs["high"][a0:b0].mean(), envs["low"][a0:b0].mean()])
        if len(feats) < 3:
            return 0.0
        f = np.array(feats)
        f = (f - f.mean(axis=0)) / (f.std(axis=0) + 1e-9)
        return float((np.diff(f, axis=0) ** 2).sum() / (len(f) - 1))

    na, nb_ = phrase_novelty(p4), phrase_novelty(p4 + 4)
    lz = z(low)
    a = lz[p4::8].mean() if len(lz[p4::8]) else 0
    b = lz[p4 + 4::8].mean() if len(lz[p4 + 4::8]) else 0
    if max(na, nb_) > 0 and max(na, nb_) / (min(na, nb_) + 1e-9) > 1.1:
        p8 = p4 if na > nb_ else p4 + 4
        conf8 = float(np.clip(abs(na - nb_) / (na + nb_ + 1e-9), 0, 1))
    else:
        p8 = p4 if a >= b else p4 + 4
        conf8 = 0.5 * float(np.clip(abs(a - b) / (abs(a) + abs(b) + 1e-9), 0, 1))
    return int(p8 % 8), round(min(conf_bar, 0.5 + conf8 / 2), 3)


def counts_for(n_beats: int, one_index: int, count_offset: int = 0) -> list[int]:
    """Count (1–8) of every beat given the beat index that is count 1 and a user correction."""
    base = one_index + count_offset
    return [int((i - base) % 8) + 1 for i in range(n_beats)]


# ── 5. Breaks and sections ───────────────────────────────────────────────────

def detect_breaks(beat_times: np.ndarray, energy: np.ndarray, fps: float, beats: np.ndarray) -> list[dict]:
    """Instrumental stops: inter-beat spans whose energy collapses relative to spans at the
    same position in the bar (so sparse rhythmic patterns are not mistaken for breaks)."""
    if len(beats) < 9:
        return []
    span = np.array([np.expm1(energy[beats[i]:beats[i + 1]]).mean() if beats[i + 1] > beats[i] else 0.0
                     for i in range(len(beats) - 1)])
    ref = np.array([np.median(span[i % 4::4]) for i in range(len(span))])
    low = span < 0.2 * np.maximum(ref, 1e-9)
    out, i = [], 0
    while i < len(low):
        if low[i]:
            j = i
            while j + 1 < len(low) and low[j + 1]:
                j += 1
            if 0 < i and j < len(low) - 1:  # not the very start/end of the clip
                out.append({"start": round(float(beat_times[i]), 3), "end": round(float(beat_times[j + 1]), 3),
                            "beats": int(j - i + 1)})
            i = j + 1
        else:
            i += 1
    return out


def detect_sections(beat_times: np.ndarray, counts: list[int], envs: dict, beats: np.ndarray,
                    breaks: list[dict], duration: float, fps: float) -> list[dict]:
    """Per 8-count phrase → section label from energy and percussion intensity (estimate)."""
    ones = [i for i, c in enumerate(counts) if c == 1]
    if len(ones) < 2:
        return [{"start": 0.0, "end": round(duration, 3), "kind": "derecho", "label": "Derecho"}]
    phrases = []
    bounds = ones + [len(beats) - 1]
    if ones[0] > 0:
        bounds = [0] + bounds
    playing = np.ones(len(envs["energy"]), dtype=bool)  # exclude break frames from phrase character
    lat = (N_FFT / 2) / TARGET_SR + ONSET_LATENCY_SEC
    for br in breaks:
        playing[max(0, int((br["start"] - lat) * fps)):max(0, int((br["end"] - lat) * fps))] = False
    for a, b in zip(bounds[:-1], bounds[1:]):
        if b <= a:
            continue
        s, e = beats[a], beats[b]
        m = playing[s:e]
        if m.sum() < 4:
            m = np.ones_like(m)
        phrases.append({"a": a, "b": b, "start": float(beat_times[a]), "end": float(beat_times[b]),
                        "energy": float(envs["energy"][s:e][m].mean()), "high": float(envs["high"][s:e][m].mean())})
    en = np.array([p["energy"] for p in phrases])
    hi = np.array([p["high"] for p in phrases])
    # Relative change against the song's typical phrase; small changes stay "derecho" so a
    # uniform song is not split into invented sections.
    rel_e = (en - np.median(en)) / (abs(np.median(en)) + 1e-9)
    rel_h = (hi - np.median(hi)) / (abs(np.median(hi)) + 1e-9)
    for k, p in enumerate(phrases):
        if rel_e[k] > 0.06 and rel_h[k] > 0.08:
            p["kind"] = "mambo"
        elif rel_e[k] < -0.06:
            p["kind"] = "majao"
        else:
            p["kind"] = "derecho"
    if phrases and rel_e[0] < -0.04:
        phrases[0]["kind"] = "intro"
    if len(phrases) > 2 and rel_e[-1] < -0.04:
        phrases[-1]["kind"] = "outro"
    merged = []
    for p in phrases:
        if merged and merged[-1]["kind"] == p["kind"]:
            merged[-1]["end"] = p["end"]
        else:
            merged.append({"start": p["start"], "end": p["end"], "kind": p["kind"]})
    # overlay breaks as their own sections (interval subtraction, robust to boundary rounding)
    out = []
    for sct in merged:
        pieces = [(sct["start"], sct["end"])]
        for br in breaks:
            nxt = []
            for a0, b0 in pieces:
                if br["end"] <= a0 or br["start"] >= b0:
                    nxt.append((a0, b0))
                    continue
                if br["start"] > a0:
                    nxt.append((a0, br["start"]))
                if br["end"] < b0:
                    nxt.append((br["end"], b0))
            pieces = nxt
        out.extend({"start": a0, "end": b0, "kind": sct["kind"]} for a0, b0 in pieces)
    out.extend({"start": br["start"], "end": br["end"], "kind": "break"} for br in breaks)
    out.sort(key=lambda x: x["start"])
    if out:
        out[0]["start"] = 0.0
        out[-1]["end"] = duration
    labels = {"intro": "Intro", "derecho": "Derecho", "majao": "Majao", "mambo": "Mambo", "break": "Break", "outro": "Outro"}
    return [{"start": round(s["start"], 3), "end": round(s["end"], 3), "kind": s["kind"], "label": labels[s["kind"]]}
            for s in out if s["end"] - s["start"] > 0.05]


# ── Pipeline ─────────────────────────────────────────────────────────────────

def _downsample(x: np.ndarray, fps: float, target_hz: float = 10.0) -> list[float]:
    step = max(1, int(round(fps / target_hz)))
    n = len(x) // step
    if n == 0:
        return []
    v = x[:n * step].reshape(n, step).mean(axis=1)
    v = (v - v.min()) / (np.ptp(v) + 1e-9)
    return [round(float(a), 3) for a in v]


def analyse_audio(pcm: np.ndarray, sr: int) -> dict:
    """Full analysis. Raises ValueError for unusable input."""
    x = np.asarray(pcm, dtype=np.float32)
    if sr < 4000 or sr > 96000:
        raise ValueError("unsupported sample rate")
    x = resample_linear(x, sr, TARGET_SR)
    sr = TARGET_SR
    duration = len(x) / sr
    if duration < MIN_SECONDS:
        raise ValueError(f"audio too short (need at least {MIN_SECONDS} s)")
    if duration > MAX_SECONDS:
        raise ValueError("audio too long (15 minutes maximum)")
    if float(np.abs(x).max()) < 1e-3:
        raise ValueError("audio is silent")
    E, centres, fps = band_energies(x, sr)
    envs = onset_envelopes(E, centres, fps)
    bpm, bpm_conf = estimate_tempo(envs["all"], fps)
    beats = track_beats(envs["all"], fps, bpm)
    beat_times = beats / fps + (N_FFT / 2) / sr + ONSET_LATENCY_SEC
    if len(beats) > 3:  # refine the tempo from the tracked grid
        bpm = 60.0 / float(np.median(np.diff(beat_times)))
    one_index, count_conf = assign_counts(beats, envs, E, fps)
    counts = counts_for(len(beats), one_index)
    breaks = detect_breaks(beat_times, envs["energy"], fps, beats)
    sections = detect_sections(beat_times, counts, envs, beats, breaks, duration, fps)
    r = max(1, int(0.05 * fps))
    strength = _beat_sync(envs["all"], beats, r) if len(beats) else np.array([])
    return {
        "algo_version": ALGO_VERSION,
        "duration_sec": round(duration, 3),
        "bpm": round(float(bpm), 2),
        "bpm_confidence": bpm_conf,
        "beats": [round(float(t), 3) for t in beat_times],
        "beat_strength": [round(float(s), 2) for s in strength],
        "one_index": int(one_index),
        "count_confidence": count_conf,
        "counts": counts,
        "breaks": breaks,
        "sections": sections,
        "energy_10hz": _downsample(envs["energy"], fps),
        "onset_10hz": _downsample(envs["all"], fps),
        "caveats": [
            "Beat times are estimated from the audio; on most songs they are within a few hundredths of a second.",
            "Which beat is '1' is estimated and can be wrong by a bar: correct it with 'This beat is 1'.",
            "Section names (derecho, majao, mambo) are inferred from energy and percussion; treat them as a guide.",
        ],
    }


def compact(result: dict, count_offset: int = 0) -> dict:
    """What the player needs: beats, corrected counts, sections, breaks, bpm."""
    beats = result.get("beats") or []
    counts = counts_for(len(beats), int(result.get("one_index", 0)), int(count_offset or 0))
    sections = result.get("sections") or []
    if count_offset:
        sections = [dict(s) for s in sections]  # section starts are phrase-based; keep times, labels unchanged
    return {"bpm": result.get("bpm"), "beats": beats, "counts": counts, "sections": sections,
            "breaks": result.get("breaks") or [], "count_confidence": result.get("count_confidence"),
            "algo_version": result.get("algo_version"), "duration_sec": result.get("duration_sec")}
