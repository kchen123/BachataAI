/* PASO audio helpers (browser). Port of core/static/js/paso_audio.js.
   Decodes the soundtrack of a video or audio file with Web Audio, downmixes to mono,
   resamples to 11 025 Hz and sends 16-bit PCM for beat analysis. The server keeps only
   the analysis result (beats, counts, sections), never the audio.

   analyseVideo(videoId, title, onStatus)  -> analysis JSON (uses /media/video/<id>)
   analyseFile(file, title, onStatus)      -> analysis JSON (local file, any audio/video type)
   Metronome                               -> simple scheduled click / rhythm player
*/

export const TARGET_SR = 11025

export type StatusFn = ((message: string) => void) | undefined | null

// The analysis JSON shape belongs to /api/musicality/analyse; callers narrow it.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type MusicAnalysis = Record<string, any>

type AudioContextCtor = typeof AudioContext
function audioContextCtor(): AudioContextCtor | undefined {
  const w = window as unknown as { AudioContext?: AudioContextCtor; webkitAudioContext?: AudioContextCtor }
  return w.AudioContext || w.webkitAudioContext
}

export interface DecodedPcm {
  pcm: Int16Array
  sr: number
  duration: number
}

export async function decodeToPcm(arrayBuffer: ArrayBuffer, onStatus?: StatusFn): Promise<DecodedPcm> {
  const AC = audioContextCtor()
  if (!AC || !window.OfflineAudioContext) throw new Error('This browser cannot decode audio (Web Audio missing).')
  const ctx = new AC()
  let buf: AudioBuffer
  try {
    onStatus?.('Decoding audio…')
    buf = await ctx.decodeAudioData(arrayBuffer.slice(0))
  } catch {
    throw new Error(
      'Could not decode the audio track (unsupported format or no sound). Tip: analyse the song as a music file (MP3, M4A or WAV) instead.',
    )
  } finally {
    if (ctx.close) void ctx.close()
  }
  if (buf.duration > 15 * 60) throw new Error('Audio longer than 15 minutes.')
  onStatus?.('Resampling…')
  const len = Math.ceil(buf.duration * TARGET_SR)
  const off = new OfflineAudioContext(1, len, TARGET_SR)
  const src = off.createBufferSource()
  src.buffer = buf
  src.connect(off.destination) // the offline context downmixes to mono
  src.start()
  const out = await off.startRendering()
  const f = out.getChannelData(0)
  const pcm = new Int16Array(f.length)
  for (let i = 0; i < f.length; i++) {
    const v = Math.max(-1, Math.min(1, f[i]))
    pcm[i] = v < 0 ? v * 32768 : v * 32767
  }
  return { pcm, sr: TARGET_SR, duration: buf.duration }
}

export async function send(
  pcm: Int16Array,
  sr: number,
  params?: Record<string, string | number | null | undefined>,
  onStatus?: StatusFn,
): Promise<MusicAnalysis> {
  onStatus?.('Analysing rhythm…')
  const q = new URLSearchParams({ sr: String(sr) })
  Object.entries(params || {}).forEach(([k, v]) => {
    if (v != null && v !== '') q.set(k, String(v))
  })
  const r = await fetch('/api/musicality/analyse?' + q.toString(), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/octet-stream' },
    body: pcm.buffer as ArrayBuffer,
  })
  const data = (await r.json().catch(() => ({}))) as MusicAnalysis
  if (!r.ok) throw new Error(data.error || data.detail || 'Analysis failed (' + r.status + ')')
  return data
}

export async function analyseVideo(
  videoId: string | number,
  title?: string,
  onStatus?: StatusFn,
): Promise<MusicAnalysis> {
  onStatus?.('Downloading the soundtrack…')
  const r = await fetch('/media/video/' + videoId, { credentials: 'same-origin' })
  if (!r.ok) throw new Error('Could not load the video (' + r.status + ')')
  const { pcm, sr } = await decodeToPcm(await r.arrayBuffer(), onStatus)
  return send(pcm, sr, { video_id: String(videoId), title }, onStatus)
}

export async function analyseFile(file: File, title?: string, onStatus?: StatusFn): Promise<MusicAnalysis> {
  if (file.size > 600 * 1024 * 1024) throw new Error('File too large (600 MB maximum for in-browser decoding).')
  onStatus?.('Reading the file…')
  const { pcm, sr } = await decodeToPcm(await file.arrayBuffer(), onStatus)
  return send(pcm, sr, { title: title || file.name.replace(/\.[^.]+$/, '') }, onStatus)
}

