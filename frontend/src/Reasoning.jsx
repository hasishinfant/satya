import { Icon } from './icons'
import { pct } from './lib'
import { Cite } from './ui'

// A change in probability as signed points: +3.0 pts, −8.0 pts.
export const pts = (e) => `${e >= 0 ? '+' : '−'}${Math.abs(e * 100).toFixed(1)} pts`

// In-between values keep one decimal so each step visibly adds up (49.4%); whole numbers stay whole (50%).
export const level = (v, kind) => pct(v, kind === 'final' || Math.round(v * 1000) % 10 === 0 ? 0 : 1)

const ICON = { factor: 'scale', step: 'file', adjust: 'shieldCheck', blend: 'layers' }

function Row({ r, scale, onOpen }) {
  if (r.effect == null) {
    return (
      <li className={'rung total ' + r.kind}>
        <span className="rung-label">{r.label}</span>
        <b className="rung-num">{level(r.value, r.kind)}</b>
      </li>
    )
  }
  const dir = r.effect > 0 ? 'up' : r.effect < 0 ? 'down' : ''
  return (
    <li className={'rung ' + r.kind}>
      <span className="rung-label">
        <Icon name={ICON[r.kind] || 'activity'} />
        <span>{r.label}{r.detail && <span className="muted"> · {r.detail}</span>}</span>
        {r.evidence_id && <Cite id={r.evidence_id} onOpen={onOpen} />}
      </span>
      <span className="rung-bar" aria-hidden="true">
        <span className={'fill ' + dir} style={{ width: `${Math.min(100, (Math.abs(r.effect) / scale) * 100)}%` }} />
      </span>
      <b className={'rung-num ' + dir}>{pts(r.effect)}</b>
    </li>
  )
}

// Every move from 50% to the final forecast: statistical factors, then each cited step of the judge,
// then the 50/50 blend. The server builds the rows so they always add up.
export function Reasoning({ rows, ignored = [], onOpen }) {
  if (!rows?.length) return null
  const scale = Math.max(0.01, ...rows.filter((r) => r.effect != null).map((r) => Math.abs(r.effect)))
  const final = rows[rows.length - 1].value
  const cited = rows.filter((r) => r.kind === 'step').length
  return (
    <section className="reasoning" aria-labelledby="reasoning-title">
      <h3 id="reasoning-title"><Icon name="flow" />How Satya got to {pct(final)}</h3>
      <p className="muted small">
        {cited
          ? `The judge moved the statistical view only with ${cited} cited step${cited > 1 ? 's' : ''}. Each quote was checked against its source.`
          : 'The judge found no cited reason to move away from the statistical model.'}
      </p>
      <ol className="ladder">
        {rows.map((r, i) => <Row key={i} r={r} scale={scale} onOpen={onOpen} />)}
      </ol>
      {ignored.length > 0 && (
        <p className="muted small">
          Set aside {ignored.length} step{ignored.length > 1 ? 's' : ''} citing {ignored.map((d) => d.evidence_id).join(', ')}:
          the statistical model already counts that data, so it is not counted twice.
        </p>
      )}
    </section>
  )
}
