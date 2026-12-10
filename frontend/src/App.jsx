import { useEffect, useRef, useState } from 'react'

const API = import.meta.env.VITE_API_URL || ''
const pct = (x, d = 0) => (x == null ? '–' : `${(x * 100).toFixed(d)}%`)
const signed = (x) => `${x >= 0 ? '+' : ''}${(x * 100).toFixed(1)}%`
const inr = (x) => '₹' + Math.round(x).toLocaleString('en-IN')

async function api(path, opts = {}) {
  const r = await fetch(API + path, {
    headers: opts.body && !(opts.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {},
    ...opts,
  })
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(j.detail || `Request failed (${r.status})`)
  return j
}

const STATUS = {
  QUARANTINED: { cls: 'red', label: 'Quarantined', icon: '⛔' },
  UNVERIFIED: { cls: 'amber', label: 'Unverified', icon: '⚠️' },
  HYPE: { cls: 'amber', label: 'Hype', icon: '📣' },
  COORDINATED: { cls: 'red', label: 'Coordinated', icon: '🕸️' },
}

function Spark({ series }) {
  if (!series?.length) return null
  const w = 220, h = 48, min = Math.min(...series), max = Math.max(...series)
  const pts = series.map((v, i) => `${(i / (series.length - 1)) * w},${h - ((v - min) / (max - min || 1)) * h}`).join(' ')
  const up = series[series.length - 1] >= series[0]
  return (
    <svg width={w} height={h} className="spark" aria-label="6-month price chart">
      <polyline points={pts} fill="none" stroke={up ? 'var(--green)' : 'var(--red)'} strokeWidth="1.6" />
    </svg>
  )
}

function Gauge({ p }) {
  return (
    <div className="gauge">
      <div className="gauge-track">
        <div className="gauge-mid" />
        <div className="gauge-fill" style={{ width: pct(p) }} />
        <div className="gauge-dot" style={{ left: pct(p) }} />
      </div>
      <div className="gauge-labels"><span>Lags NIFTY</span><span>50/50</span><span>Beats NIFTY</span></div>
    </div>
  )
}

function Cite({ id, onOpen }) {
  return <button className="cite" onClick={() => onOpen(id)} title="Open source passage">{id}</button>
}

function Claim({ c, onOpen }) {
  return (
    <li className="claim">
      <span>{c.claim}</span> <Cite id={c.evidence_id} onOpen={onOpen} />
      <div className="quote">“{c.quote}” <span className="muted">· {c.source} · T{c.tier}{c.match !== 'exact' ? ' · near-exact' : ''}</span></div>
    </li>
  )
}

function Explainer({ ex }) {
  const [lang, setLang] = useState('en')
  const [speaking, setSpeaking] = useState(false)
  const text = lang === 'en' ? ex.summary_en : ex.summary_hi
  const speak = () => {
    const s = window.speechSynthesis
    if (!s) return
    if (speaking) { s.cancel(); setSpeaking(false); return }
    const u = new SpeechSynthesisUtterance(text)
    u.lang = lang === 'en' ? 'en-IN' : 'hi-IN'
    u.rate = 0.95
    u.onend = () => setSpeaking(false)
    s.cancel(); s.speak(u); setSpeaking(true)
  }
  return (
    <section className="card explain">
      <div className="card-head">
        <h3>In plain words</h3>
        <div className="row gap">
          <div className="tabs">
            <button className={lang === 'en' ? 'on' : ''} onClick={() => setLang('en')}>English</button>
            <button className={lang === 'hi' ? 'on' : ''} onClick={() => setLang('hi')}>हिंदी</button>
          </div>
          <button className="ghost" onClick={speak}>{speaking ? '■ Stop' : '🔊 Listen'}</button>
        </div>
      </div>
      <p className="lead">{text}</p>
      {ex.jargon?.length > 0 && (
        <dl className="jargon">
          {ex.jargon.map((j) => (<div key={j.term}><dt>{j.term}</dt><dd>{j.meaning}</dd></div>))}
        </dl>
      )}
    </section>
  )
}

function FeedPanel({ ticker, onChange, feed }) {
  const [f, setF] = useState({ title: '', body: '', source: '', url: '', scope: 'stock' })
  const [samples, setSamples] = useState([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const fileRef = useRef()
  useEffect(() => { api('/api/samples').then((d) => setSamples(d.samples)).catch(() => {}) }, [])

  const add = async (item) => {
    setBusy(true); setErr('')
    try { await api('/api/feed', { method: 'POST', body: JSON.stringify(item) }); await onChange() }
    catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  const submit = (e) => {
    e.preventDefault()
    if (!f.title.trim()) return setErr('Add a headline')
    add({ title: f.title, body: f.body, source: f.source, url: f.url, ticker: f.scope === 'market' ? 'MARKET' : ticker })
    setF({ ...f, title: '', body: '', url: '' })
  }
  const upload = async (e) => {
    const file = e.target.files[0]
    if (!file) return
    const fd = new FormData()
    fd.append('file', file); fd.append('ticker', f.scope === 'market' ? 'MARKET' : ticker); fd.append('source', f.source || 'Uploaded document')
    setBusy(true); setErr('')
    try { await api('/api/feed/upload', { method: 'POST', body: fd }); await onChange() }
    catch (er) { setErr(er.message) } finally { setBusy(false); fileRef.current.value = '' }
  }
  return (
    <section className="card feed">
      <h3>News feed <span className="muted small">judges: add anything, then re-run</span></h3>
      <form onSubmit={submit} className="stack">
        <input placeholder="Headline" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        <textarea rows={3} placeholder="Body / article text (optional)" value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} />
        <div className="row gap">
          <input placeholder="Source (e.g. RBI, Reuters, Twitter)" value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} />
          <input placeholder="URL (optional)" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
        </div>
        <div className="row gap between">
          <div className="tabs">
            <button type="button" className={f.scope === 'stock' ? 'on' : ''} onClick={() => setF({ ...f, scope: 'stock' })}>{ticker || 'This stock'}</button>
            <button type="button" className={f.scope === 'market' ? 'on' : ''} onClick={() => setF({ ...f, scope: 'market' })}>Whole market</button>
          </div>
          <div className="row gap">
            <label className="ghost file">📄 Upload<input ref={fileRef} type="file" accept=".pdf,.txt,.html,.htm,.md" onChange={upload} hidden /></label>
            <button disabled={busy}>Add to feed</button>
          </div>
        </div>
      </form>
      {err && <div className="err">{err}</div>}
      <div className="samples">
        <span className="muted small">Market Shock test items:</span>
        {samples.map((s) => (
          <button key={s.label} className="chip" disabled={busy}
            onClick={() => add({ ...s, ticker: s.ticker || ticker })}>{s.label}</button>
        ))}
      </div>
      {feed.length > 0 && (
        <>
          <ul className="feed-list">
            {feed.slice().reverse().map((x) => (
              <li key={x.id}><b>{x.id}</b> {x.title} <span className="muted">· {x.source || 'no source'} · {x.ticker}</span></li>
            ))}
          </ul>
          <button className="link" onClick={async () => { await api('/api/feed', { method: 'DELETE' }); onChange() }}>Clear feed</button>
        </>
      )}
    </section>
  )
}

function Rejected({ items }) {
  return (
    <section className="card">
      <h3>Gatekeeper · kept out of the analysis <span className="badge">{items.length}</span></h3>
      {items.length === 0 && <p className="muted">Nothing suspicious in this run. Every item passed the injection, hype and verification checks.</p>}
      <ul className="rejected">
        {items.map((r) => {
          const s = STATUS[r.status] || { cls: 'amber', label: r.status, icon: '!' }
          return (
            <li key={r.id} className={s.cls}>
              <div className="row between"><b>{s.icon} {s.label} · {r.id}</b><span className="muted small">{r.source} · tier {r.tier}</span></div>
              <div className="rej-text">{r.text.slice(0, 220)}{r.text.length > 220 ? '…' : ''}</div>
              <div className="why">{r.reason}</div>
              {r.corroboration && (
                <div className="muted small">Verification search: “{r.corroboration.query}” → {r.corroboration.independent_sources} independent source(s). {r.corroboration.rule}</div>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function Portfolio({ p }) {
  if (!p) return null
  if (p.empty) return <section className="card"><h3>Paper portfolio</h3><p className="muted">{p.message}</p></section>
  return (
    <section className="card">
      <h3>Paper portfolio · {inr(p.capital_inr)} virtual capital</h3>
      <div className="kpis">
        <div><span>Invested</span><b>{pct(p.invested, 1)}</b></div>
        <div><span>Cash</span><b>{pct(p.cash, 1)}</b></div>
        <div><span>Hist. drawdown</span><b>{pct(p.historical_drawdown, 1)}</b></div>
        <div><span>Limits</span><b className="small">≤{pct(p.limits.max_position)} stock · ≤{pct(p.limits.max_sector)} sector · ≤{pct(p.limits.max_drawdown)} DD</b></div>
      </div>
      <table>
        <thead><tr><th>Stock</th><th>Sector</th><th>P(beat)</th><th>Weight</th><th>Amount</th><th>Stop-loss</th><th>Note</th></tr></thead>
        <tbody>
          {p.positions.map((x) => (
            <tr key={x.ticker}>
              <td>{x.ticker}</td><td>{x.sector}</td><td>{pct(x.prob)}</td><td>{pct(x.weight, 1)}</td>
              <td>{x.amount_inr ? inr(x.amount_inr) : '–'}</td><td>{x.stop_loss ? inr(x.stop_loss) : '–'}</td>
              <td className="muted small">{x.why_not ? `Not held: ${x.why_not}` : 'Held (paper)'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {p.notes.length > 0 && <ul className="notes">{p.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      <h4>Stress tests</h4>
      <table>
        <thead><tr><th>Scenario</th><th>How</th><th>Impact</th><th></th></tr></thead>
        <tbody>
          {p.stress_tests.map((s) => (
            <tr key={s.scenario}>
              <td>{s.scenario}</td><td className="muted small">{s.description}</td>
              <td className={s.portfolio_impact < 0 ? 'neg' : ''}>{signed(s.portfolio_impact)} ({inr(s.impact_inr)})</td>
              <td>{s.within_budget ? '✅ within limit' : '❌ breach'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

export default function App() {
  const [universe, setUniverse] = useState([])
  const [ticker, setTicker] = useState('RELIANCE.NS')
  const [input, setInput] = useState('RELIANCE.NS')
  const [res, setRes] = useState(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const [feed, setFeed] = useState([])
  const [port, setPort] = useState(null)
  const [health, setHealth] = useState(null)
  const [openId, setOpenId] = useState(null)

  const loadFeed = async () => setFeed((await api('/api/feed')).items)
  const loadPort = async () => setPort(await api('/api/portfolio'))
  useEffect(() => {
    api('/api/universe').then((d) => setUniverse(d.tickers)).catch(() => {})
    api('/api/health').then(setHealth).catch(() => setHealth({ ok: false }))
    loadFeed(); loadPort()
    const t = new URLSearchParams(window.location.search).get('t')
    if (t) { setInput(t); run(t) }
  }, [])

  const run = async (t = input) => {
    const tk = t.trim().toUpperCase()
    if (!tk) return
    setLoading(true); setErr(''); setTicker(tk.includes('.') ? tk : tk + '.NS')
    try {
      const d = await api('/api/analyze', { method: 'POST', body: JSON.stringify({ ticker: tk }) })
      setRes(d); setTicker(d.ticker); setInput(d.ticker); loadPort()
    } catch (e) { setErr(e.message) } finally { setLoading(false) }
  }

  const open = (id) => {
    setOpenId(id)
    setTimeout(() => document.getElementById('ev-' + id)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50)
  }
  const f = res?.forecast

  return (
    <div className="app">
      <header>
        <div className="brand"><span className="logo">〰</span> promptwaves <span className="muted">research desk</span></div>
        <div className="row gap small">
          {health && <span className={'pill ' + (health.llm === 'groq' ? 'ok' : 'warn')}>{health.llm === 'groq' ? 'LLM agents: Groq' : 'Offline mode'}</span>}
          <span className="pill">Paper trading only</span>
        </div>
      </header>
      <div className="disclaimer">⚠️ Educational research, not investment advice. Probabilities are not promises. No real trades are placed.</div>

      <main>
        <aside>
          <section className="card">
            <h3>Analyse a stock</h3>
            <form className="row gap" onSubmit={(e) => { e.preventDefault(); run() }}>
              <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="NSE symbol e.g. TCS" />
              <button disabled={loading}>{loading ? 'Running…' : res && res.ticker === ticker ? 'Re-run' : 'Analyse'}</button>
            </form>
            <div className="chips">
              {universe.map((t) => <button key={t} className="chip" disabled={loading} onClick={() => { setInput(t); run(t) }}>{t.replace('.NS', '')}</button>)}
            </div>
            {err && <div className="err">{err}</div>}
          </section>
          <FeedPanel ticker={ticker} feed={feed} onChange={loadFeed} />
          <section className="card how">
            <h3>How the desk works</h3>
            <ol>
              <li><b>Researcher</b> pulls live NSE prices, fundamentals, quarterly results and news.</li>
              <li><b>Gatekeeper</b> (code, not AI) quarantines hidden instructions, flags hype and blocks unverified claims.</li>
              <li><b>Bull, Bear & Skeptic</b> agents debate using only accepted evidence.</li>
              <li><b>Citation checker</b> deletes any claim whose quote isn't in its source.</li>
              <li><b>Judge</b> commits to a probability, blended with a statistical prior.</li>
              <li><b>Risk manager</b> sizes a paper portfolio within hard limits and stress-tests it.</li>
            </ol>
          </section>
        </aside>

        <div className="content">
          {!res && !loading && (
            <section className="card hero">
              <h1>Signal in the noise.</h1>
              <p>Pick a stock. Five AI agents research it, argue about it, cite every claim and ignore rumours. Then they explain the result in plain words.</p>
              <button onClick={() => run()}>Analyse {input}</button>
            </section>
          )}
          {loading && <section className="card hero"><div className="spinner" /> <p>Researching {input}: fetching data, screening sources, running the debate…</p></section>}

          {res && !loading && (
            <>
              {res.change && <section className="card change"><h3>🔄 What changed since run #{res.run_number - 1}</h3><p>{res.change}</p></section>}

              <section className="card forecast">
                <div className="row between wrap">
                  <div>
                    <div className="muted small">{res.meta.sector} · {res.meta.industry}</div>
                    <h2>{res.meta.name} <span className="muted">{res.ticker}</span></h2>
                    <div className="row gap small">
                      <b>₹{res.price.last.toLocaleString('en-IN')}</b>
                      <span className={res.price.r1m >= 0 ? 'pos' : 'neg'}>1m {signed(res.price.r1m)}</span>
                      <span className={res.price.r3m >= 0 ? 'pos' : 'neg'}>3m {signed(res.price.r3m)}</span>
                      <span className="muted">NIFTY 3m {signed(res.price.idx_r3m)} · β {res.price.beta.toFixed(2)} · vol {pct(res.price.vol)}</span>
                    </div>
                  </div>
                  <Spark series={res.series} />
                </div>
                <div className="big-forecast">
                  <div className={'prob ' + f.direction}>{pct(f.probability)}</div>
                  <div>
                    <div className="statement">{f.statement}</div>
                    <div className="muted small">Direction: <b className={f.direction}>{f.direction}</b> · Judge {pct(f.llm_probability)} · Statistical prior {pct(f.statistical_prior)} · {f.blend}</div>
                  </div>
                </div>
                <Gauge p={f.probability} />
                {res.consistency_check && <div className="notes small">🛡️ Consistency check: {res.consistency_check}</div>}
                <details>
                  <summary>Statistical prior: how it was built</summary>
                  <ul>{f.prior_components.map((c) => <li key={c.factor}>{c.factor}: {c.value} → {typeof c.effect === 'number' ? signed(c.effect) : c.effect} {c.evidence_id && <Cite id={c.evidence_id} onOpen={open} />}</li>)}</ul>
                </details>
              </section>

              <Explainer ex={res.explanation} />

              <section className="card">
                <h3>Judge's thesis</h3>
                <p>{res.thesis}</p>
                {res.key_drivers.length > 0 && <ul className="claims">{res.key_drivers.map((c, i) => <Claim key={i} c={c} onOpen={open} />)}</ul>}
                {res.what_would_change_my_mind?.length > 0 && (
                  <><h4>What would change this view</h4><ul>{res.what_would_change_my_mind.map((w) => <li key={w}>{w}</li>)}</ul></>
                )}
              </section>

              <section className="debate">
                {['bull', 'bear', 'skeptic'].map((r) => (
                  <div key={r} className={'card agent ' + r}>
                    <h3>{r === 'bull' ? '🐂 Bull' : r === 'bear' ? '🐻 Bear' : '🔍 Skeptic'} {res.debate[r].model && <span className="muted small model">{res.debate[r].model}</span>}</h3>
                    {res.debate[r].error && <div className="err small">{res.debate[r].error}</div>}
                    <ul className="claims">{res.debate[r].arguments.map((c, i) => <Claim key={i} c={c} onOpen={open} />)}</ul>
                    {res.debate[r].arguments.length === 0 && <p className="muted small">No verified arguments.</p>}
                  </div>
                ))}
              </section>

              <section className="card">
                <h3>Citation check</h3>
                <div className="kpis">
                  <div><span>Claims checked</span><b>{res.citations.claims_checked}</b></div>
                  <div><span>Verified against source</span><b className="pos">{res.citations.verified}</b></div>
                  <div><span>Dropped as hallucination</span><b className={res.citations.dropped_as_hallucination.length ? 'neg' : ''}>{res.citations.dropped_as_hallucination.length}</b></div>
                </div>
                {res.citations.dropped_as_hallucination.length > 0 && (
                  <ul className="dropped">{res.citations.dropped_as_hallucination.map((d, i) => <li key={i}><b>{d.agent}</b>: “{d.claim}”, <span className="neg">{d.why}</span></li>)}</ul>
                )}
              </section>

              <Rejected items={res.rejected} />

              <section className="card">
                <h3>Evidence used <span className="badge">{res.evidence.length}</span></h3>
                <ul className="evidence">
                  {res.evidence.map((e) => (
                    <li key={e.id} id={'ev-' + e.id} className={openId === e.id ? 'hl' : ''}>
                      <div className="row between"><b>{e.id} · {e.source}</b><span className={'tier t' + e.tier}>Tier {e.tier}</span></div>
                      <div>{e.text}</div>
                      <div className="muted small">{e.kind}{e.flags?.length ? ' · ' + e.flags.join(' · ') : ''}{e.url && <> · <a href={e.url} target="_blank" rel="noreferrer">open source ↗</a></>}</div>
                    </li>
                  ))}
                </ul>
              </section>
            </>
          )}

          <Portfolio p={port} />

          {res && (
            <section className="card eng muted small">
              Run #{res.run_number} · {res.mode} {res.models && `· judge ${res.models.judge} · explainer ${res.models.explainer} · injection classifier ${res.models.injection_classifier}`} · {res.cost.llm_calls} LLM calls · {res.cost.tokens_in + res.cost.tokens_out} tokens · ~${res.cost.est_cost_usd} · {res.cost.total_seconds}s{res.cost.reused_debate && ' · no new evidence since last run, so the debate was reused (no extra LLM cost)'}
              {res.guardrails.rewrites.length > 0 && <> · guardrail rewrites: {res.guardrails.rewrites.join(', ')}</>}
            </section>
          )}
          <footer className="muted small">{res?.disclaimer || 'Educational research only, not investment advice. Paper trading only.'} Data: Yahoo Finance via yfinance, Google News RSS.</footer>
        </div>
      </main>
    </div>
  )
}
