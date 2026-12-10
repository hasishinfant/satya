import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react'

import EvidenceFlow from './EvidenceFlow'
import { analyzeShared, analyzeStream, api, store } from './lib'
import { Explainer, FeedPanel } from './panels'
import { Progress } from './Progress'
import { Icon } from './icons'
import { Drawer, FocusCtx } from './ui'
import { Verdict } from './Verdict'

// Code-split what the first screen does not need: the detail panels and portfolio load
// after a run starts, the How it works journey only when its drawer opens.
const Results = lazy(() => import('./Results').then((m) => ({ default: m.Results })))
const Portfolio = lazy(() => import('./Portfolio').then((m) => ({ default: m.Portfolio })))
const Journey = lazy(() => import('./Journey').then((m) => ({ default: m.Journey })))

const withSuffix = (tk) => (tk.includes('.') ? tk : tk + '.NS')
const ignore = () => {}

// One analysis. With no local news or memo that could change the answer, the shared cached run is enough;
// otherwise a personal streamed run. Keeps the run's memo and position in this browser.
async function analyse(tk, onStage) {
  const memos = store.get('memos', {})
  const full = withSuffix(tk)
  const feed = store.get('feed', [])
  const body = { ticker: tk, feed, memo: memos[full] || null }
  const relevant = feed.some((x) => ['MARKET', '', full].includes(x.ticker))
  const d = !relevant && !body.memo ? await analyzeShared(full, onStage) : await analyzeStream(body, onStage)
  store.set('memos', { ...memos, [d.ticker]: d.memo })
  const older = Object.entries(store.get('positions', {})).filter(([t]) => t !== d.ticker)
  const positions = Object.fromEntries([...older, [d.ticker, d.position]].slice(-30))  // newest last
  store.set('positions', positions)
  return { d, positions }
}

// The server sizes at most 30 positions; send the 30 most recently analysed (stored oldest first).
// The paper-trade ledger lives in this browser: send it, keep the updated copy the server returns.
async function fetchPortfolio(positions) {
  const ledger = store.get('ledger', null)
  const p = await api('/api/portfolio', { method: 'POST', body: JSON.stringify({ positions: Object.values(positions).slice(-30), ledger }) })
  if (p.ledger) {
    const { cash, realised, costs, holdings, trades } = p.ledger
    store.set('ledger', { cash, realised, costs, holdings, trades })
  }
  return p
}

// Jump to an evidence item and focus it, unfolding its section first (folded on phones).
function revealEvidence(id) {
  const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  const el = document.getElementById('ev-' + id)
  const fold = el?.closest('details')
  if (fold) fold.open = true
  el?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'center' })
  el?.focus({ preventScroll: true })
}

function useFeed() {
  const [feed, setFeed] = useState(() => store.get('feed', []))
  const saveFeed = (items) => { setFeed(items); store.set('feed', items) }
  const addFeed = (item) => {
    const n = store.get('nextId', 1)  // never reused, so a re-run can tell new items from old ones
    store.set('nextId', n + 1)
    saveFeed([...store.get('feed', []), { ...item, id: `F${n}` }].slice(-50))
  }
  return { feed, saveFeed, addFeed }
}

// Steps of the How it works journey the user has already done.
const useJourneyDone = (res, feedCount) => useMemo(() => new Set([
  ...(res ? ['pick', 'flow', 'verdict'] : []),
  ...(feedCount || res?.run_number > 1 ? ['shock'] : []),
  ...(res?.change ? ['change'] : []),
]), [res, feedCount])

function QuickPicks({ universe, disabled, onPick }) {
  return (
    <div className="chips" role="group" aria-label="Quick picks">
      {universe.map((t) => <button type="button" key={t} className="chip" disabled={disabled} onClick={() => onPick(t)}>{t.replace('.NS', '')}</button>)}
    </div>
  )
}

