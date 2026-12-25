// Studio: the video library (folders and videos, Drive-like), uploads, the pose player and
// pose analysis. /studio is the top level, /folder/:folderId a folder; ?body_focus= filters videos.
// Deep links from other pages open a video in the player: /studio?open=<id>&t=<s>[&a=<s>&b=<s>].
import { useQueryClient } from '@tanstack/react-query'
import {
  CornerLeftUp, Film, Folder as FolderIcon, FolderInput, FolderOpen, FolderPlus, Pencil, Play, RefreshCw, ScanLine, Star, Trash2,
  Upload, XCircle,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type MouseEvent } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { TopbarSlot } from '../../layout/AppShell'
import {
  Badge, Breadcrumbs, Button, ConfirmDialog, EmptyState, EntryBrowser, EntrySkeleton, filterByName, MoveDialog, NameDialog,
  SearchInput, Segmented, SortSelect, sortEntries, toast, Toolbar, useBrowserPrefs, useFolderDnd, ViewToggle, type BrowserEntry,
  type BrowserView, type MenuItem, type PickerLevel,
} from '../../ui'
import { AnalyzeDialog } from './AnalyzeDialog'
import {
  cancelAnalysis, cardToVideo, createFolder, deleteFolder, deleteVideo, FOCUS_LABEL, formatDate, getStudioVideo, libraryKey, loadLibrary,
  moveFolder, moveVideo, renameFolder, renameVideo, startAnalysis, useAppConfig, useLibrary, type AnalyzeBody, type BodyFocus, type Crumb,
  type Folder, type Video,
} from './api'
import { useAnalysisJobs, type Job } from './jobs'
import { cfg } from './pose'
import type { ProInitial } from './useStudioPro'
import { UploadDialog } from './UploadDialog'
import { VideoPlayer } from './VideoPlayer'
import './studio.css'

// Videos have thumbnails: the Studio opens in grid view unless the user picked list
try {
  if (!localStorage.getItem('studioView')) localStorage.setItem('studioView', 'grid')
} catch {
  /* storage blocked */
}

const FOCUS_FILTERS: { key: '' | BodyFocus; label: string }[] = [
  { key: '', label: 'All' },
  { key: 'upper', label: 'Upper' },
  { key: 'lower', label: 'Lower' },
  { key: 'full', label: 'Full' },
]
const isFocus = (v: string | null): v is BodyFocus => v === 'upper' || v === 'lower' || v === 'full'

/** One level of the folder tree for the "Move to…" picker. */
const loadLevel = async (id: number | null): Promise<PickerLevel> => {
  const l = await loadLibrary(id)
  return { folder: l.folder, breadcrumbs: l.breadcrumbs, folders: l.folders }
}

type Entry = { type: 'folder'; data: Folder } | { type: 'video'; data: Video }

const entryName = (e: Entry) => (e.type === 'folder' ? e.data.name : e.data.title)

type Dialog =
  | { kind: 'new-folder' }
  | { kind: 'upload' }
  | { kind: 'rename'; entry: Entry }
  | { kind: 'move'; entry: Entry }
  | { kind: 'delete'; entry: Entry }
  | { kind: 'rerun'; video: Video }
  | { kind: 'analyze'; video: Video }
  | { kind: 'cancel'; video: Video }

