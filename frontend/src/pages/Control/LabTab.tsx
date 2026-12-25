// Lab tab: a scaffold for trying a new feature on one analysed video. Pick a video, build the
// feature in the workspace, run it; results show in step 3. The Run action is a placeholder
// (as in the Flask page) until a feature is built here.
import { Play } from 'lucide-react'
import { useState } from 'react'
import { Button } from '../../ui'
import { errorMessage, useOverview, videoName } from './api'
import { Step } from './Step'

export function LabTab() {
  const overview = useOverview()
  const videos = overview.data?.analyzed_videos ?? []
  const [videoId, setVideoId] = useState('')
  const [result, setResult] = useState<string | null>(null)

  function pickVideo(id: string) {
    setVideoId(id)
    setResult(null)
  }

  function run() {
    if (!videoId) return
    setResult(`TODO: implement feature for video #${videoId}`)
  }

  return (
    <div className="ctl-steps">
      <Step n={1} title="Select a video">
        <select className="input ctl-select" value={videoId} onChange={(e) => pickVideo(e.target.value)} disabled={overview.isPending}>
          <option value="">Choose...</option>
          {videos.map((v) => (
            <option key={v.id} value={v.id}>
              {videoName(v)}
            </option>
          ))}
        </select>
        {overview.isError && <p className="ctl-status ctl-status--error">{errorMessage(overview.error)}</p>}
      </Step>

      {videoId && (
        <Step n={2} title="Workspace">
          <p className="ctl-status">Build your new feature here.</p>
          <div className="ctl-range-info">
            <span>Video #{videoId}</span>
            <Button variant="primary" size="sm" icon={<Play />} onClick={run}>
              Run
            </Button>
          </div>
        </Step>
      )}

      {videoId && result !== null && (
        <Step n={3} title="Results">
          <p className="ctl-status">{result}</p>
        </Step>
      )}
    </div>
  )
}
