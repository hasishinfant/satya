import { Calibration } from './charts'
import { Icon } from './icons'
import { inr, pct, signed } from './lib'
import { Reasoning } from './Reasoning'
import { AlertButton, Gauge, STATUS, Spark, useCountUp } from './ui'

// Plain-word status for each metric, so colour is never the only signal.
export const level = {
  ret: (x) => (x >= 0 ? ['Up', 'ok'] : ['Down', 'bad']),
  vol: (x) => (x < 0.25 ? ['Low', 'ok'] : x < 0.4 ? ['Medium', 'warn'] : ['High', 'bad']),
  beta: (x) => (x < 0.9 ? ['Defensive', 'ok'] : x <= 1.2 ? ['Market-like', 'info'] : ['Aggressive', 'warn']),
  dd: (x) => (x > -0.1 ? ['Mild', 'ok'] : x > -0.2 ? ['Moderate', 'warn'] : ['Deep', 'bad']),
}

// Each key number with a plain-word status. Rows whose data is missing are left out.
function metricRows(p) {
  return [
    ['1-month return', signed(p.r1m), level.ret(p.r1m)],
    ['3-month return', signed(p.r3m), level.ret(p.r3m)],
    p.idx_r3m != null && ['3-month vs NIFTY 50', signed(p.r3m - p.idx_r3m), level.ret(p.r3m - p.idx_r3m)],
    ['Volatility (yearly)', pct(p.vol), level.vol(p.vol)],
    p.beta != null && ['Beta to NIFTY', p.beta.toFixed(2), level.beta(p.beta)],
    ['Max drawdown', pct(p.mdd, 1), level.dd(p.mdd)],
  ].filter(Boolean)
}

const lean = (x) => (x > 0.001 ? 'up' : x < -0.001 ? 'down' : '')

function Scenarios({ s }) {
  return (
    <div className="scenarios" role="group" aria-label={`Scenarios over ${s.horizon} versus ${s.vs}`}>
      {s.cases.map((c) => (
        <div key={c.name} className={'scenario ' + lean(c.excess_return)}>
          <span>{c.name}</span>
          <b>{signed(c.excess_return)}</b>
          <small>{c.on_1_lakh >= 0 ? '+' : '−'}{inr(Math.abs(c.on_1_lakh))} on ₹1 lakh</small>
          <small className="muted">{c.odds}</small>
        </div>
      ))}
      <p className="muted small scen-note">vs NIFTY 50 over 4 weeks. {s.assumption}</p>
    </div>
  )
}

function Range({ r }) {
  return (
    <p className="range small"><b>Likely range {pct(r.low)}–{pct(r.high)}</b>
      <span className="muted"> · from {r.based_on.toLocaleString('en-IN')} similar past forecasts</span>
      <span className="sr-only">. {r.how}</span></p>
  )
}

// The most serious item the Gatekeeper blocked, as a button that jumps to it.
function WorstBlocked({ rejected, onOpen }) {
  const worst = rejected.find((r) => ['QUARANTINED', 'COORDINATED'].includes(r.status)) || rejected[0]
  if (!worst) return null
  const s = STATUS[worst.status]
  return (
    <AlertButton id={worst.id} onOpen={onOpen}>
      <Icon name={s?.icon || 'shieldX'} className="bad" />
      <span className="alert-text">{(s?.label || worst.status)} · {worst.id}: {worst.reason}</span>
    </AlertButton>
  )
}

function Metrics({ name, p }) {
  return (
    <table className="metrics">
      <caption className="sr-only">Key numbers for {name}</caption>
      <tbody>
        <tr><th scope="row">Last price</th><td>₹{p.last.toLocaleString('en-IN')}</td><td className="muted small">{p.last_date}</td></tr>
        {metricRows(p).map(([label, value, [word, t]]) => (
          <tr key={label}><th scope="row">{label}</th><td>{value}</td><td className={'status ' + t}><span className={'dot ' + t} aria-hidden="true" />{word}</td></tr>
        ))}
      </tbody>
    </table>
  )
}

export function Verdict({ res, onOpen, calib }) {
  const f = res.forecast
  const shown = useCountUp(f.probability)
  return (
    <>
      <div className="v-head">
        <div>
          <h2 className="v-title">{res.meta.name}</h2>
          <div className="muted small">{res.meta.sector} · {res.meta.industry}</div>
        </div>
        <span className="tick-chip">{res.ticker}</span>
      </div>

      <div className={'kpi ' + f.direction}>
        <div className="kpi-label"><Icon name="activity" />Chance to beat NIFTY 50</div>
        <Spark series={res.series} />
        <div className="kpi-num" aria-hidden="true">{pct(shown)}</div>
        <span className="sr-only">{pct(f.probability)}</span>
      </div>
      <Gauge p={f.probability} />
      <p className="statement">{f.statement}</p>
      {f.range && <Range r={f.range} />}
      {f.tested_edge && <EdgeNote e={f.tested_edge} prior={f.statistical_prior} />}
      {f.scenarios && <Scenarios s={f.scenarios} />}
      <WorstBlocked rejected={res.rejected} onOpen={onOpen} />
      <Metrics name={res.meta.name} p={res.price} />

      <div className="inset small">
        <Reasoning rows={f.reasoning} ignored={f.double_counted} onOpen={onOpen} />
        {res.consistency_check && <div className="warn-text"><Icon name="shieldCheck" />Consistency check: {res.consistency_check}</div>}
      </div>
      <Calibration c={calib} />
    </>
  )
}


// Has the tested (statistical) half of this forecast beaten NIFTY on unseen dates? Plain words, with the numbers.
function EdgeNote({ e, prior }) {
  const band = `${pct(e.band[0])}–${pct(e.band[1])}`
  const record = `When the statistical model said ${band}, the stock beat NIFTY ${pct(e.observed)} of the time on dates it never saw (${e.n.toLocaleString('en-IN')} forecasts, 95% interval ${pct(e.interval[0])}–${pct(e.interval[1])}).`
  return e.edge === 'up'
    ? <div className="edge-note edge-up"><Icon name="checkCircle" /><div><b>Tested edge</b><span>{record} The statistical model says {pct(prior)} here, so the paper portfolio may bet on it.</span></div></div>
    : <div className="edge-note"><Icon name="scale" /><div><b>No tested edge: read this as a coin flip</b><span>{record} Satya will not bet on it.</span></div></div>
}

