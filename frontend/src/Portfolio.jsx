import { Curves } from './charts'
import { Icon } from './icons'
import { inr, pct, signed } from './lib'
import { Fold } from './ui'

export function Portfolio({ p, onReset }) {
  if (!p) return null
  const r = p.risk
  if (p.empty) return <EmptyPortfolio p={p} onReset={onReset} />
  return (
    <Fold title={`Paper portfolio · ${inr(p.capital_inr)} virtual capital`}
      badge={`${p.positions.filter((x) => x.weight > 0).length} held · ${pct(p.invested)} invested`}>
      <div className="kpis">
        <div><span>Invested</span><b>{pct(p.invested, 1)}</b></div>
        <div><span>Cash</span><b>{pct(p.cash, 1)}</b></div>
        <div><span>Hist. drawdown</span><b>{pct(p.historical_drawdown, 1)}</b></div>
        <div><span>Limits</span><b className="small">≤{pct(p.limits.max_position)} stock · ≤{pct(p.limits.max_sector)} sector · ≤{pct(p.limits.max_drawdown)} DD · ≤{pct(p.limits.target_vol)} vol · bet only above {pct(p.limits.min_prob)} with a tested edge</b></div>
      </div>
      {r && r.days > 0 && <RiskKpis r={r} />}
      <Positions rows={p.positions} />
      {p.ledger && <Ledger l={p.ledger} onReset={onReset} />}
      {p.notes.length > 0 && <ul className="notes">{p.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      {r?.replay && (
        <>
          <h4>These weights vs NIFTY 50</h4>
          <Curves label="Hindsight replay of today's weights" dates={r.replay.dates} drawdown={r.replay.drawdown} series={[
            { name: 'Portfolio', values: r.replay.portfolio, cls: 'c-port' },
            ...(r.replay.nifty ? [{ name: 'NIFTY 50', values: r.replay.nifty, cls: 'c-nifty' }] : []),
          ]} />
          <p className="muted small">{r.replay.note} The held-out test of the strategy is under “Track record”.</p>
        </>
      )}
      <h4>Stress tests</h4>
      <StressTests rows={p.stress_tests} />
    </Fold>
  )
}

// Nothing analysed in this browser yet; earlier paper trades stay visible until reset.
function EmptyPortfolio({ p, onReset }) {
  return (
    <section className="card">
      <h3>Paper portfolio</h3><p className="muted">{p.message}</p>
      {p.ledger?.trades.length > 0 && <Ledger l={p.ledger} onReset={onReset} />}
    </section>
  )
}

function RiskKpis({ r }) {
  return (
    <div className="kpis risk-kpis">
      <div title="Annualised, from the covariance of daily returns"><span>Volatility</span><b>{pct(r.volatility, 1)}</b></div>
      <div title={`Historical simulation over ${r.days} days`}><span>1-day VaR {pct(r.var_level)}</span><b>{inr(r.var_1d_inr)}</b></div>
      <div title="Average loss on the worst 5% of days"><span>Expected shortfall</span><b>{inr(r.es_1d_inr)}</b></div>
      <div title="Sum of stand-alone volatilities ÷ portfolio volatility; higher means more diversified"><span>Diversification</span><b>{r.diversification ? `${r.diversification}×` : '–'}</b></div>
    </div>
  )
}

function Positions({ rows }) {
  return (
    <table>
      <caption className="sr-only">Paper portfolio positions</caption>
      <thead><tr><th scope="col">Stock</th><th scope="col">Sector</th><th scope="col">P(beat)</th><th scope="col">Weight</th><th scope="col">Risk share</th><th scope="col">Amount</th><th scope="col">Stop-loss</th><th scope="col">Note</th></tr></thead>
      <tbody>
        {rows.map((x) => (
          <tr key={x.ticker}>
            <td>{x.ticker}</td><td>{x.sector}</td><td>{pct(x.prob)}</td><td>{pct(x.weight, 1)}</td>
            <td title={x.avg_corr != null ? `Average correlation with the others: ${x.avg_corr}` : undefined}>{x.weight > 0 ? pct(x.risk_share) : '–'}</td>
            <td>{x.amount_inr ? inr(x.amount_inr) : '–'}</td><td>{x.stop_loss ? inr(x.stop_loss) : '–'}</td>
            <td className="muted small">{x.why_not ? `Not held: ${x.why_not}` : 'Held (paper)'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function StressTests({ rows }) {
  return (
    <table>
      <caption className="sr-only">Stress test results</caption>
      <thead><tr><th scope="col">Scenario</th><th scope="col">How</th><th scope="col">Impact</th><th scope="col">Within limit?</th></tr></thead>
      <tbody>
        {rows.map((s) => (
          <tr key={s.scenario}>
            <td>{s.scenario}</td><td className="muted small">{s.description}</td>
            <td className={s.portfolio_impact < 0 ? 'neg' : ''}>{signed(s.portfolio_impact)} ({inr(s.impact_inr)})</td>
            <td className={s.within_budget ? 'pos' : 'neg'}><Icon name={s.within_budget ? 'checkCircle' : 'xCircle'} />{s.within_budget ? 'Within limit' : 'Breach'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// Every paper trade the desk has made in this browser, newest first, with the running result.
export function Ledger({ l, onReset }) {
  const trades = [...l.trades].reverse()
  return (
    <>
      <h4>Paper trades</h4>
      <div className="kpis">
        <div><span>Book value</span><b>{inr(l.value_inr)}</b></div>
        <div><span>Profit / loss</span><b className={l.pnl_inr < 0 ? 'neg' : l.pnl_inr > 0 ? 'pos' : ''}>{l.pnl_inr < 0 ? '−' : '+'}{inr(Math.abs(l.pnl_inr))} ({signed(l.return)})</b></div>
        <div><span>Realised</span><b>{inr(Math.round(l.realised))}</b></div>
        <div><span>Costs paid</span><b>{inr(Math.round(l.costs))}</b></div>
      </div>
      <p className="muted small" aria-live="polite">
        {l.last_trades.length ? `This rebalance: ${l.last_trades.length} trade${l.last_trades.length > 1 ? 's' : ''}.` : 'No trades this rebalance: the book already matches the targets.'}
        {' '}Fills at the latest close, 0.1% cost per trade; changes under ₹5,000 are skipped.
      </p>
      {trades.length > 0 && (
        <table>
          <caption className="sr-only">Paper trade ledger, newest first</caption>
          <thead><tr><th scope="col">When</th><th scope="col">Stock</th><th scope="col">Side</th><th scope="col">Qty</th><th scope="col">Price</th><th scope="col">Value</th><th scope="col">Why</th></tr></thead>
          <tbody>
            {trades.slice(0, 20).map((t, i) => (
              <tr key={trades.length - i}>
                <td>{t.at.slice(0, 16).replace('T', ' ')}</td><td>{t.ticker}</td>
                <td className={t.side === 'BUY' ? 'pos' : 'neg'}>{t.side}</td><td>{t.qty}</td>
                <td>{inr(t.price)}</td><td>{inr(t.value_inr)}</td><td className="muted small">{t.why}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {onReset && <button type="button" className="ghost" onClick={onReset}>Reset paper trades</button>}
    </>
  )
}
