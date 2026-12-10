import { useEffect, useRef, useState } from 'react'

import { Icon } from './icons'
import { api } from './lib'
import { STATUS } from './ui'

export function Explainer({ ex }) {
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
            <Icon name={speaking ? 'stop' : 'volume'} />{speaking ? 'Stop reading' : 'Listen'}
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

export function FeedPanel({ ticker, feed, onAdd, onClear, onRerun, canRerun }) {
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
        <FeedFields f={f} set={(k, v) => setF({ ...f, [k]: v })} />
        <div className="row gap between">
          <ScopeTabs scope={f.scope} ticker={ticker} onScope={(v) => setF({ ...f, scope: v })} />
          <div className="row gap">
            <button type="button" className="ghost" onClick={() => fileRef.current.click()} disabled={busy}>
              <Icon name="upload" />Upload document
            </button>
            <input ref={fileRef} type="file" accept=".pdf,.txt,.html,.htm,.md" onChange={upload} hidden aria-hidden="true" tabIndex={-1} />
            <button disabled={busy}>Add to feed</button>
          </div>
        </div>
      </form>
      {err && <div className="err" role="alert">{err}</div>}
      <Samples samples={samples} busy={busy} onPick={(s) => add({ ...s, ticker: s.ticker || ticker })} />
      {feed.length > 0 && (
        <FeedList feed={feed} ticker={ticker} canRerun={canRerun} onRerun={onRerun}
          onClear={() => { setErr(''); onClear() }} />
      )}
    </div>
  )
}

function FeedFields({ f, set }) {
  return (
    <>
      <label className="sr-only" htmlFor="feed-title">Headline</label>
      <input id="feed-title" required maxLength={300} placeholder="Headline" value={f.title} onChange={(e) => set('title', e.target.value)} />
      <label className="sr-only" htmlFor="feed-body">Article text</label>
      <textarea id="feed-body" rows={3} maxLength={8000} placeholder="Body / article text (optional)" value={f.body} onChange={(e) => set('body', e.target.value)} />
      <div className="row gap">
        <label className="sr-only" htmlFor="feed-source">Source</label>
        <input id="feed-source" maxLength={120} placeholder="Source (e.g. RBI, Reuters, Twitter)" value={f.source} onChange={(e) => set('source', e.target.value)} />
        <label className="sr-only" htmlFor="feed-url">Source URL</label>
        <input id="feed-url" type="url" maxLength={500} placeholder="https://… (optional)" value={f.url} onChange={(e) => set('url', e.target.value)} />
      </div>
    </>
  )
}

function ScopeTabs({ scope, ticker, onScope }) {
  return (
    <div className="tabs" role="group" aria-label="Applies to">
      <button type="button" aria-pressed={scope === 'stock'} className={scope === 'stock' ? 'on' : ''} onClick={() => onScope('stock')}>{ticker || 'This stock'}</button>
      <button type="button" aria-pressed={scope === 'market'} className={scope === 'market' ? 'on' : ''} onClick={() => onScope('market')}>Whole market</button>
    </div>
  )
}

function Samples({ samples, busy, onPick }) {
  return (
    <div className="samples" role="group" aria-labelledby="shock-label">
      <span id="shock-label" className="muted small">Quick tests:</span>
      {samples.map((s) => (
        <button type="button" key={s.label} className="chip" disabled={busy} onClick={() => onPick(s)}>{s.label}</button>
      ))}
    </div>
  )
}

function FeedList({ feed, ticker, canRerun, onRerun, onClear }) {
  return (
    <>
      <ul className="feed-list" aria-label="Items in the feed">
        {feed.slice().reverse().map((x) => (
          <li key={x.id}><b>{x.id}</b> {x.title} <span className="muted">· {x.source || 'no source'} · {x.ticker}</span></li>
        ))}
      </ul>
      <div className="row between">
        <button type="button" className="link" onClick={onClear}>Clear feed</button>
        {canRerun && <button type="button" onClick={onRerun}>Re-run {ticker.replace('.NS', '')} with this news</button>}
      </div>
    </>
  )
}

export function Rejected({ items }) {
  return (
    <section className="card">
      <h3>Gatekeeper · kept out of the analysis <span className="badge">{items.length}</span></h3>
      {items.length === 0 && <p className="muted">Nothing suspicious in this run. Every item passed the injection, hype and verification checks.</p>}
      <ul className="rejected">
        {items.map((r) => {
          const s = STATUS[r.status] || { cls: 'amber', label: r.status }
          return (
            <li key={r.id} id={'ev-' + r.id} tabIndex={-1} className={s.cls}>
              <div className="row between"><b>{s.icon && <Icon name={s.icon} />}{s.label} · {r.id}</b><span className="muted small">{r.source} · tier {r.tier}</span></div>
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
