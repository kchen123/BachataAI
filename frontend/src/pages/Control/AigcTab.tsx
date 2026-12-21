// AIGC tab: proof of concept, convert a dance clip to anime style on the GPU service.
// Upload (0-10 %), start the conversion, then poll the GCS progress file until done or error.
import { Download, Sparkles, Upload, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '../../ui'
import { cx } from '../../ui/cx'
import { errorMessage, pocConvert, pocProgress, pocUpload } from './api'
import { Step } from './Step'

const POLL_MS = 2000

export function AigcTab() {
  const fileRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const [sampleEveryN, setSampleEveryN] = useState('2')
  const [strength, setStrength] = useState(75)
  const [running, setRunning] = useState(false)
  const [percent, setPercent] = useState<number | null>(null)
  const [done, setDone] = useState(false)
  const [status, setStatus] = useState<{ text: string; error?: boolean } | null>(null)
  const [resultUrl, setResultUrl] = useState<string | null>(null)
  // Bumped to abandon a running job's polling (Clear, unmount)
  const runId = useRef(0)
  const pollTimer = useRef<number | undefined>(undefined)

  useEffect(
    () => () => {
      runId.current++
      window.clearTimeout(pollTimer.current)
    },
    [],
  )

  useEffect(() => {
    if (!previewUrl) return
    return () => URL.revokeObjectURL(previewUrl)
  }, [previewUrl])

  function pick(f: File | undefined) {
    if (!f || !f.type.startsWith('video/')) return
    setFile(f)
    setPreviewUrl(URL.createObjectURL(f))
  }

  function clear() {
    runId.current++
    window.clearTimeout(pollTimer.current)
    setFile(null)
    setPreviewUrl(null)
    if (fileRef.current) fileRef.current.value = ''
    setRunning(false)
    setPercent(null)
    setDone(false)
    setStatus(null)
    setResultUrl(null)
  }

  async function generate() {
    if (!file) return
    const run = ++runId.current
    const live = () => runId.current === run
    setRunning(true)
    setDone(false)
    setResultUrl(null)
    setPercent(2)
    setStatus({ text: 'Uploading video…' })

    const fail = (msg: string) => {
      if (!live()) return
      runId.current++ // stop polling
      window.clearTimeout(pollTimer.current)
      setStatus({ text: `Error: ${msg}`, error: true })
      setRunning(false)
    }

    let job: { blob_name: string; job_id: string }
    try {
      job = await pocUpload(file, (f) => live() && setPercent(Math.max(2, Math.round(f * 10))))
    } catch (e) {
      return fail(errorMessage(e))
    }
    if (!live()) return
    setPercent(10)
    setStatus({ text: 'Upload complete. Starting conversion…' })

    // /convert blocks until the GPU finishes, so poll progress alongside it.
    pocConvert({ ...job, sample_every_n: parseInt(sampleEveryN) || 2, strength: strength / 100 })
      .then((r) => {
        if (r.status >= 400) fail(`GPU service returned ${r.status}`)
      })
      .catch((e) => fail(errorMessage(e)))

    const poll = async () => {
      if (!live()) return
      try {
        const p = await pocProgress(job.job_id)
        if (!live()) return
        if (p.status === 'done') {
          setPercent(100)
          setDone(true)
          setStatus({ text: 'Conversion complete!' })
          setResultUrl(p.result_url ?? null)
          setRunning(false)
          return
        }
        if (p.status === 'error') return fail(p.step || 'Unknown error')
        setPercent(Math.max(10, p.percent || 0))
        setStatus({ text: p.step || 'Processing…' })
      } catch {
        /* transient: keep polling */
      }
      if (live()) pollTimer.current = window.setTimeout(poll, POLL_MS)
    }
    setStatus({ text: 'Converting…' })
    pollTimer.current = window.setTimeout(poll, POLL_MS)
  }

  return (
    <div className="ctl-steps">
      <div>
        <h2 className="ctl-heading">Video → Anime PoC</h2>
        <p className="ctl-desc">Upload a dance clip and convert it to anime style using GPU-accelerated stylization.</p>
      </div>

      <Step n={1} title="Select video">
        <input ref={fileRef} type="file" accept="video/*" hidden onChange={(e) => pick(e.target.files?.[0])} />
        {previewUrl ? (
          <div className="ctl-preview">
            <video src={previewUrl} controls />
            <Button size="sm" icon={<X />} onClick={clear} disabled={running}>
              Clear
            </Button>
          </div>
        ) : (
          <div
            className={cx('ctl-drop', dragOver && 'is-over')}
            onDragOver={(e) => {
              e.preventDefault()
              setDragOver(true)
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDragOver(false)
              pick(e.dataTransfer.files[0])
            }}
          >
            <Upload />
            <p>
              Drag & drop a video or{' '}
              <button type="button" className="ctl-link" onClick={() => fileRef.current?.click()}>
                browse
              </button>
            </p>
          </div>
        )}
      </Step>

      <Step n={2} title="Style settings">
        <div className="ctl-settings">
          <label className="field">
            Frame sample rate
            <select className="input ctl-select" value={sampleEveryN} onChange={(e) => setSampleEveryN(e.target.value)}>
              <option value="1">Every frame</option>
              <option value="2">Every 2nd frame</option>
              <option value="4">Every 4th frame</option>
            </select>
          </label>
          <label className="field">
            Style strength
            <span className="ctl-range">
              <input type="range" min={0} max={100} value={strength} onChange={(e) => setStrength(Number(e.target.value))} />
              <span className="ctl-mono">{strength}%</span>
            </span>
          </label>
        </div>
      </Step>

      <Step n={3} title="Generate">
        <Button variant="primary" icon={<Sparkles />} onClick={generate} disabled={!file || running}>
          {running ? 'Generating…' : 'Generate anime'}
        </Button>
        {percent !== null && (
          <div className="ctl-progress">
            <div className="ctl-progress__bar">
              <div className="ctl-progress__fill" style={{ width: `${percent}%` }} />
            </div>
            <span className="ctl-mono">{done ? 'Done!' : `${percent}%`}</span>
          </div>
        )}
        {status && <p className={cx('ctl-status', status.error && 'ctl-status--error')}>{status.text}</p>}
      </Step>

      <Step n={4} title="Result">
        {resultUrl ? (
          <div className="ctl-result">
            <video controls src={resultUrl} />
            <a className="btn btn--secondary btn--sm" href={resultUrl} target="_blank" rel="noreferrer">
              <Download />
              Download
            </a>
          </div>
        ) : (
          <p className="ctl-placeholder">{done ? 'Conversion finished but no result URL was returned.' : 'Generated anime video will appear here.'}</p>
        )}
      </Step>
    </div>
  )
}
