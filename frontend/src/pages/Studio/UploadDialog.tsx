// Bulk video upload into the current folder: check each file is really a video, get a resumable
// GCS session (/api/videos/upload-url), PUT the bytes with progress, then make the thumbnail.
import { CheckCircle2, CircleAlert, TriangleAlert, UploadCloud } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button, Modal } from '../../ui'
import { makeThumbnail, putFile, uploadUrl } from './api'

type Status = 'checking' | 'uploading' | 'done' | 'error'
type Row = { key: number; name: string; size: number; pct: number; status: Status; error?: string; warning?: string }

let nextKey = 1

/** Extensions the backend accepts (videos.py ALLOWED_EXTS). */
const EXTS = ['.mp4', '.mov', '.avi', '.webm', '.mkv']

/**
 * Look at the first bytes: MP4 / MOV boxes (ftyp, moov, mdat, free), WebM / MKV (EBML) or AVI
 * (RIFF…AVI). Catches files that were renamed to .mp4 but aren't videos.
 */
async function looksLikeVideo(file: File) {
  const bytes = new Uint8Array(await file.slice(0, 12).arrayBuffer())
  const str = (from: number, to: number) => String.fromCharCode(...bytes.slice(from, to))
  if (['ftyp', 'moov', 'mdat', 'free', 'wide', 'skip'].some((sig) => str(4, 12).startsWith(sig))) return true
  if (bytes[0] === 0x1a && bytes[1] === 0x45 && bytes[2] === 0xdf && bytes[3] === 0xa3) return true
  return str(0, 4) === 'RIFF' && str(8, 11) === 'AVI'
}

function formatSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  if (bytes < 1024 ** 3) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`
}

export function UploadDialog({
  folderId,
  folderName,
  onChanged,
  onClose,
}: {
  folderId: number | null
  folderName: string
  /** A video row was created or got its thumbnail: refresh the listing. */
  onChanged: () => void
  onClose: () => void
}) {
  const [rows, setRows] = useState<Row[]>([])
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  // Hiding the dialog doesn't stop the uploads; they finish in the background and refresh the list
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const update = (key: number, patch: Partial<Row>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)))

  async function uploadOne(file: File, key: number) {
    const ext = file.name.includes('.') ? `.${file.name.split('.').pop()!.toLowerCase()}` : ''
    if (!EXTS.includes(ext) || !(await looksLikeVideo(file))) {
      update(key, { status: 'error', error: 'Invalid format: use MP4, MOV, AVI, WebM or MKV' })
      return false
    }
    let ticket
    try {
      ticket = await uploadUrl(file.name, folderId)
    } catch (err) {
      update(key, { status: 'error', error: `Server error: ${(err as Error).message}` })
      return false
    }
    update(key, { status: 'uploading', warning: ticket.warning })
    onChanged() // the video row exists now
    try {
      await putFile(ticket, file, (pct) => update(key, { pct }))
    } catch (err) {
      update(key, { status: 'error', error: (err as Error).message })
      return false
    }
    update(key, { status: 'done', pct: 100 })
    makeThumbnail(ticket.video.id).then(onChanged, () => {})
    return !ticket.warning
  }

  function start(list: FileList | null) {
    const files = Array.from(list ?? [])
    if (!files.length) return
    const batch: Row[] = files.map((f) => ({ key: nextKey++, name: f.name, size: f.size, pct: 0, status: 'checking' }))
    setRows((rs) => [...rs, ...batch])
    Promise.all(files.map((file, i) => uploadOne(file, batch[i].key))).then((ok) => {
      onChanged()
      // All clean: close by itself as before; otherwise leave the errors and warnings on screen
      if (ok.every(Boolean)) setTimeout(() => mounted.current && onClose(), 800)
    })
  }

  const busy = rows.some((r) => r.status === 'uploading' || r.status === 'checking')

  return (
    <Modal
      title={`Upload videos to ${folderName}`}
      onClose={onClose}
      footer={
        <Button variant={busy ? 'ghost' : 'primary'} onClick={onClose}>
          {busy ? 'Hide' : 'Done'}
        </Button>
      }
    >
      <button
        type="button"
        className={`studio-drop${over ? ' is-over' : ''}`}
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setOver(false)
          start(e.dataTransfer.files)
        }}
      >
        <UploadCloud />
        <span className="studio-drop__text">Drop videos here or click to browse</span>
        <span className="studio-drop__formats">MP4, MOV, AVI, WebM, MKV — multiple files supported</span>
      </button>
      <input
        ref={input}
        type="file"
        accept="video/*"
        multiple
        hidden
        onChange={(e) => {
          start(e.target.files)
          e.target.value = ''
        }}
      />
      {rows.length > 0 && (
        <ul className="studio-uploads">
          {rows.map((r) => (
            <li key={r.key} className={`studio-upload studio-upload--${r.status}`}>
              <div className="studio-upload__info">
                <span className="studio-upload__name" title={r.name}>
                  {r.name}
                </span>
                <span className="studio-upload__size">{formatSize(r.size)}</span>
                <span className="studio-upload__status">
                  {r.status === 'done' && <CheckCircle2 aria-label="Done" />}
                  {r.status === 'error' && <CircleAlert aria-label="Failed" />}
                  {r.status === 'checking' && 'Checking…'}
                  {r.status === 'uploading' && `${r.pct}%`}
                </span>
              </div>
              {r.status === 'error' ? (
                <div className="studio-upload__error">{r.error}</div>
              ) : (
                <div className="studio-progress" role="progressbar" aria-valuenow={r.pct} aria-valuemin={0} aria-valuemax={100}>
                  <div className="studio-progress__fill" style={{ width: `${r.pct}%` }} />
                </div>
              )}
              {r.warning && (
                <div className="studio-upload__warning">
                  <TriangleAlert aria-hidden />
                  {r.warning}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Modal>
  )
}
