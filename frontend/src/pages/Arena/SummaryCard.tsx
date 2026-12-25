// Consistency across the scored rounds of a session: total per round (line chart, with a table
// view below), per-criterion mean and spread, the steadiest and most variable criteria.
import { useState } from 'react'
import { Badge, Card } from '../../ui'
import { CRIT, dash, useSummary } from './api'

export function SummaryCard({ sessionId }: { sessionId: number }) {
  const { data: s } = useSummary(sessionId)
  if (!s || !s.runs) return null
  return (
    <Card title="Consistency across rounds" actions={<Badge>{s.runs} scored round(s)</Badge>}>
      <TotalChart ys={s.total.series} xs={s.round_nos} />
      <div className="table-wrap" style={{ marginTop: 'var(--sp-2)' }}>
        <table className="table">
          <thead>
            <tr>
              <th>Criterion</th>
              <th>Mean /10</th>
              <th>Spread (sd)</th>
              <th>Rounds</th>
            </tr>
          </thead>
          <tbody>
            {CRIT.map(([k]) => {
              const c = s.criteria[k]
              if (!c) return null
              return (
                <tr key={k}>
                  <td className="arena-name">
                    {c.label}
                    {k === s.most_consistent && <Badge tone="success">steadiest</Badge>}
                    {k === s.least_consistent && s.least_consistent !== s.most_consistent && <Badge tone="warning">most variable</Badge>}
                  </td>
                  <td>{dash(c.mean)}</td>
                  <td>{dash(c.sd)}</td>
                  <td>{c.n}</td>
                </tr>
              )
            })}
            <tr>
              <td>
                <b>Total /100</b>
              </td>
              <td>
                <b>{dash(s.total.mean)}</b>
              </td>
              <td>{dash(s.total.sd)}</td>
              <td>{s.runs}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="arena-p arena-muted">
        <span className="arena-estimate">estimate</span> {s.note}
      </p>
    </Card>
  )
}

// Practice total (0-100) per scored round. One series, so no legend: the card title names it.
const W = 640
const H = 180
const L = 34
const R = 12
const T = 10
const B = 22

function TotalChart({ ys, xs }: { ys: number[]; xs: number[] }) {
  const [hover, setHover] = useState<number | null>(null)
  if (!ys.length) return null
  const px = (i: number) => L + (ys.length < 2 ? (W - L - R) / 2 : (i * (W - L - R)) / (ys.length - 1))
  const py = (v: number) => T + (1 - v / 100) * (H - T - B)
  const path = ys.map((v, i) => `${i ? 'L' : 'M'}${px(i)},${py(v)}`).join(' ')
  const slot = ys.length < 2 ? W - L - R : (W - L - R) / (ys.length - 1)
  return (
    <div className="arena-chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Practice total per round" onMouseLeave={() => setHover(null)}>
        {[0, 50, 100].map((v) => (
          <g key={v}>
            <line className="arena-chart__grid" x1={L} x2={W - R} y1={py(v)} y2={py(v)} />
            <text className="arena-chart__axis" x={L - 6} y={py(v) + 4} textAnchor="end">
              {v}
            </text>
          </g>
        ))}
        {ys.map((_, i) => (
          <text key={i} className="arena-chart__axis" x={px(i)} y={H - 6} textAnchor="middle">
            R{xs[i]}
          </text>
        ))}
        {hover !== null && <line className="arena-chart__cross" x1={px(hover)} x2={px(hover)} y1={T} y2={H - B} />}
        <path className="arena-chart__line" d={path} />
        {ys.map((v, i) => (
          <circle key={i} className="arena-chart__dot" cx={px(i)} cy={py(v)} r={hover === i ? 5 : 4} />
        ))}
        {/* hit targets wider than the marks */}
        {ys.map((_, i) => (
          <rect key={i} x={px(i) - slot / 2} y={0} width={slot} height={H} fill="transparent" onMouseEnter={() => setHover(i)} />
        ))}
      </svg>
      {hover !== null && (
        <div
          className="arena-chart__tip"
          style={{ left: `${(px(hover) / W) * 100}%`, top: `${(py(ys[hover]) / H) * 100}%` }}
        >
          Round {xs[hover]}: <b>{ys[hover]}</b> / 100
        </div>
      )}
    </div>
  )
}