function TopBar({ input, setInput, universe, loading, rerun, onRun, feedCount, res, onDrawer }) {
  return (
    <header className="topbar">
      <h1 className="brand"><span className="logo" aria-hidden="true" />Satya</h1>
      <form className="search" role="search" onSubmit={(e) => { e.preventDefault(); onRun() }}>
        <label className="sr-only" htmlFor="ticker">NSE stock symbol</label>
        <input id="ticker" list="universe" autoComplete="off" maxLength={24} value={input} onChange={(e) => setInput(e.target.value)} placeholder="Search NSE stock, e.g. TCS" />
        <datalist id="universe">{universe.map((t) => <option key={t} value={t} />)}</datalist>
        <button disabled={loading}>{loading ? 'Running…' : rerun ? 'Re-run' : 'Analyse'}</button>
      </form>
      <div className="pills">
        <button type="button" className="pill" onClick={() => onDrawer('feed')}>
          <span className={'pill-top ' + (feedCount ? 'warn' : 'muted')}><span className="dot" aria-hidden="true" />News feed</span>
          <span>{feedCount} item{feedCount === 1 ? '' : 's'} · add</span>
        </button>
        {res && (
          <div className="pill static">
            <span className="pill-top ok"><span className="dot" aria-hidden="true" />Last run</span>
            <span>#{res.run_number} · {new Date(res.run_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</span>
          </div>
        )}
        <button type="button" className="text-btn" onClick={() => onDrawer('how')}>How it works</button>
      </div>
    </header>
  )
}

function Hero({ input, onRun, picks }) {
  return (
    <section className="glass panel hero">
      <h2 className="hero-title">Signal in the noise.</h2>
      <p>Pick a stock. Five AI agents research it, argue about it, cite every claim and ignore rumours. Then they explain the result in plain words.</p>
      <button type="button" onClick={onRun}>Analyse {input}</button>
      {picks}
    </section>
  )
}

function LiveRun({ input, stages }) {
  return (
    <>
      <Progress ticker={input} stages={stages} />
      {stages.research?.evidence && <EvidenceFlow live={stages} />}
    </>
  )
}

