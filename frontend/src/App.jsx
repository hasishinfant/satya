import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'

import EvidenceFlow from './EvidenceFlow'

const API = import.meta.env.VITE_API_URL || ''
const pct = (x, d = 0) => (x == null ? '–' : `${(x * 100).toFixed(d)}%`)
const signed = (x, d = 1) => `${x >= 0 ? '+' : ''}${(x * 100).toFixed(d)}%`
const inr = (x) => '₹' + Math.round(x).toLocaleString('en-IN')
// Defence in depth: the API already rejects non-http(s) URLs, but never render anything else as a link.
const safeHref = (u) => { try { const p = new URL(u); return ['http:', 'https:'].includes(p.protocol) ? p.href : null } catch { return null } }

// Streams the analysis as JSON lines ({type:"stage"} per real step, then {type:"result"}).
// If the host buffers the stream, the stages simply arrive together with the result.
async function analyzeStream(body, onStage) {
  const r = await fetch(API + '/api/analyze/stream', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok || !r.body) {
    const j = await r.json().catch(() => ({}))
    throw new Error(j.detail || `Request failed (${r.status})`)
  }
  const reader = r.body.getReader(), dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (value) buf += dec.decode(value, { stream: !done })
    let nl
    while ((nl = buf.indexOf('\n')) >= 0) {
      const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1)
      if (!line) continue
      const e = JSON.parse(line)
      if (e.type === 'stage') onStage(e)
      else if (e.type === 'result') return e.data
      else if (e.type === 'error') throw new Error(e.detail)
    }
    if (done) throw new Error('The connection closed before the analysis finished. Please try again.')
  }
}

async function api(path, opts = {}) {
  const r = await fetch(API + path, {
    ...opts,
    headers: { ...(opts.body && !(opts.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}), ...(opts.headers || {}) },
  })
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(j.detail || `Request failed (${r.status})`)
  return j
}

// The server is stateless (serverless hosting), so this browser keeps its own feed, the signed memo
// of each stock's last run (for "what changed") and the portfolio positions.
const store = {
  get: (k, d) => { try { return JSON.parse(localStorage.getItem('satya:' + k)) ?? d } catch { return d } },
  set: (k, v) => { try { localStorage.setItem('satya:' + k, JSON.stringify(v)) } catch { /* private mode */ } },
}

function Drawer({ title, open, onClose, children }) {
  const head = useRef()
  useEffect(() => {
    if (!open) return undefined
    head.current?.focus()
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])
  if (!open) return null
  return (
    <>
      <div className="scrim" onClick={onClose} aria-hidden="true" />
      <aside className="drawer glass-strong" role="dialog" aria-modal="true" aria-labelledby="drawer-title">
        <div className="drawer-head">
          <h2 id="drawer-title" ref={head} tabIndex={-1}>{title}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">✕</button>
        </div>
        {children}
      </aside>
    </>
  )
}

function AlertButton({ id, onOpen, children }) {
  const link = useLink([id])
  return <button type="button" className="alert" onClick={() => onOpen(id)} {...link}>{children}</button>
}

// Plain-word status for each metric, so colour is never the only signal.
const level = {
  ret: (x) => (x >= 0 ? ['Up', 'ok'] : ['Down', 'bad']),
  vol: (x) => (x < 0.25 ? ['Low', 'ok'] : x < 0.4 ? ['Medium', 'warn'] : ['High', 'bad']),
  beta: (x) => (x < 0.9 ? ['Defensive', 'ok'] : x <= 1.2 ? ['Market-like', 'info'] : ['Aggressive', 'warn']),
  dd: (x) => (x > -0.1 ? ['Mild', 'ok'] : x > -0.2 ? ['Moderate', 'warn'] : ['Deep', 'bad']),
}

// Track record of the statistical half of the forecast, from the held-out backtest.
// Growth of ₹1 for each series, with the first series' drawdown shaded underneath.
function Curves({ dates, series, drawdown, label }) {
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

function Calibration({ c }) {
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

function Verdict({ res, onOpen, calib }) {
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
        <div className="kpi-label"><span aria-hidden="true">⚡</span> Chance to beat NIFTY 50</div>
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
          <span className="dot bad" aria-hidden="true" />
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
        {res.consistency_check && <div className="warn-text"><span aria-hidden="true">🛡️ </span>Consistency check: {res.consistency_check}</div>}
        <details>
          <summary>How the statistical prior was built</summary>
          <ul>{f.prior_components.map((c) => <li key={c.factor} {...(c.evidence_id ? { tabIndex: -1 } : {})}>{c.factor}: {c.value} → {typeof c.effect === 'number' ? signed(c.effect) : c.effect} {c.evidence_id && <Cite id={c.evidence_id} onOpen={onOpen} />}</li>)}</ul>
        </details>
      </div>
      <Calibration c={calib} />
    </>
  )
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
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className="spark" role="img"
      aria-label={`Price chart: ${up ? 'up' : 'down'} from ₹${series[0]} to ₹${series[series.length - 1]} over the period`}>
      <polyline points={pts} fill="none" stroke={up ? 'var(--ok)' : 'var(--bad)'} strokeWidth="2.2" vectorEffect="non-scaling-stroke" className="spark-line" />
    </svg>
  )
}

