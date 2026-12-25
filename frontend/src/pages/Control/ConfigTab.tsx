// Config tab: global configs (bachata.global_configs) as JSON documents. Saving pose_config also
// pushes it to GCS and hot-reloads the GPU service (server side).
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Plus } from 'lucide-react'
import { useState } from 'react'
import { Button, ConfirmDialog, EmptyState, Modal, Spinner, toast, Toolbar } from '../../ui'
import { configsKey, deleteConfig, errorMessage, getConfig, parseDateTime, saveConfig, useConfigs } from './api'

export function ConfigTab() {
  const configs = useConfigs()
  // undefined: closed; null: new config; otherwise the key being edited
  const [editing, setEditing] = useState<string | null | undefined>(undefined)

  return (
    <div className="ctl-stack">
      <section>
        <h3 className="ctl-section-title">Global configs</h3>
        <Toolbar>
          <Button variant="primary" icon={<Plus />} onClick={() => setEditing(null)}>
            New config
          </Button>
        </Toolbar>
        {configs.isPending ? (
          <Spinner />
        ) : configs.isError ? (
          <EmptyState tone="error" icon={<AlertTriangle />} title="Could not load configs" text={errorMessage(configs.error)} />
        ) : (
          <div className="table-wrap">
            <table className="table table--clickable">
              <thead>
                <tr>
                  <th>Key</th>
                  <th>Updated</th>
                  <th style={{ width: 80 }} />
                </tr>
              </thead>
              <tbody>
                {configs.data.map((c) => (
                  <tr key={c.key} onClick={() => setEditing(c.key)}>
                    <td>
                      <strong className="ctl-mono">{c.key}</strong>
                    </td>
                    <td className="ctl-muted">{parseDateTime(c.updated_at)?.toLocaleString() ?? ''}</td>
                    <td className="num">
                      <Button
                        size="sm"
                        onClick={(e) => {
                          e.stopPropagation()
                          setEditing(c.key)
                        }}
                      >
                        Edit
                      </Button>
                    </td>
                  </tr>
                ))}
                {configs.data.length === 0 && (
                  <tr>
                    <td colSpan={3} className="ctl-empty-row">
                      No configs
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {editing !== undefined && <ConfigDialog configKey={editing} onClose={() => setEditing(undefined)} />}
    </div>
  )
}

function ConfigDialog({ configKey, onClose }: { configKey: string | null; onClose: () => void }) {
  const qc = useQueryClient()
  const current = useQuery({
    queryKey: ['control', 'config', configKey],
    queryFn: () => getConfig(configKey!),
    enabled: configKey !== null,
    gcTime: 0,
  })
  const [key, setKey] = useState('')
  // null until the user types: the loaded value is shown until then
  const [text, setText] = useState<string | null>(configKey === null ? '{\n  \n}' : null)
  const [status, setStatus] = useState<{ tone: 'error' | 'info'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const loaded = current.isSuccess ? JSON.stringify(current.data, null, 2) : current.isError ? '{}' : ''
  const value = text ?? loaded

  async function save() {
    const k = (configKey ?? key).trim()
    if (!k) return setStatus({ tone: 'error', text: 'Key is required' })
    let data: unknown
    try {
      data = JSON.parse(value)
    } catch (e) {
      return setStatus({ tone: 'error', text: `Invalid JSON: ${errorMessage(e)}` })
    }
    setBusy(true)
    setStatus({ tone: 'info', text: 'Saving…' })
    try {
      await saveConfig(k, data)
      await qc.invalidateQueries({ queryKey: configsKey })
      toast(`Saved ${k}`)
      onClose()
    } catch (e) {
      setStatus({ tone: 'error', text: errorMessage(e) })
      setBusy(false)
    }
  }

  return (
    <>
      <Modal
        size="lg"
        title={configKey ? `Edit: ${configKey}` : 'New config'}
        onClose={onClose}
        footer={
          <>
            {configKey && (
              <Button variant="danger" className="ctl-foot-left" onClick={() => setConfirmDelete(true)}>
                Delete
              </Button>
            )}
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button variant="primary" onClick={save} disabled={busy || (configKey !== null && current.isPending)}>
              {busy ? 'Saving…' : 'Save'}
            </Button>
          </>
        }
      >
        <div className="ctl-config-editor">
          <label className="field">
            Key
            <input
              className="input ctl-mono"
              placeholder="config_name"
              autoFocus={configKey === null}
              disabled={configKey !== null}
              value={configKey ?? key}
              onChange={(e) => setKey(e.target.value)}
            />
          </label>
          {configKey !== null && current.isPending ? (
            <Spinner />
          ) : (
            <textarea
              className="input ctl-json"
              spellCheck={false}
              autoFocus={configKey !== null}
              aria-label="Value (JSON)"
              value={value}
              onChange={(e) => {
                setText(e.target.value)
                setStatus(null)
              }}
            />
          )}
          {current.isError && <p className="form-error">Could not load the current value: {errorMessage(current.error)}</p>}
          {status && (
            <p className={status.tone === 'error' ? 'form-error' : 'form-hint'} role={status.tone === 'error' ? 'alert' : undefined}>
              {status.text}
            </p>
          )}
        </div>
      </Modal>
      {confirmDelete && configKey && (
        <ConfirmDialog
          title="Delete this config?"
          message={`${configKey} will be deleted. This cannot be undone.`}
          onClose={() => setConfirmDelete(false)}
          onConfirm={async () => {
            await deleteConfig(configKey)
            await qc.invalidateQueries({ queryKey: configsKey })
            toast(`Deleted ${configKey}`)
            onClose()
          }}
        />
      )}
    </>
  )
}
