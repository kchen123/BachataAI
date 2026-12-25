// Rhythm trainer: a synthesised bachata rhythm (or click) with optional surprise breaks and random tempo.
import { useEffect, useRef, useState } from 'react'
import { Metronome } from '../../lib/pasoAudio'
import { Button, Card } from '../../ui'

type Beat = { count: number; silent: boolean } | null

export function TrainerTab() {
  const met = useRef<Metronome | null>(null)
  const [bpm, setBpm] = useState(125)
  const [mode, setMode] = useState<'rhythm' | 'click'>('rhythm')
  const [breakRate, setBreakRate] = useState('0')
  const [random, setRandom] = useState('0')
  const [running, setRunning] = useState(false)
  const [beat, setBeat] = useState<Beat>(null)
  const [info, setInfo] = useState('Counts 4 and 8 (the tap) show in orange. Breaks show as BREAK.')

  useEffect(
    () => () => {
      met.current?.stop()
      void met.current?.ctx?.close()
    },
    [],
  )

  function toggle() {
    if (!met.current) met.current = new Metronome()
    const m = met.current
    if (m.running) {
      m.stop()
      setRunning(false)
      setBeat(null)
      return
    }
    let tempo = bpm
    if (random === '1') {
      tempo = 100 + Math.round(Math.random() * 55)
      setBpm(tempo)
    }
    const p = parseFloat(breakRate)
    const breaks: number[] = []
    for (let phrase = 2; phrase < 400; phrase++)
      if (Math.random() < p) {
        const b0 = phrase * 8
        breaks.push(b0, b0 + 1)
        if (Math.random() < 0.4) breaks.push(b0 + 2, b0 + 3)
      }
    m.onBeat = ({ count, silent }) => {
      if (m.running) setBeat({ count, silent })
    }
    m.start({ bpm: tempo, mode, breaks })
    setRunning(true)
    setInfo(`${tempo} BPM${breaks.length ? ' · surprise breaks on' : ''}`)
  }

  const tone = !beat ? '' : beat.silent ? ' mus-big-count--break' : beat.count === 4 || beat.count === 8 ? ' mus-big-count--tap' : ''

  return (
    <div className="mus-stack">
      <p className="mus-intro">
        Practise counting and hitting breaks with a synthesised bachata rhythm (original sounds, no recordings). Surprise breaks drop
        the music for one or two beats at random phrase starts. Freeze or hit them with your partner.
      </p>
      <Card>
        <div className="mus-row mus-row--end">
          <label className="field">
            <span>
              Tempo <b>{bpm}</b> BPM
            </span>
            <input type="range" min={90} max={170} value={bpm} className="mus-range" onChange={(e) => setBpm(Number(e.target.value))} />
          </label>
          <label className="field">
            Sound
            <select className="input" value={mode} onChange={(e) => setMode(e.target.value as 'rhythm' | 'click')}>
              <option value="rhythm">Bachata rhythm</option>
              <option value="click">Click</option>
            </select>
          </label>
          <label className="field">
            Surprise breaks
            <select className="input" value={breakRate} onChange={(e) => setBreakRate(e.target.value)}>
              <option value="0">None</option>
              <option value="0.2">Some</option>
              <option value="0.45">Lots</option>
            </select>
          </label>
          <label className="field">
            Random tempo
            <select className="input" value={random} onChange={(e) => setRandom(e.target.value)}>
              <option value="0">No</option>
              <option value="1">Pick for me (J&amp;J style)</option>
            </select>
          </label>
          <Button variant="primary" size="sm" onClick={toggle}>
            {running ? 'Stop' : 'Start'}
          </Button>
        </div>
        <div className="mus-trainer">
          <div className={`mus-big-count${tone}`}>{!beat ? '–' : beat.silent ? 'BREAK' : beat.count}</div>
          <div className="mus-muted">{info}</div>
        </div>
      </Card>
    </div>
  )
}