function Gauge({ p }) {
  return (
    <div className="gauge">
      <div className="gauge-track" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p * 100)}
        aria-label={`Probability of beating the NIFTY 50: ${pct(p)}`}>
        <div className="gauge-mid" />
        <div className="gauge-fill" style={{ width: pct(p) }} />
        <div className="gauge-dot" style={{ left: pct(p) }} />
      </div>
      <div className="gauge-labels" aria-hidden="true"><span>Lags NIFTY</span><span>50/50</span><span>Beats NIFTY</span></div>
    </div>
  )
}

function Cite({ id, onOpen }) {
  return <button type="button" className="cite" onClick={() => onOpen(id)} aria-label={`Show source passage ${id}`}>{id}</button>
}

// Hovering or focusing anything that cites evidence lights that evidence's path in the Evidence Flow.
const FocusCtx = createContext(() => {})
function useLink(ids) {
  const setFocus = useContext(FocusCtx)
  const on = () => setFocus(new Set(ids.filter(Boolean)))
  const off = () => setFocus(null)
  return { onMouseEnter: on, onMouseLeave: off, onFocus: on, onBlur: off }
}

function useCountUp(target, ms = 650) {
  const [v, setV] = useState(target)
  const from = useRef(0.5)
  useEffect(() => {
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) { setV(target); from.current = target; return undefined }
    const a = from.current, t0 = performance.now()
    let raf
    const tick = (t) => {
      const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3)
      setV(a + (target - a) * e)
      if (k < 1) raf = requestAnimationFrame(tick); else from.current = target
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [target, ms])
  return v
}

const STEPS = [
  ['research', 'Researching', (d) => d.items != null && `${d.items} items from ${d.sources} sources`],
  ['screen', 'Screening', (d) => d.accepted != null && `${d.accepted} accepted${d.blocked?.length ? `, ${d.blocked.length} blocked (${d.blocked.map((b) => `${b.id} ${b.status.toLowerCase()}`).join(', ')})` : ', nothing blocked'}`],
  ['debate', 'Debating', (d) => d.arguments ? (d.reused ? 'nothing new since last run, debate reused' : `Bull ${d.arguments.bull} · Bear ${d.arguments.bear} · Skeptic ${d.arguments.skeptic} verified claims${d.dropped ? `, ${d.dropped} dropped` : ''}`) : 'Bull, Bear and Skeptic are arguing'],
  ['judge', 'Judging', (d) => d.probability != null && `Judge ${pct(d.llm_probability)} + statistical prior ${pct(d.prior)} → ${pct(d.probability)}`],
  ['explain', 'Explaining', () => 'plain English and Hindi'],
]