export interface BeatEvent {
  beat: number
  count: number
  silent: boolean
}

export interface MetronomeOptions {
  bpm?: number
  mode?: 'click' | 'rhythm'
  breaks?: number[]
  /** Total beats to play; 0 or omitted = endless. */
  beats?: number
}

/* Rhythm player: schedules clicks (or a simple procedural bachata pattern) ahead of time
   with the Web Audio clock. Original synthesised sounds only. */
export class Metronome {
  ctx: AudioContext | null = null
  timer: ReturnType<typeof setInterval> | null = null
  beat = 0
  next = 0
  onBeat: ((e: BeatEvent) => void) | null = null
  breaks = new Set<number>()
  bpm = 125
  mode: 'click' | 'rhythm' = 'click'
  total = 0

  _ensure(): AudioContext {
    if (!this.ctx) {
      const AC = audioContextCtor()
      if (!AC) throw new Error('This browser cannot play audio (Web Audio missing).')
      this.ctx = new AC()
    }
    return this.ctx
  }

  _tone(t: number, freq: number, dur: number, gain: number, type?: OscillatorType) {
    const ctx = this.ctx!
    const o = ctx.createOscillator()
    const g = ctx.createGain()
    o.type = type || 'sine'
    o.frequency.setValueAtTime(freq, t)
    g.gain.setValueAtTime(gain, t)
    g.gain.exponentialRampToValueAtTime(0.0008, t + dur)
    o.connect(g)
    g.connect(ctx.destination)
    o.start(t)
    o.stop(t + dur + 0.02)
  }

  _noise(t: number, dur: number, gain: number) {
    const ctx = this.ctx!
    const n = Math.floor(ctx.sampleRate * dur)
    const b = ctx.createBuffer(1, n, ctx.sampleRate)
    const d = b.getChannelData(0)
    for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / n)
    const s = ctx.createBufferSource()
    const f = ctx.createBiquadFilter()
    const g = ctx.createGain()
    f.type = 'highpass'
    f.frequency.value = 5000
    g.gain.value = gain
    s.buffer = b
    s.connect(f)
    f.connect(g)
    g.connect(ctx.destination)
    s.start(t)
  }

  start(opts: MetronomeOptions) {
    this.stop()
    const ctx = this._ensure()
    if (ctx.state === 'suspended') void ctx.resume()
    this.bpm = opts.bpm || 125
    this.mode = opts.mode || 'click'
    this.breaks = new Set(opts.breaks || [])
    this.total = opts.beats || 0
    this.beat = 0
    this.next = ctx.currentTime + 0.12
    const look = () => {
      const period = 60 / this.bpm
      while (this.next < ctx.currentTime + 0.25) {
        const count = (this.beat % 8) + 1
        const silent = this.breaks.has(this.beat)
        if (!silent) this._play(this.next, count, period)
        const at = this.next
        const b = this.beat
        if (this.onBeat) {
          const cb = this.onBeat
          setTimeout(() => cb({ beat: b, count, silent }), Math.max(0, (at - ctx.currentTime) * 1000))
        }
        this.beat++
        this.next += period
        if (this.total && this.beat >= this.total) {
          this.stop()
          return
        }
      }
    }
    look()
    this.timer = setInterval(look, 50)
  }

  _play(t: number, count: number, period: number) {
    if (this.mode === 'click') {
      this._tone(t, count === 1 ? 1500 : count === 4 || count === 8 ? 1100 : 800, 0.05, 0.3)
      return
    }
    // procedural bachata-style pattern: bass on 1/5 (3/7 softer), bongo every beat, güira eighths, tap accent on 4/8
    if (count === 1 || count === 5) {
      this._tone(t, 55, 0.25, 0.8)
      this._tone(t, count === 1 ? 98 : 87, 0.35, 0.35, 'triangle')
    }
    if (count === 3 || count === 7) this._tone(t, 82, 0.3, 0.25, 'triangle')
    this._tone(t, 420, 0.08, 0.18)
    if (count === 4 || count === 8) this._tone(t, 880, 0.06, 0.14)
    this._noise(t, 0.05, 0.12)
    this._noise(t + period / 2, 0.04, 0.08)
  }

  stop() {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  get running(): boolean {
    return !!this.timer
  }
}

const PasoAudio = { TARGET_SR, decodeToPcm, analyseVideo, analyseFile, Metronome }
export default PasoAudio
