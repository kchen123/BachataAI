// Studio Pro player components: the count / help / status overlays on the video and the Pro bar,
// timeline and notes list under it. State and behaviour live in useStudioPro.ts (port of
// core/static/js/studio_player.js).
import {
  Columns2, Keyboard, MessageSquare, Pause, Play, Repeat, StepBack, StepForward, StickyNote, Tag, X,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Button, Modal } from '../../ui'
import type { Marker } from './api'
import { fmt, HELP, SPEEDS } from './pro'
import type { ProAction, StudioPro } from './useStudioPro'

/** Count overlay, keyboard help and short status messages, drawn over the video. */
export function ProStageOverlays({ pro }: { pro: StudioPro }) {
  return (
    <>
      {pro.beat && (
        <div className={`studio-pro__count${pro.beat.count === 4 || pro.beat.count === 8 ? ' is-accent' : ''}`} aria-hidden>
          {pro.beat.count}
          {pro.beat.section && <small>{pro.beat.section}</small>}
        </div>
      )}
      {pro.help && (
        <div className="studio-pro__help" role="note" aria-label="Keyboard shortcuts">
          {HELP.map(([k, v]) => (
            <div key={k}>
              <kbd>{k}</kbd>
              {v}
            </div>
          ))}
        </div>
      )}
      {pro.toastMsg && (
        <div className="studio-pro__toast" role="status">
          {pro.toastMsg}
        </div>
      )}
    </>
  )
}

function Toggle({ on, title, onClick, icon, children }: { on: boolean; title: string; onClick: () => void; icon?: ReactNode; children?: ReactNode }) {
  return (
    <Button size="sm" variant={on ? 'primary' : 'ghost'} aria-pressed={on} title={title} icon={icon} onClick={onClick}>
      {children}
    </Button>
  )
}

