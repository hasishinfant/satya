import { pct, signed } from './lib'

// Track record of the statistical half of the forecast, from the held-out backtest.
// Growth of ₹1 for each series, with the first series' drawdown shaded underneath.
export function Curves({ dates, series, drawdown, label }) {
  const W = 320, H = 120, D = 34, pad = 4
  const all = series.flatMap((s) => s.values)
  const lo = Math.min(...all, 1), hi = Math.max(...all, 1)
  const x = (i) => pad + (i / Math.max(dates.length - 1, 1)) * (W - 2 * pad)
  const y = (v) => pad + (1 - (v - lo) / (hi - lo || 1)) * (H - 2 * pad)
  const ddMin = Math.min(...drawdown, -0.01)
  const yd = (v) => H + 6 + (v / ddMin) * D
  const path = (vals, f) => vals.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${f(v).toFixed(1)}`).join('')
  const last = (s) => s.values[s.values.length - 1] - 1
  return (
    <figure className="curves">
      <svg viewBox={`0 0 ${W} ${H + D + 10}`} preserveAspectRatio="none" role="img"
        aria-label={`${label}: ${series.map((s) => `${s.name} ${signed(last(s))}`).join(', ')}; worst drawdown ${pct(ddMin, 1)}`}>
        <line x1={pad} x2={W - pad} y1={y(1)} y2={y(1)} className="curves-base" />
        {series.map((s) => <path key={s.name} d={path(s.values, y)} className={'curves-line ' + s.cls} />)}
        <path d={`${path(drawdown, yd)}L${x(drawdown.length - 1)},${H + 6}L${x(0)},${H + 6}Z`} className="curves-dd" />
      </svg>
      <figcaption className="curves-legend">
        {series.map((s) => <span key={s.name}><i className={'sw ' + s.cls} />{s.name} <b>{signed(last(s))}</b></span>)}
        <span><i className="sw c-dd" />drawdown <b>{pct(ddMin, 1)}</b></span>
        <span className="muted">{dates[0]} → {dates[dates.length - 1]}</span>
      </figcaption>
    </figure>
  )
}

export function Calibration({ c }) {
  if (!c) return null
  const better = c.brier < c.brier_always_50 && c.brier_gain_95ci[0] > 0
  const st = c.strategy
  const S = 150, pad = 18, lo = 0.3, hi = 0.75
  const xy = (v) => pad + ((v - lo) / (hi - lo)) * (S - 2 * pad)
  return (
    <details className="inset calib">
      <summary>Track record: {better ? 'slightly better than a coin flip' : 'about as good as a coin flip'}</summary>
      <div className="calib-body">
        <svg viewBox={`0 0 ${S} ${S}`} className="calib-chart" role="img"
          aria-label={`Calibration on held-out data: ${c.bins.map((b) => `predicted ${pct(b.predicted)}, happened ${pct(b.observed)} (${b.n} forecasts)`).join('; ')}`}>
          <rect x={pad} y={pad} width={S - 2 * pad} height={S - 2 * pad} className="calib-frame" />
          <line x1={xy(lo)} y1={S - xy(lo)} x2={xy(hi)} y2={S - xy(hi)} className="calib-diag" />
          {c.bins.map((b) => <circle key={b.range} cx={xy(b.predicted)} cy={S - xy(b.observed)} r={2.5 + Math.sqrt(b.n) / 4} className="calib-dot" />)}
          <text x={S / 2} y={S - 3} className="calib-axis" textAnchor="middle">predicted</text>
          <text x={6} y={S / 2} className="calib-axis" textAnchor="middle" transform={`rotate(-90 6 ${S / 2})`}>happened</text>
        </svg>
        <div className="small">
          <p>Backtest of the <b>statistical half</b> on {c.forecasts.toLocaleString('en-IN')} past forecasts ({c.period[0]} to {c.period[1]}) that were <b>not</b> used to build it.</p>
          <p>Brier score <b>{c.brier.toFixed(4)}</b> vs <b>{c.brier_always_50.toFixed(4)}</b> for always saying 50% (lower is better). Right {pct(c.hit_rate_when_leaning)} of the time when it leans.</p>
          <p className="muted">The edge is small: short-term stock moves are mostly noise, so Satya stays close to 50% unless evidence says otherwise. The AI Judge half can't be backtested fairly (it knows the future).</p>
        </div>
      </div>
      {st && (
        <div className="calib-strategy">
          <h4>Paper strategy on the same held-out weeks</h4>
          <p className="small">{st.rule}. Held {st.avg_names_held} names on average over {st.weeks} weeks.</p>
          <Curves label="Held-out paper strategy" dates={st.curve.dates} drawdown={st.curve.drawdown} series={[
            { name: 'Satya picks', values: st.curve.strategy, cls: 'c-port' },
            { name: 'All 50 equal', values: st.curve.universe, cls: 'c-univ' },
            { name: 'NIFTY 50', values: st.curve.nifty, cls: 'c-nifty' },
          ]} />
          <p className="small">Selection edge vs holding all 50 equally: <b>{signed(st.weekly_excess_vs_universe, 2)}</b> a week
            (95% range {signed(st.weekly_excess_95ci[0], 2)} to {signed(st.weekly_excess_95ci[1], 2)}): {st.weekly_excess_95ci[0] > 0 ? 'a real edge.' : 'not distinguishable from zero.'}</p>
          <p className="muted small">{st.caveat}</p>
        </div>
      )}
    </details>
  )
}
