// Numbered step card used by the Analysis, AIGC and 3D tabs.
import type { ReactNode } from 'react'
import { Card } from '../../ui'

export function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <Card>
      <div className="ctl-step">
        <span className="ctl-step__num">{n}</span>
        <div className="ctl-step__body">
          <h3 className="ctl-step__title">{title}</h3>
          {children}
        </div>
      </div>
    </Card>
  )
}