/** The Pro bar, the timeline (beats, sections, A–B, markers) and the notes list, under the video. */
export function ProControls({ pro, actions = [] }: { pro: StudioPro; actions?: ProAction[] }) {
  const ms = pro.musicStatus
  return (
    <div className="studio-pro">
      <div className="studio-pro__bar">
        <Button size="sm" variant="ghost" icon={<StepBack />} label="Previous frame (← or ,)" onClick={() => pro.step(-1)} />
        <Button
          size="sm"
          variant="ghost"
          icon={pro.paused ? <Play /> : <Pause />}
          label={pro.paused ? 'Play (Space)' : 'Pause (Space)'}
          onClick={pro.togglePlay}
        />
        <Button size="sm" variant="ghost" icon={<StepForward />} label="Next frame (→ or .)" onClick={() => pro.step(1)} />
        <span className="studio-pro__time" ref={pro.timeRef}>
          0:00.00
        </span>
        <select
          className="input studio-player__select"
          value={String(pro.speed)}
          onChange={(e) => pro.setSpeed(parseFloat(e.target.value))}
          title="Playback speed (- / =)"
          aria-label="Playback speed"
        >
          {SPEEDS.map((s) => (
            <option key={s} value={String(s)}>
              {s}×
            </option>
          ))}
        </select>
        <span className="studio-pro__sep" />
        <Toggle on={pro.a !== null} title="Set loop start A ([)" onClick={pro.setA}>
          A
        </Toggle>
        <Toggle on={pro.b !== null} title="Set loop end B (])" onClick={pro.setB}>
          B
        </Toggle>
        <Toggle on={pro.loop} title="Loop A–B (L)" icon={<Repeat />} onClick={pro.toggleLoop}>
          Loop
        </Toggle>
        <Button size="sm" variant="ghost" icon={<X />} label="Clear A–B" onClick={pro.clearRange} />
        <span className="studio-pro__sep" />
        <Toggle on={pro.mirror} title="Mirror video (M)" onClick={pro.toggleMirror}>
          Mirror
        </Toggle>
        <Toggle on={pro.counts} title="1–8 count overlay from Musicality (C)" onClick={pro.toggleCounts}>
          Counts
        </Toggle>
        <Toggle on={pro.click} title="Metronome click on the beat (K)" onClick={pro.toggleClick}>
          Click
        </Toggle>
        <span className="studio-pro__sep" />
        <Button size="sm" variant="ghost" icon={<StickyNote />} title="Add a note at this moment (N)" onClick={pro.startNote}>
          Note
        </Button>
        {pro.note && (
          <input
            ref={pro.noteRef}
            className="input studio-player__select studio-pro__note"
            placeholder="Note… (Enter to save, Esc to cancel)"
            aria-label="Note"
            value={pro.note.text}
            onChange={(e) => pro.setNote((n) => (n ? { ...n, text: e.target.value } : n))}
            onKeyDown={pro.onNoteKey}
          />
        )}
        <Button
          size="sm"
          variant="ghost"
          icon={<Tag />}
          title="Tag the A–B range (or this moment) as a move in My Repertoire (T)"
          onClick={() => void pro.startTag()}
        >
          Tag move
        </Button>
        {pro.tagging && (
          <>
            <select
              className="input studio-player__select"
              value={pro.tagging.key}
              onChange={(e) => pro.setTagging((t) => (t ? { ...t, key: e.target.value } : t))}
              title="Move"
              aria-label="Move"
            >
              {pro.tagging.moves.map((m) => (
                <option key={m.key} value={m.key}>
                  {m.title}
                </option>
              ))}
            </select>
            <Button size="sm" variant="primary" onClick={() => void pro.saveTag()}>
              Save tag
            </Button>
          </>
        )}
        <Button size="sm" variant="ghost" icon={<MessageSquare />} title="Ask the PASO Coach about this moment" onClick={pro.askCoach}>
          Ask Coach
        </Button>
        {actions.map((x) => (
          <Button key={x.id} size="sm" variant="ghost" title={x.title} onClick={() => x.run(pro.context())}>
            {x.label}
          </Button>
        ))}
        <Button size="sm" variant="ghost" icon={<Columns2 />} title="Compare with another video side by side" onClick={pro.openCompare}>
          Compare
        </Button>
        <span className="studio-pro__spacer" />
        <span className="studio-pro__music">
          {ms.kind === 'bpm' && (
            <>
              {Math.round(ms.bpm)} BPM <span className="studio-pro__estimate">estimate</span>
            </>
          )}
          {ms.kind === 'analyse' && (
            <Button size="sm" variant="ghost" title="Find the beat and 1–8 count of this video’s music" onClick={() => void pro.analyseSong()}>
              Analyse song
            </Button>
          )}
          {ms.kind === 'msg' && ms.text}
        </span>
        <Toggle on={pro.help} title="Keyboard shortcuts (?)" icon={<Keyboard />} onClick={pro.toggleHelp} />
      </div>
      <canvas
        ref={pro.timelineRef}
        className="studio-pro__timeline"
        title="Click to seek. Beats, sections, A–B loop and your markers."
        aria-label="Timeline"
        onClick={(e) => pro.seekTimeline(e.clientX)}
      />
      <div className="studio-pro__markers">
        {pro.markers.length === 0 ? (
          <span className="studio-pro__empty">No notes yet. Press N to note a moment, or set A–B then N to save a loop.</span>
        ) : (
          pro.markers.map((m) => {
            const isLoop = m.t_end_sec !== null && m.t_end_sec !== undefined
            return (
              <span
                key={m.id}
                className="studio-pro__marker"
                role="button"
                tabIndex={0}
                title={`${m.note || m.label || ''}${isLoop ? ' (loop, click to play)' : ''} · double-click to edit`}
                onClick={() => pro.openMarker(m)}
                onDoubleClick={() => pro.setEditing(m)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') pro.openMarker(m)
                }}
              >
                <b>
                  {fmt(m.t_sec)}
                  {isLoop ? '–' + fmt(m.t_end_sec!) : ''}
                </b>
                {m.label || m.kind}
                <button
                  type="button"
                  className="studio-pro__marker-x"
                  title="Delete"
                  aria-label="Delete note"
                  onClick={(e) => {
                    e.stopPropagation()
                    void pro.removeMarker(m.id)
                  }}
                >
                  <X />
                </button>
              </span>
            )
          })
        )}
      </div>
      {pro.editing && <EditNoteDialog marker={pro.editing} onSave={(text) => pro.saveEdit(pro.editing!, text)} onClose={() => pro.setEditing(null)} />}
    </div>
  )
}

/** Edit a marker's note (the Flask player used window.prompt; long notes keep their full text). */
function EditNoteDialog({ marker, onSave, onClose }: { marker: Marker; onSave: (text: string) => Promise<void>; onClose: () => void }) {
  const [text, setText] = useState(marker.note || marker.label || '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const submit = async () => {
    setBusy(true)
    setError(null)
    try {
      await onSave(text)
      onClose()
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }
  return (
    <Modal
      size="sm"
      closeOnBackdrop
      title="Edit note"
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={busy} onClick={() => void submit()}>
            {busy ? 'Saving…' : 'Save'}
          </Button>
        </>
      }
    >
      <label className="field">
        Note at {fmt(marker.t_sec)}
        <textarea className="input studio-pro__textarea" value={text} autoFocus maxLength={4000} onChange={(e) => setText(e.target.value)} />
      </label>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </Modal>
  )
}
