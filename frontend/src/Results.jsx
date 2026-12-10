import { Icon } from './icons'
import { safeHref } from './lib'
import { Rejected } from './panels'
import { Claim, Fold } from './ui'

// The body of a finished run: thesis, debate, citation check, what was blocked, and the evidence list.
// Long sections fold on phones so the verdict and the blocked items are reached quickly.
export function Results({ res, onOpen: open, openId }) {
  return (
    <>
      <section className="card">
        <h3>Judge's thesis</h3>
        <p>{res.thesis}</p>
        {res.key_drivers.length > 0 && <ul className="claims">{res.key_drivers.map((c, i) => <Claim key={i} c={c} onOpen={open} />)}</ul>}
        {res.what_would_change_my_mind?.length > 0 && (
          <><h4>What would change this view</h4><ul>{res.what_would_change_my_mind.map((w) => <li key={w}>{w}</li>)}</ul></>
        )}
      </section>

      <Fold title="Bull, Bear & Skeptic debate" bare>
      <section className="debate">
        {['bull', 'bear', 'skeptic'].map((r) => (
          <div key={r} className={'card agent ' + r}>
            <h3><Icon name={r === 'bull' ? 'trendUp' : r === 'bear' ? 'trendDown' : 'scale'} />{r === 'bull' ? 'Bull' : r === 'bear' ? 'Bear' : 'Skeptic'}</h3>
            {res.debate[r].error && <div className="err small">{res.debate[r].error}</div>}
            <ul className="claims">{res.debate[r].arguments.map((c, i) => <Claim key={i} c={c} onOpen={open} />)}</ul>
            {res.debate[r].arguments.length === 0 && <p className="muted small">No verified arguments.</p>}
          </div>
        ))}
      </section>
      </Fold>

      <Fold title="Citation check" badge={`${res.citations.verified}/${res.citations.claims_checked} verified`}>
        <div className="kpis">
          <div><span>Claims checked</span><b>{res.citations.claims_checked}</b></div>
          <div><span>Verified against source</span><b className="pos">{res.citations.verified}</b></div>
          <div><span>Dropped as hallucination</span><b className={res.citations.dropped_as_hallucination.length ? 'neg' : ''}>{res.citations.dropped_as_hallucination.length}</b></div>
        </div>
        {res.citations.dropped_as_hallucination.length > 0 && (
          <ul className="dropped">{res.citations.dropped_as_hallucination.map((d, i) => <li key={i}><b>{d.agent}</b>: “{d.claim}”, <span className="neg">{d.why}</span></li>)}</ul>
        )}
      </Fold>

      <Rejected items={res.rejected} />

      <Fold title="Evidence used" badge={res.evidence.length}>
        <ul className="evidence">
          {res.evidence.map((e) => (
            <li key={e.id} id={'ev-' + e.id} tabIndex={-1} className={openId === e.id ? 'hl' : ''}>
              <div className="row between"><b>{e.id} · {e.source}</b><span className={'tier t' + e.tier}>Tier {e.tier}</span></div>
              <div>{e.text}</div>
              <div className="muted small">{e.kind}{e.flags?.length ? ' · ' + e.flags.join(' · ') : ''}{safeHref(e.url) && <> · <a href={safeHref(e.url)} target="_blank" rel="noopener noreferrer">Open source<Icon name="external" size={13} /><span className="sr-only"> for {e.id} (opens in a new tab)</span></a></>}</div>
            </li>
          ))}
        </ul>
      </Fold>
    </>
  )
}
