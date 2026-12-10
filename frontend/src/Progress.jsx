import { Icon } from './icons'
import { pct } from './lib'

export const STEPS = [
  ['research', 'Researching', (d) => d.items != null && `${d.items} items from ${d.sources} sources`],
  ['screen', 'Screening', (d) => d.accepted != null && `${d.accepted} accepted${d.blocked?.length ? `, ${d.blocked.length} blocked (${d.blocked.map((b) => `${b.id} ${b.status.toLowerCase()}`).join(', ')})` : ', nothing blocked'}`],
  ['debate', 'Debating', (d) => d.arguments ? (d.reused ? 'nothing new since last run, debate reused' : `Bull ${d.arguments.bull} · Bear ${d.arguments.bear} · Skeptic ${d.arguments.skeptic} verified claims${d.dropped ? `, ${d.dropped} dropped` : ''}`) : 'Bull, Bear and Skeptic are arguing'],
  ['judge', 'Judging', (d) => d.probability != null && `Judge ${pct(d.llm_probability)} + statistical prior ${pct(d.prior)} → ${pct(d.probability)}`],
  ['explain', 'Explaining', () => 'plain English and Hindi'],
]

export function Progress({ ticker, stages }) {
  return (
    <section className="glass panel progress" role="status" aria-live="polite">
      <h2 className="panel-title">Analysing {ticker}</h2>
      <ol className="progress-steps">
        {STEPS.map(([key, label, detail]) => {
          const st = stages[key]
          const state = st?.status === 'done' ? 'done' : st ? 'running' : 'waiting'
          return (
            <li key={key} className={state}>
              <span className="step-dot" aria-hidden="true">{state === 'done' && <Icon name="check" size={10} />}</span>
              <b>{label}</b>
              <span className="muted">{(st && detail(st)) || (state === 'waiting' ? 'waiting' : 'working…')}</span>
              <span className="sr-only">{state}</span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
