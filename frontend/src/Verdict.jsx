import { Calibration } from './charts'
import { Icon } from './icons'
import { inr, pct, signed } from './lib'
import { AlertButton, Cite, Gauge, STATUS, Spark, useCountUp } from './ui'

// Plain-word status for each metric, so colour is never the only signal.
export const level = {
  ret: (x) => (x >= 0 ? ['Up', 'ok'] : ['Down', 'bad']),
  vol: (x) => (x < 0.25 ? ['Low', 'ok'] : x < 0.4 ? ['Medium', 'warn'] : ['High', 'bad']),
  beta: (x) => (x < 0.9 ? ['Defensive', 'ok'] : x <= 1.2 ? ['Market-like', 'info'] : ['Aggressive', 'warn']),
  dd: (x) => (x > -0.1 ? ['Mild', 'ok'] : x > -0.2 ? ['Moderate', 'warn'] : ['Deep', 'bad']),
}

export function Verdict({ res, onOpen, calib }) {
  const f = res.forecast, p = res.price
  const shown = useCountUp(f.probability)
  const worst = res.rejected.find((r) => ['QUARANTINED', 'COORDINATED'].includes(r.status)) || res.rejected[0]
  const rows = [
    ['1-month return', signed(p.r1m), level.ret(p.r1m)],
    ['3-month return', signed(p.r3m), level.ret(p.r3m)],
    p.idx_r3m != null && ['3-month vs NIFTY 50', signed(p.r3m - p.idx_r3m), level.ret(p.r3m - p.idx_r3m)],
    ['Volatility (yearly)', pct(p.vol), level.vol(p.vol)],
    p.beta != null && ['Beta to NIFTY', p.beta.toFixed(2), level.beta(p.beta)],
    ['Max drawdown', pct(p.mdd, 1), level.dd(p.mdd)],
  ].filter(Boolean)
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
      {f.range && (
        <p className="range small"><b>Likely range {pct(f.range.low)}–{pct(f.range.high)}</b>
          <span className="muted"> · from {f.range.based_on.toLocaleString('en-IN')} similar past forecasts</span>
          <span className="sr-only">. {f.range.how}</span></p>
      )}
      {f.tested_edge && <EdgeNote e={f.tested_edge} prior={f.statistical_prior} />}
      {f.scenarios && (
        <div className="scenarios" role="group" aria-label={`Scenarios over ${f.scenarios.horizon} versus ${f.scenarios.vs}`}>
          {f.scenarios.cases.map((c) => (
            <div key={c.name} className={'scenario ' + (c.excess_return > 0.001 ? 'up' : c.excess_return < -0.001 ? 'down' : '')}>
              <span>{c.name}</span>
              <b>{signed(c.excess_return)}</b>
              <small>{c.on_1_lakh >= 0 ? '+' : '−'}{inr(Math.abs(c.on_1_lakh))} on ₹1 lakh</small>
              <small className="muted">{c.odds}</small>
            </div>
          ))}
          <p className="muted small scen-note">vs NIFTY 50 over 4 weeks. {f.scenarios.assumption}</p>
        </div>
      )}

      {worst && (
        <AlertButton id={worst.id} onOpen={onOpen}>
          <Icon name={STATUS[worst.status]?.icon || 'shieldX'} className="bad" />
          <span className="alert-text">{(STATUS[worst.status]?.label || worst.status)} · {worst.id}: {worst.reason}</span>
        </AlertButton>
      )}

      <table className="metrics">
        <caption className="sr-only">Key numbers for {res.meta.name}</caption>
        <tbody>
          <tr><th scope="row">Last price</th><td>₹{p.last.toLocaleString('en-IN')}</td><td className="muted small">{p.last_date}</td></tr>
          {rows.map(([label, value, [word, t]]) => (
            <tr key={label}><th scope="row">{label}</th><td>{value}</td><td className={'status ' + t}><span className={'dot ' + t} aria-hidden="true" />{word}</td></tr>
          ))}
        </tbody>
      </table>

      <div className="inset small">
        <div className="muted">Judge {pct(f.llm_probability)} · Statistical prior {pct(f.statistical_prior)} · {f.blend}</div>
        {res.consistency_check && <div className="warn-text"><Icon name="shieldCheck" />Consistency check: {res.consistency_check}</div>}
        <details>
          <summary>How the statistical prior was built</summary>
          <ul>{f.prior_components.map((c) => <li key={c.factor} {...(c.evidence_id ? { tabIndex: -1 } : {})}>{c.factor}: {c.value} → {typeof c.effect === 'number' ? signed(c.effect) : c.effect} {c.evidence_id && <Cite id={c.evidence_id} onOpen={onOpen} />}</li>)}</ul>
        </details>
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

