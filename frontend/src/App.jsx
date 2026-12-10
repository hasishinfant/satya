import { useCallback, useEffect, useState } from 'react'

import EvidenceFlow from './EvidenceFlow'
import { analyzeShared, analyzeStream, api, store } from './lib'
import { Explainer, FeedPanel, Rejected } from './panels'
import { Portfolio } from './Portfolio'
import { Progress } from './Progress'
import { Results } from './Results'
import { Drawer, FocusCtx } from './ui'
import { Verdict } from './Verdict'

export default function App() {
  const [universe, setUniverse] = useState([])
  const [ticker, setTicker] = useState('RELIANCE.NS')
  const [input, setInput] = useState('RELIANCE.NS')
  const [res, setRes] = useState(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const [feed, setFeed] = useState(() => store.get('feed', []))
  const [port, setPort] = useState(null)
  const [calib, setCalib] = useState(null)
  const [stages, setStages] = useState({})
  const [focus, setFocus] = useState(null) // evidence ids lit up in the flow
  const [openId, setOpenId] = useState(null)

  const saveFeed = (items) => { setFeed(items); store.set('feed', items) }
  const addFeed = (item) => {
    const n = store.get('nextId', 1)  // never reused, so a re-run can tell new items from old ones
    store.set('nextId', n + 1)
    saveFeed([...store.get('feed', []), { ...item, id: `F${n}` }].slice(-50))
  }
  const loadPort = (positions = store.get('positions', {})) =>
    api('/api/portfolio', { method: 'POST', body: JSON.stringify({ positions: Object.values(positions) }) })
      .then(setPort).catch(() => {})
  useEffect(() => {
    api('/api/universe').then((d) => setUniverse(d.tickers)).catch(() => {})
    api('/api/calibration').then(setCalib).catch(() => {})
    loadPort()
    const t = new URLSearchParams(window.location.search).get('t')
    if (t) { setInput(t); run(t) }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once on page load, not on every render
  }, [])

  const run = async (t = input) => {
    const tk = t.trim().toUpperCase()
    if (!tk) return
    setLoading(true); setErr(''); setStages({}); setTicker(tk.includes('.') ? tk : tk + '.NS')
    try {
      const memos = store.get('memos', {})
      const full = tk.includes('.') ? tk : tk + '.NS'
      const feed = store.get('feed', [])
      const body = { ticker: tk, feed, memo: memos[full] || null }
      const onStage = (e) => setStages((s) => ({ ...s, [e.stage]: e }))
      const relevant = feed.some((x) => ['MARKET', '', full].includes(x.ticker))
      const d = !relevant && !body.memo ? await analyzeShared(full, onStage) : await analyzeStream(body, onStage)
      store.set('memos', { ...memos, [d.ticker]: d.memo })
      const positions = { ...store.get('positions', {}), [d.ticker]: d.position }
      store.set('positions', positions)
      setRes(d); setTicker(d.ticker); setInput(d.ticker); loadPort(positions)
    } catch (e) { setErr(e.message) } finally { setLoading(false) }
  }

  const open = (id) => {
    setOpenId(id)
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    setTimeout(() => {
      const el = document.getElementById('ev-' + id)
      const fold = el?.closest('details')
      if (fold) fold.open = true  // folded on phones: unfold before jumping to the item
      el?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'center' })
      el?.focus({ preventScroll: true })
    }, 50)
  }

  const [drawer, setDrawer] = useState(null) // 'feed' | 'how' | null
  const closeDrawer = useCallback(() => setDrawer(null), [])
  const picks = (
    <div className="chips" role="group" aria-label="Quick picks">
      {universe.map((t) => <button type="button" key={t} className="chip" disabled={loading} onClick={() => { setInput(t); run(t) }}>{t.replace('.NS', '')}</button>)}
    </div>
  )

  return (
    <FocusCtx.Provider value={setFocus}>
    <div className="app">
      <a className="skip" href="#results">Skip to results</a>
      <header className="topbar">
        <div className="brand"><span className="logo" aria-hidden="true" />Satya</div>
        <form className="search" role="search" onSubmit={(e) => { e.preventDefault(); run() }}>
          <label className="sr-only" htmlFor="ticker">NSE stock symbol</label>
          <svg className="search-icon" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="7" cy="7" r="4.5" fill="none" stroke="currentColor" strokeWidth="1.6" /><path d="M10.5 10.5L14 14" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
          <input id="ticker" list="universe" autoComplete="off" maxLength={24} value={input} onChange={(e) => setInput(e.target.value)} placeholder="Search NSE stock, e.g. TCS" />
          <datalist id="universe">{universe.map((t) => <option key={t} value={t} />)}</datalist>
          <button disabled={loading}>{loading ? 'Running…' : res && res.ticker === ticker ? 'Re-run' : 'Analyse'}</button>
        </form>
        <div className="pills">
          <button type="button" className="pill" onClick={() => setDrawer('feed')}>
            <span className={'pill-top ' + (feed.length ? 'warn' : 'muted')}><span className="dot" aria-hidden="true" />News feed</span>
            <span>{feed.length} item{feed.length === 1 ? '' : 's'} · add</span>
          </button>
          {res && (
            <div className="pill static">
              <span className="pill-top ok"><span className="dot" aria-hidden="true" />Last run</span>
              <span>#{res.run_number} · {new Date(res.run_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</span>
            </div>
          )}
          <button type="button" className="icon-btn" onClick={() => setDrawer('how')} aria-label="How Satya works">?</button>
        </div>
      </header>
      <div className="disclaimer" role="note">Educational research, not investment advice. Probabilities are not promises. No real trades are placed.</div>
      {err && <div className="err banner" role="alert">{err}</div>}

      <main className="layout">
        <div className="content" id="results" tabIndex={-1} aria-busy={loading} aria-live="polite">
          {!res && !loading && (
            <section className="glass panel hero">
              <h1>Signal in the noise.</h1>
              <p>Pick a stock. Five AI agents research it, argue about it, cite every claim and ignore rumours. Then they explain the result in plain words.</p>
              <button type="button" onClick={() => run()}>Analyse {input}</button>
              {picks}
            </section>
          )}
          {loading && <Progress ticker={input} stages={stages} />}
          {loading && stages.research?.evidence && <EvidenceFlow live={stages} />}

          {res && !loading && (
            <>
              {res.degraded && <div className="card busy" role="status">{res.degraded.message}</div>}
              {res.change && <section className="card change"><h3>What changed since run #{res.run_number - 1}</h3><p>{res.change}</p></section>}
              <EvidenceFlow res={res} onOpen={open} focus={focus} setFocus={setFocus} />
              <Explainer ex={res.explanation} />

              <Results res={res} onOpen={open} openId={openId} />
            </>
          )}

          <Portfolio p={port} />

          {res && (
            <section className="card eng muted small">
              Run #{res.run_number} · {res.cost.total_seconds}s · ~${res.cost.est_cost_usd}{res.cost.reused_debate && ' · nothing new since the last run, so the previous debate was reused'}
              {res.guardrails.rewrites.length > 0 && <> · guardrail rewrites: {res.guardrails.rewrites.join(', ')}</>}
            </section>
          )}
          <footer className="muted small">{res?.disclaimer || 'Educational research only, not investment advice. Paper trading only.'} Data: Yahoo Finance via yfinance, Google News RSS.</footer>
        </div>

        <aside className="verdict glass-strong panel" aria-label="Verdict">
          {res && !loading ? <Verdict res={res} onOpen={open} calib={calib} /> : (
            <div className="v-empty">
              <h2 className="v-title">{loading ? 'Working on it…' : 'No stock yet'}</h2>
              <p className="muted">{loading ? 'The verdict appears here when the run finishes.' : 'Search above or pick one to see the forecast, its reasons and the rumours Satya blocked.'}</p>
              {!loading && picks}
            </div>
          )}
        </aside>
      </main>

      <Drawer title="News feed" open={drawer === 'feed'} onClose={closeDrawer}>
        <FeedPanel ticker={ticker} feed={feed} onAdd={addFeed} onClear={() => saveFeed([])}
          canRerun={!loading} onRerun={() => { setDrawer(null); run(ticker) }} />
      </Drawer>
      <Drawer title="How Satya works" open={drawer === 'how'} onClose={closeDrawer}>
        <ol className="how">
          <li><b>Researcher</b> pulls live NSE prices, fundamentals, quarterly results and news.</li>
          <li><b>Gatekeeper</b> (code, not AI) quarantines hidden instructions, flags hype and blocks unverified claims.</li>
          <li><b>Bull, Bear & Skeptic</b> agents debate using only accepted evidence.</li>
          <li><b>Citation checker</b> deletes any claim whose quote isn't in its source.</li>
          <li><b>Judge</b> commits to a probability, blended with a statistical prior.</li>
          <li><b>Risk manager</b> sizes a paper portfolio within hard limits and stress-tests it.</li>
        </ol>
      </Drawer>
    </div>
    </FocusCtx.Provider>
  )
}