export default function Studio() {
  const params = useParams()
  const folderId = params.folderId ? Number(params.folderId) : null
  const [search, setSearch] = useSearchParams()
  const focusParam = search.get('body_focus')
  const bodyFocus = isFocus(focusParam) ? focusParam : ''
  const navigate = useNavigate()
  const qc = useQueryClient()
  const library = useLibrary(folderId, bodyFocus)
  const config = useAppConfig().data

  const { view, setView, sort, setSort } = useBrowserPrefs('studio')
  // The name filter belongs to the folder it was typed in
  const [filterState, setFilterState] = useState({ folder: folderId, q: '' })
  const filter = filterState.folder === folderId ? filterState.q : ''
  const setFilter = (q: string) => setFilterState({ folder: folderId, q })
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [playing, setPlaying] = useState<Video | null>(null)
  const [deepLink, setDeepLink] = useState<{ id: number; initial: ProInitial } | null>(null)

  // Deep link: open the video (ownership is checked by /api/studio/videos/<id>), then seek / loop
  const openParam = parseInt(search.get('open') ?? '', 10)
  const handledOpen = useRef<number | null>(null)
  useEffect(() => {
    if (!openParam || handledOpen.current === openParam) return
    handledOpen.current = openParam
    const num = (k: string) => {
      const v = parseFloat(search.get(k) ?? '')
      return isFinite(v) ? v : undefined
    }
    const initial: ProInitial = { t: num('t'), a: num('a'), b: num('b') }
    getStudioVideo(openParam)
      .then((card) => {
        setDeepLink({ id: card.id, initial })
        setPlaying(cardToVideo(card))
      })
      .catch(() => {
        /* not found or not yours: stay on the library, as before */
      })
  }, [openParam, search])

  const refresh = () => qc.invalidateQueries({ queryKey: libraryKey })
  const focusQuery = bodyFocus ? `?body_focus=${bodyFocus}` : ''
  const folderHref = (id: number | null) => (id === null ? `/studio${focusQuery}` : `/folder/${id}${focusQuery}`)

  const pages = library.data?.pages
  const first = pages?.[0]
  const videos = useMemo(() => pages?.flatMap((p) => p.videos) ?? [], [pages])
  const folders = useMemo(() => first?.folders ?? [], [first])
  const crumbs: Crumb[] = first?.breadcrumbs ?? []
  const folderName = first ? (first.folder?.name ?? 'Studio') : folderId === null ? 'Studio' : ''
  const parent = crumbs.length >= 2 ? crumbs[crumbs.length - 2] : null

  useEffect(() => {
    document.title = `${folderName || 'Studio'} · Paso`
  }, [folderName])

  // ── Analysis jobs ──────────────────────────────────────────────────────────

  const jobs = useAnalysisJobs({
    pollMs: cfg(config, 'analysis', 'progress_poll_interval_ms', 5000),
    onFinished: (id, status) => {
      const title = videos.find((v) => v.id === id)?.title ?? `Video ${id}`
      if (status === 'done') toast({ title: 'Pose analysis finished', detail: title })
      else if (status === 'error') toast({ tone: 'error', title: 'Pose analysis failed', detail: title })
      refresh()
    },
  })
  const { resume } = jobs
  const videoIds = videos.map((v) => v.id).join(',')
  useEffect(() => {
    if (videoIds) resume(videoIds.split(',').map(Number))
  }, [videoIds, resume])

  async function runAnalysis(video: Video, body: AnalyzeBody) {
    setDialog(null)
    setPlaying(null)
    jobs.start(video.id)
    try {
      await startAnalysis(video.id, body)
    } catch (err) {
      jobs.drop(video.id)
      toast({ tone: 'error', title: 'Could not start the analysis', detail: (err as Error).message })
    }
  }

  // ── Entries ────────────────────────────────────────────────────────────────

  const entries = useMemo<Entry[]>(() => {
    const created = (e: Entry) => e.data.created_at
    const fs = folders.map((f): Entry => ({ type: 'folder', data: f }))
    const vs = videos.map((v): Entry => ({ type: 'video', data: v }))
    return [
      ...sortEntries(filterByName(fs, filter, entryName), sort, entryName, created),
      ...sortEntries(filterByName(vs, filter, entryName), sort, entryName, created),
    ]
  }, [folders, videos, sort, filter])

  async function move(entry: Entry, to: number | null, toName: string) {
    if (entry.type === 'folder' && entry.data.id === to) return
    if (entry.type === 'folder') await moveFolder(entry.data.id, to)
    else await moveVideo(entry.data.id, to)
    await refresh()
    toast(`Moved “${entryName(entry)}” to “${toName}”`)
  }

  const dnd = useFolderDnd({
    current: folderId,
    onMove: (item, to, toName) => {
      const entry = entries.find((e) => `${e.type}-${e.data.id}` === item.key)
      if (!entry) return
      move(entry, to, toName).catch((err: Error) => toast({ tone: 'error', title: 'Could not move', detail: err.message }))
    },
  })

  const hasPose = (v: Video) => !!v.has_pose || jobs.jobs[v.id]?.status === 'done'

  function menu(entry: Entry): MenuItem[] {
    const moveUp: MenuItem[] =
      folderId === null
        ? []
        : [
            {
              label: parent ? `Move up to ${parent.name}` : 'Move to Studio',
              icon: <CornerLeftUp />,
              onSelect: () =>
                move(entry, parent?.id ?? null, parent?.name ?? 'Studio').catch((err: Error) =>
                  toast({ tone: 'error', title: 'Could not move', detail: err.message }),
                ),
            },
          ]
    const common: MenuItem[] = [
      { label: 'Rename', icon: <Pencil />, onSelect: () => setDialog({ kind: 'rename', entry }) },
      { label: 'Move to…', icon: <FolderInput />, onSelect: () => setDialog({ kind: 'move', entry }) },
      ...moveUp,
      { label: 'Delete', icon: <Trash2 />, danger: true, separated: true, onSelect: () => setDialog({ kind: 'delete', entry }) },
    ]
    if (entry.type === 'folder')
      return [{ label: 'Open', icon: <FolderIcon />, onSelect: () => navigate(folderHref(entry.data.id)) }, ...common]
    const v = entry.data
    const job = jobs.jobs[v.id]
    const analysis: MenuItem[] =
      job?.status === 'running'
        ? [{ label: 'Cancel analysis', icon: <XCircle />, onSelect: () => setDialog({ kind: 'cancel', video: v }) }]
        : hasPose(v)
          ? [{ label: 'Re-run analysis', icon: <RefreshCw />, disabled: !v.gcs_url, onSelect: () => setDialog({ kind: 'rerun', video: v }) }]
          : [{ label: 'Analyze', icon: <ScanLine />, disabled: !v.gcs_url, onSelect: () => setDialog({ kind: 'analyze', video: v }) }]
    return [
      { label: 'Play', icon: <Play />, disabled: !v.gcs_url, onSelect: () => setPlaying(v) },
      ...analysis,
      ...common,
    ]
  }

  const rows: BrowserEntry[] = entries.map((entry) => {
    const key = `${entry.type}-${entry.data.id}`
    const name = entryName(entry)
    const drag = { key, kind: entry.type, id: entry.data.id, name, isFolder: entry.type === 'folder' }
    if (entry.type === 'folder') {
      const f = entry.data
      return {
        key,
        name,
        icon: <FolderIcon />,
        tone: 'folder',
        href: folderHref(f.id),
        folderId: f.id,
        drag,
        sub: 'Folder',
        cells: [<span key="p" className="muted">—</span>, <span key="f" className="muted">—</span>, formatDate(f.created_at)],
        menu: menu(entry),
      }
    }
    const v = entry.data
    const job = jobs.jobs[v.id]
    const status = job ? (
      <JobStatus job={job} onCancel={() => setDialog({ kind: 'cancel', video: v })} />
    ) : hasPose(v) ? (
      <span className="studio-analyzed">
        <Star aria-hidden />
        Analyzed
      </span>
    ) : (
      <span className="muted">Not analyzed</span>
    )
    return {
      key,
      name,
      icon: <Thumb video={v} view={view} />,
      tone: 'thumb',
      onOpen: v.gcs_url ? () => setPlaying(v) : undefined,
      drag,
      badges: <VideoBadges video={v} analyzed={hasPose(v)} />,
      sub: job ? status : formatDate(v.created_at),
      cells: [status, v.body_focus ? FOCUS_LABEL[v.body_focus] : <span className="muted">—</span>, formatDate(v.created_at)],
      menu: menu(entry),
    }
  })

  const newButtons = (
    <>
      <Button icon={<FolderPlus />} onClick={() => setDialog({ kind: 'new-folder' })} disabled={!first}>
        New folder
      </Button>
      <Button variant="primary" icon={<Upload />} onClick={() => setDialog({ kind: 'upload' })} disabled={!first}>
        Upload videos
      </Button>
    </>
  )

  const setFocus = (f: '' | BodyFocus) =>
    setSearch(
      (s) => {
        const next = new URLSearchParams(s)
        if (f) next.set('body_focus', f)
        else next.delete('body_focus')
        return next
      },
      { replace: true },
    )

  const empty = first && folders.length === 0 && videos.length === 0
  const notFound = library.error?.message === 'not found'
  const current = playing ? (videos.find((v) => v.id === playing.id) ?? playing) : null

  return (
    <div className="studio">
      <TopbarSlot>
        <Breadcrumbs rootName="Studio" rootHref={folderHref(null)} crumbs={crumbs} href={folderHref} dnd={dnd} />
      </TopbarSlot>

      <Toolbar>
        <SearchInput value={filter} onChange={setFilter} placeholder="Filter by name" />
        <div className="toolbar__group toolbar__group--grow">
          <span className="studio-focus" title="Body focus (from pose analysis)">
            <Segmented value={bodyFocus} onChange={setFocus} items={FOCUS_FILTERS} />
          </span>
          <SortSelect value={sort} onChange={setSort} />
          <ViewToggle value={view} onChange={setView} />
        </div>
        <div className="toolbar__group toolbar__group--grow">{newButtons}</div>
      </Toolbar>

      {library.isPending && <EntrySkeleton view={view} />}
      {library.isError && (
        <EmptyState
          icon={<FolderOpen />}
          tone="error"
          title={notFound ? 'This folder doesn’t exist' : 'Couldn’t load this folder'}
          text={notFound ? 'It may have been deleted or moved.' : library.error.message}
        >
          {notFound ? <Button onClick={() => navigate(folderHref(null))}>Go to Studio</Button> : <Button onClick={() => library.refetch()}>Try again</Button>}
        </EmptyState>
      )}
      {empty &&
        (bodyFocus ? (
          <EmptyState icon={<Film />} title={`No ${FOCUS_LABEL[bodyFocus].toLowerCase()} videos here`} text="Analyzed videos are sorted by the body part that moves most.">
            <Button onClick={() => setFocus('')}>Show all videos</Button>
          </EmptyState>
        ) : (
          <EmptyState icon={<FolderOpen />} title="This folder is empty" text="Upload videos or create a folder to get started.">
            {newButtons}
          </EmptyState>
        ))}
      {first && !empty && entries.length === 0 && <EmptyState title={`Nothing matches “${filter}”`} />}

      {first && entries.length > 0 && (
        <EntryBrowser
          view={view}
          label={`Contents of ${folderName}`}
          dnd={dnd}
          columns={[
            { label: 'Pose', width: 240 },
            { label: 'Focus', width: 110, hideSm: true },
            { label: 'Created', width: 130, hideSm: true },
          ]}
          entries={rows}
        />
      )}

      {library.hasNextPage && (
        <div className="studio-more">
          <Button onClick={() => library.fetchNextPage()} disabled={library.isFetchingNextPage}>
            {library.isFetchingNextPage ? 'Loading…' : 'Load more'}
          </Button>
        </div>
      )}

      {/* ── Player ── */}
      {current && (
        <VideoPlayer
          key={current.id}
          video={current}
          hasPose={hasPose(current)}
          config={config}
          initial={deepLink?.id === current.id ? deepLink.initial : undefined}
          onAnalyze={(video) => setDialog({ kind: 'analyze', video })}
          onClose={() => {
            setPlaying(null)
            setDeepLink(null)
          }}
        />
      )}

      {/* ── Dialogs ── */}
      {dialog?.kind === 'new-folder' && (
        <NameDialog
          title={`New folder in ${folderName}`}
          label="Folder name"
          submitLabel="Create folder"
          onSubmit={async (name) => {
            await createFolder(name, folderId)
            await refresh()
            toast(`Created folder “${name}”`)
          }}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === 'rename' && (
        <NameDialog
          title={`Rename ${dialog.entry.type}`}
          tag={dialog.entry.data.id}
          label={dialog.entry.type === 'folder' ? 'Folder name' : 'Video title'}
          initial={entryName(dialog.entry)}
          submitLabel="Save"
          onSubmit={async (name) => {
            const { entry } = dialog
            if (entry.type === 'folder') await renameFolder(entry.data.id, name)
            else await renameVideo(entry.data.id, name)
            await refresh()
            toast(`Renamed to “${name}”`)
          }}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === 'move' && (
        <MoveDialog
          title={`Move “${entryName(dialog.entry)}”`}
          rootName="Studio"
          scope="studio"
          load={loadLevel}
          start={folderId}
          exclude={dialog.entry.type === 'folder' ? dialog.entry.data.id : undefined}
          onMove={(to, toName) => move(dialog.entry, to, toName)}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === 'delete' && (
        <ConfirmDialog
          title={dialog.entry.type === 'folder' ? 'Delete folder?' : 'Delete video?'}
          confirmLabel={dialog.entry.type === 'folder' ? 'Delete folder' : 'Delete video'}
          onConfirm={async () => {
            const { entry } = dialog
            if (entry.type === 'folder') await deleteFolder(entry.data.id)
            else await deleteVideo(entry.data.id)
            await refresh()
            toast(`Deleted “${entryName(entry)}”`)
          }}
          onClose={() => setDialog(null)}
        >
          {dialog.entry.type === 'folder' ? (
            <p>
              Delete the folder <strong>{dialog.entry.data.name}</strong>? Its subfolders are deleted too; videos inside them move to the
              Studio top level.
            </p>
          ) : (
            <p>
              Delete <strong>{dialog.entry.data.title}</strong>? The video file, its thumbnail and its pose data are removed. This cannot
              be undone.
            </p>
          )}
        </ConfirmDialog>
      )}
      {dialog?.kind === 'upload' && (
        <UploadDialog folderId={folderId} folderName={folderName} onChanged={refresh} onClose={() => setDialog(null)} />
      )}
      {dialog?.kind === 'rerun' && (
        <ConfirmDialog
          title="Re-run analysis?"
          message="This deletes the existing pose data and runs a new analysis. Previous results will be replaced."
          confirmLabel="Re-run"
          tone="primary"
          onConfirm={() => {
            const video = dialog.video
            // ConfirmDialog closes itself after this; open the analyze step on the next tick
            setTimeout(() => setDialog({ kind: 'analyze', video }))
          }}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === 'analyze' && (
        <AnalyzeDialog video={dialog.video} onStart={(body) => runAnalysis(dialog.video, body)} onClose={() => setDialog(null)} />
      )}
      {dialog?.kind === 'cancel' && (
        <ConfirmDialog
          title="Cancel analysis?"
          message="This stops the GPU job and deletes any partial results."
          confirmLabel="Cancel job"
          busyLabel="Cancelling…"
          onConfirm={async () => {
            const id = dialog.video.id
            await cancelAnalysis(id)
            jobs.finish(id, 'cancelled')
          }}
          onClose={() => setDialog(null)}
        />
      )}
    </div>
  )
}

function JobStatus({ job, onCancel }: { job: Job; onCancel: () => void }) {
  const stop = (e: MouseEvent) => e.stopPropagation()
  return (
    <span className={`studio-job studio-job--${job.status}`} onClick={stop}>
      <span className="studio-job__text">{job.text}</span>
      {job.status === 'running' && (
        <Button size="sm" variant="ghost" className="studio-job__cancel" onClick={onCancel}>
          Cancel
        </Button>
      )}
    </span>
  )
}

function VideoBadges({ video, analyzed }: { video: Video; analyzed: boolean }) {
  return (
    <>
      {analyzed && (
        <span className="entry-flag studio-star" title="Pose analyzed">
          <Star aria-label="Pose analyzed" />
        </span>
      )}
      {video.body_focus && video.body_focus !== 'full' && <Badge tone="accent">{video.body_focus === 'upper' ? 'Upper' : 'Lower'}</Badge>}
    </>
  )
}

/** Thumbnail image; without one, grid cards grab a frame from the video itself once scrolled into view. */
function Thumb({ video, view }: { video: Video; view: BrowserView }) {
  const [failed, setFailed] = useState<string | null>(null)
  if (video.thumbnail_url && failed !== video.thumbnail_url)
    return <img src={video.thumbnail_url} alt="" loading="lazy" draggable={false} onError={() => setFailed(video.thumbnail_url ?? null)} />
  if (video.gcs_url && view === 'grid') return <LazyVideoThumb src={video.gcs_url} />
  return <Film />
}

function LazyVideoThumb({ src }: { src: string }) {
  const ref = useRef<HTMLVideoElement>(null)
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setVisible(true)
          io.disconnect()
        }
      },
      { rootMargin: '200px' },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [])
  return (
    <video
      ref={ref}
      src={visible ? src : undefined}
      preload={visible ? 'metadata' : 'none'}
      muted
      playsInline
      draggable={false}
      onLoadedMetadata={(e) => {
        e.currentTarget.currentTime = Math.min(1, e.currentTarget.duration || 1)
      }}
    />
  )
}
