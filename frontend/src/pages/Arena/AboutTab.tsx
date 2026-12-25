// How scoring works: the practice rubric (criteria, weights, formulas, confidence).
import { Card } from '../../ui'

const ROWS = [
  ['Timing', '25%', '10 × (70% share of steps within ±70 ms of the beat + 30% × (1 − spread / 120 ms)). Without a beat grid: step regularity only.'],
  ['Musicality', '25%', 'Musicality score / 10 (on-beat 55%, consistency 25%, breaks marked 12%, taps on 4/8 8%). Needs the song analysed; otherwise your self-assessment.'],
  ['Technique', '20%', 'Mean of the posture, smoothness, footwork and body-movement indicators / 10.'],
  ['Connection', '15%', 'Partnering indicator / 10 (movement sync between partners). Needs both dancers in frame; otherwise your self-assessment.'],
  ['Variety & showmanship', '15%', '70% measured variety (movement kinds, turns) + 30% your showmanship slider.'],
]

export function AboutTab() {
  return (
    <div className="arena-page">
      <Card title="Practice rubric (estimate)">
        <div className="arena-text">
          <p>
            Each criterion is scored 0–10 and labelled <b>measured</b> (from the video's pose analysis and, when the song is analysed in
            Musicality, the beat grid), <b>self</b> (your slider) or <b>mixed</b>. The total is a weighted mean of the criteria that have a
            score, scaled to 0–100.
          </p>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Criterion</th>
                  <th>Weight</th>
                  <th>How it is scored</th>
                </tr>
              </thead>
              <tbody>
                {ROWS.map(([name, weight, how]) => (
                  <tr key={name}>
                    <td>{name}</td>
                    <td>{weight}</td>
                    <td>{how}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>
            Confidence is <b>high</b> when at least four criteria are measured, the beat grid is used and the pose data has no quality flags;{' '}
            <b>medium</b> with two or more measured; otherwise <b>low</b>. Challenge checks use detected events (turns, pauses, steps inside
            the mambo, breaks marked) where possible; the rest are ticked by you.
          </p>
          <p>
            <span className="arena-estimate">estimate</span> These are practice estimates from 2D video. Real J&amp;J judges score live, in
            context, and differently from event to event.
          </p>
        </div>
      </Card>
    </div>
  )
}