function Progress({ ticker, stages }) {
  return (
    <section className="glass panel progress" role="status" aria-live="polite">
      <h2 className="panel-title">Analysing {ticker}</h2>
      <ol className="progress-steps">
        {STEPS.map(([key, label, detail]) => {
          const st = stages[key]
          const state = st?.status === 'done' ? 'done' : st ? 'running' : 'waiting'
          return (
            <li key={key} className={state}>
              <span className="step-dot" aria-hidden="true">{state === 'done' ? '✓' : ''}</span>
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

function Claim({ c, onOpen }) {
  const link = useLink([c.evidence_id])
  return (
    <li className="claim" {...link}>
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
          <div className="tabs" role="group" aria-label="Language">
            <button type="button" aria-pressed={lang === 'en'} className={lang === 'en' ? 'on' : ''} onClick={() => setLang('en')}>English</button>
            <button type="button" aria-pressed={lang === 'hi'} className={lang === 'hi' ? 'on' : ''} onClick={() => setLang('hi')} lang="hi">हिंदी</button>
          </div>
          <button type="button" className="ghost" aria-pressed={speaking} onClick={speak}>
            <span aria-hidden="true">{speaking ? '■ ' : '🔊 '}</span>{speaking ? 'Stop reading' : 'Listen'}
          </button>
        </div>
      </div>
      <p className="lead" lang={lang === 'hi' ? 'hi' : 'en'} aria-live="polite">{text}</p>
      {ex.jargon?.length > 0 && (
        <dl className="jargon">
          {ex.jargon.map((j) => (<div key={j.term}><dt>{j.term}</dt><dd>{j.meaning}</dd></div>))}
        </dl>
      )}
    </section>
  )
}

function FeedPanel({ ticker, feed, onAdd, onClear, onRerun, canRerun }) {
  const [f, setF] = useState({ title: '', body: '', source: '', url: '', scope: 'stock' })
  const [samples, setSamples] = useState([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const fileRef = useRef()
  useEffect(() => { api('/api/samples').then((d) => setSamples(d.samples)).catch(() => {}) }, [])

  const add = async (item) => {
    setBusy(true); setErr('')
    try { onAdd(await api('/api/feed', { method: 'POST', body: JSON.stringify(item) })) }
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
    try { onAdd(await api('/api/feed/upload', { method: 'POST', body: fd })) }
    catch (er) { setErr(er.message) } finally { setBusy(false); fileRef.current.value = '' }
  }
  return (
    <div className="feed">
      <p className="muted small">Add any news or upload a document, then re-run. Items stay in this browser only.</p>
      <form onSubmit={submit} className="stack">
        <label className="sr-only" htmlFor="feed-title">Headline</label>
        <input id="feed-title" required maxLength={300} placeholder="Headline" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        <label className="sr-only" htmlFor="feed-body">Article text</label>
        <textarea id="feed-body" rows={3} maxLength={8000} placeholder="Body / article text (optional)" value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} />
        <div className="row gap">
          <label className="sr-only" htmlFor="feed-source">Source</label>
          <input id="feed-source" maxLength={120} placeholder="Source (e.g. RBI, Reuters, Twitter)" value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} />
          <label className="sr-only" htmlFor="feed-url">Source URL</label>
          <input id="feed-url" type="url" maxLength={500} placeholder="https://… (optional)" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
        </div>
        <div className="row gap between">
          <div className="tabs" role="group" aria-label="Applies to">
            <button type="button" aria-pressed={f.scope === 'stock'} className={f.scope === 'stock' ? 'on' : ''} onClick={() => setF({ ...f, scope: 'stock' })}>{ticker || 'This stock'}</button>
            <button type="button" aria-pressed={f.scope === 'market'} className={f.scope === 'market' ? 'on' : ''} onClick={() => setF({ ...f, scope: 'market' })}>Whole market</button>
          </div>
          <div className="row gap">
            <button type="button" className="ghost" onClick={() => fileRef.current.click()} disabled={busy}>
              <span aria-hidden="true">📄 </span>Upload document
            </button>
            <input ref={fileRef} type="file" accept=".pdf,.txt,.html,.htm,.md" onChange={upload} hidden aria-hidden="true" tabIndex={-1} />
            <button disabled={busy}>Add to feed</button>
          </div>
        </div>
      </form>
      {err && <div className="err" role="alert">{err}</div>}
      <div className="samples" role="group" aria-labelledby="shock-label">
        <span id="shock-label" className="muted small">Quick tests:</span>
        {samples.map((s) => (
          <button type="button" key={s.label} className="chip" disabled={busy}
            onClick={() => add({ ...s, ticker: s.ticker || ticker })}>{s.label}</button>
        ))}
      </div>
      {feed.length > 0 && (
        <>
          <ul className="feed-list" aria-label="Items in the feed">
            {feed.slice().reverse().map((x) => (
              <li key={x.id}><b>{x.id}</b> {x.title} <span className="muted">· {x.source || 'no source'} · {x.ticker}</span></li>
            ))}
          </ul>
          <div className="row between">
            <button type="button" className="link" onClick={() => { setErr(''); onClear() }}>Clear feed</button>
            {canRerun && <button type="button" onClick={onRerun}>Re-run {ticker.replace('.NS', '')} with this news</button>}
          </div>
        </>
      )}
    </div>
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
            <li key={r.id} id={'ev-' + r.id} tabIndex={-1} className={s.cls}>
              <div className="row between"><b><span aria-hidden="true">{s.icon} </span>{s.label} · {r.id}</b><span className="muted small">{r.source} · tier {r.tier}</span></div>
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
  const r = p.risk
  if (p.empty) return <section className="card"><h3>Paper portfolio</h3><p className="muted">{p.message}</p></section>
  return (
    <section className="card">
      <h3>Paper portfolio · {inr(p.capital_inr)} virtual capital</h3>
      <div className="kpis">
        <div><span>Invested</span><b>{pct(p.invested, 1)}</b></div>
        <div><span>Cash</span><b>{pct(p.cash, 1)}</b></div>
        <div><span>Hist. drawdown</span><b>{pct(p.historical_drawdown, 1)}</b></div>
        <div><span>Limits</span><b className="small">≤{pct(p.limits.max_position)} stock · ≤{pct(p.limits.max_sector)} sector · ≤{pct(p.limits.max_drawdown)} DD · ≤{pct(p.limits.target_vol)} vol</b></div>
      </div>
      {r && r.days > 0 && (
        <div className="kpis risk-kpis">
          <div title="Annualised, from the covariance of daily returns"><span>Volatility</span><b>{pct(r.volatility, 1)}</b></div>
          <div title={`Historical simulation over ${r.days} days`}><span>1-day VaR {pct(r.var_level)}</span><b>{inr(r.var_1d_inr)}</b></div>
          <div title="Average loss on the worst 5% of days"><span>Expected shortfall</span><b>{inr(r.es_1d_inr)}</b></div>
          <div title="Sum of stand-alone volatilities ÷ portfolio volatility; higher means more diversified"><span>Diversification</span><b>{r.diversification ? `${r.diversification}×` : '–'}</b></div>
        </div>
      )}
      <table>
        <caption className="sr-only">Paper portfolio positions</caption>
        <thead><tr><th scope="col">Stock</th><th scope="col">Sector</th><th scope="col">P(beat)</th><th scope="col">Weight</th><th scope="col">Risk share</th><th scope="col">Amount</th><th scope="col">Stop-loss</th><th scope="col">Note</th></tr></thead>
        <tbody>
          {p.positions.map((x) => (
            <tr key={x.ticker}>
              <td>{x.ticker}</td><td>{x.sector}</td><td>{pct(x.prob)}</td><td>{pct(x.weight, 1)}</td>
              <td title={x.avg_corr != null ? `Average correlation with the others: ${x.avg_corr}` : undefined}>{x.weight > 0 ? pct(x.risk_share) : '–'}</td>
              <td>{x.amount_inr ? inr(x.amount_inr) : '–'}</td><td>{x.stop_loss ? inr(x.stop_loss) : '–'}</td>
              <td className="muted small">{x.why_not ? `Not held: ${x.why_not}` : 'Held (paper)'}</td>
            </tr>
          ))}
        </tbody>
      </table>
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
      <table>
        <caption className="sr-only">Stress test results</caption>
        <thead><tr><th scope="col">Scenario</th><th scope="col">How</th><th scope="col">Impact</th><th scope="col">Within limit?</th></tr></thead>
        <tbody>
          {p.stress_tests.map((s) => (
            <tr key={s.scenario}>
              <td>{s.scenario}</td><td className="muted small">{s.description}</td>
              <td className={s.portfolio_impact < 0 ? 'neg' : ''}>{signed(s.portfolio_impact)} ({inr(s.impact_inr)})</td>
              <td><span aria-hidden="true">{s.within_budget ? '✅ ' : '❌ '}</span>{s.within_budget ? 'Within limit' : 'Breach'}</td>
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
  }, [])

  const run = async (t = input) => {
    const tk = t.trim().toUpperCase()
    if (!tk) return
    setLoading(true); setErr(''); setStages({}); setTicker(tk.includes('.') ? tk : tk + '.NS')
    try {
      const memos = store.get('memos', {})
      const body = { ticker: tk, feed: store.get('feed', []), memo: memos[tk.includes('.') ? tk : tk + '.NS'] || null }
      const d = await analyzeStream(body, (e) => setStages((s) => ({ ...s, [e.stage]: e })))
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
          <span className="search-icon" aria-hidden="true">⌕</span>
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
      <div className="disclaimer" role="note"><span aria-hidden="true">⚠️ </span>Educational research, not investment advice. Probabilities are not promises. No real trades are placed.</div>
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
              {res.change && <section className="card change"><h3><span aria-hidden="true">🔄 </span>What changed since run #{res.run_number - 1}</h3><p>{res.change}</p></section>}
              <EvidenceFlow res={res} onOpen={open} focus={focus} setFocus={setFocus} />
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
                    <h3><span aria-hidden="true">{r === 'bull' ? '🐂 ' : r === 'bear' ? '🐻 ' : '🔍 '}</span>{r === 'bull' ? 'Bull' : r === 'bear' ? 'Bear' : 'Skeptic'}</h3>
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
                    <li key={e.id} id={'ev-' + e.id} tabIndex={-1} className={openId === e.id ? 'hl' : ''}>
                      <div className="row between"><b>{e.id} · {e.source}</b><span className={'tier t' + e.tier}>Tier {e.tier}</span></div>
                      <div>{e.text}</div>
                      <div className="muted small">{e.kind}{e.flags?.length ? ' · ' + e.flags.join(' · ') : ''}{safeHref(e.url) && <> · <a href={safeHref(e.url)} target="_blank" rel="noopener noreferrer">open source<span className="sr-only"> for {e.id} (opens in a new tab)</span> <span aria-hidden="true">↗</span></a></>}</div>
                    </li>
                  ))}
                </ul>
              </section>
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