function ResultBody({ res, onOpen, openId, focus, setFocus }) {
  return (
    <>
      {res.degraded && <div className="card busy" role="status"><Icon name="clock" />{res.degraded.message}</div>}
      {res.change && <section className="card change"><h3><Icon name="history" />What changed since run #{res.run_number - 1}</h3><p>{res.change}</p></section>}
      <EvidenceFlow res={res} onOpen={onOpen} focus={focus} setFocus={setFocus} />
      <Explainer ex={res.explanation} />
      <Suspense fallback={null}><Results res={res} onOpen={onOpen} openId={openId} /></Suspense>
    </>
  )
}

function RunFooter({ res }) {
  return (
    <>
      {res && (
        <section className="card eng muted small">
          Run #{res.run_number} · {res.cost.total_seconds}s · ~${res.cost.est_cost_usd}{res.cost.reused_debate && ' · nothing new since the last run, so the previous debate was reused'}
          {res.guardrails.rewrites.length > 0 && <> · guardrail rewrites: {res.guardrails.rewrites.join(', ')}</>}
        </section>
      )}
      <footer className="muted small">{res?.disclaimer || 'Educational research only, not investment advice. Paper trading only.'} Data: Yahoo Finance via yfinance, Google News RSS.</footer>
    </>
  )
}

function VerdictPane({ view, res, onOpen, calib, picks }) {
  if (view === 'result') return <Verdict res={res} onOpen={onOpen} calib={calib} />
  const loading = view === 'loading'
  return (
    <div className="v-empty">
      <h2 className="v-title">{loading ? 'Working on it…' : 'No stock yet'}</h2>
      <p className="muted">{loading ? 'The verdict appears here when the run finishes.' : 'Search above or pick one to see the forecast, its reasons and the rumours Satya blocked.'}</p>
      {!loading && picks}
    </div>
  )
}

// A run and what it produces: the stage events while it streams, then the result and the refreshed paper portfolio.
function useAnalysis(setInput) {
  const [ticker, setTicker] = useState('RELIANCE.NS')
  const [res, setRes] = useState(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const [stages, setStages] = useState({})
  const [port, setPort] = useState(null)
  const loadPort = (positions = store.get('positions', {})) => fetchPortfolio(positions).then(setPort).catch(ignore)
  const run = async (t) => {
    const tk = t.trim().toUpperCase()
    if (!tk) return
    setLoading(true); setErr(''); setStages({}); setTicker(withSuffix(tk))
    try {
      const { d, positions } = await analyse(tk, (e) => setStages((s) => ({ ...s, [e.stage]: e })))
      setRes(d); setTicker(d.ticker); setInput(d.ticker); loadPort(positions)
    } catch (e) { setErr(e.message) } finally { setLoading(false) }
  }
  const resetLedger = () => { store.set('ledger', null); loadPort() }
  return { ticker, res, loading, err, stages, port, run, loadPort, resetLedger }
}

export default function App() {
  const [universe, setUniverse] = useState([])
  const [input, setInput] = useState('RELIANCE.NS')
  const { ticker, res, loading, err, stages, port, run: runTicker, loadPort, resetLedger } = useAnalysis(setInput)
  const { feed, saveFeed, addFeed } = useFeed()
  const [calib, setCalib] = useState(null)
  const [focus, setFocus] = useState(null) // evidence ids lit up in the flow
  const [openId, setOpenId] = useState(null)
  const [drawer, setDrawer] = useState(null) // 'feed' | 'how' | null

  useEffect(() => {
    api('/api/universe').then((d) => setUniverse(d.tickers)).catch(ignore)
    api('/api/calibration').then(setCalib).catch(ignore)
    loadPort()
    const t = new URLSearchParams(window.location.search).get('t')
    if (t) { setInput(t); run(t) }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once on page load, not on every render
  }, [])

  const run = (t = input) => runTicker(t)
  const pick = (t) => { setDrawer(null); setInput(t); run(t) }

  const open = useCallback((id) => { setOpenId(id); setTimeout(() => revealEvidence(id), 50) }, [])
  const closeDrawer = useCallback(() => setDrawer(null), [])
  const journeyDone = useJourneyDone(res, feed.length)
  const view = loading ? 'loading' : res ? 'result' : 'empty'
  const picks = <QuickPicks universe={universe} disabled={loading} onPick={pick} />

  return (
    <FocusCtx.Provider value={setFocus}>
    <div className="app">
      <a className="skip" href="#results">Skip to results</a>
      <TopBar input={input} setInput={setInput} universe={universe} loading={loading} rerun={res?.ticker === ticker}
        onRun={() => run()} feedCount={feed.length} res={res} onDrawer={setDrawer} />
      <aside className="disclaimer" aria-label="Disclaimer"><Icon name="info" />Educational research, not investment advice. Probabilities are not promises. No real trades are placed.</aside>
      {err && <div className="err banner" role="alert">{err}</div>}

      <main className="layout">
        <div className="content" id="results" tabIndex={-1} aria-busy={loading} aria-live="polite">
          {view === 'empty' && <Hero input={input} onRun={() => run()} picks={picks} />}
          {view === 'loading' && <LiveRun input={input} stages={stages} />}
          {view === 'result' && <ResultBody res={res} onOpen={open} openId={openId} focus={focus} setFocus={setFocus} />}
          <Suspense fallback={null}><Portfolio p={port} onReset={resetLedger} /></Suspense>
          <RunFooter res={res} />
        </div>
        <aside className="verdict glass-strong panel" aria-label="Verdict">
          <VerdictPane view={view} res={res} onOpen={open} calib={calib} picks={picks} />
        </aside>
      </main>

      <Drawer title="News feed" open={drawer === 'feed'} onClose={closeDrawer}>
        <FeedPanel ticker={ticker} feed={feed} onAdd={addFeed} onClear={() => saveFeed([])}
          canRerun={!loading} onRerun={() => { setDrawer(null); run(ticker) }} />
      </Drawer>
      <Drawer title="How it works" open={drawer === 'how'} onClose={closeDrawer}>
        <Suspense fallback={<p className="muted">Loading…</p>}>
          <Journey done={journeyDone} hasStock={!!res} onStart={() => pick('RELIANCE.NS')} onShock={() => setDrawer('feed')} />
        </Suspense>
      </Drawer>
    </div>
    </FocusCtx.Provider>
  )
}
