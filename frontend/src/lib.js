import { pace, readStream } from './stream'

export const API = import.meta.env.VITE_API_URL || ''

export const analyzeStream = (body, onStage) => readStream(fetch(API + '/api/analyze/stream', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
}), onStage)

export const pct = (x, d = 0) => (x == null ? '–' : `${(x * 100).toFixed(d)}%`)

export const signed = (x, d = 1) => `${x >= 0 ? '+' : ''}${(x * 100).toFixed(d)}%`

export const inr = (x) => '₹' + Math.round(x).toLocaleString('en-IN')

// Defence in depth: the API already rejects non-http(s) URLs, but never render anything else as a link.
export const safeHref = (u) => { try { const p = new URL(u); return ['http:', 'https:'].includes(p.protocol) ? p.href : null } catch { return null } }

export async function api(path, opts = {}) {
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
export const store = {
  get: (k, d) => { try { return JSON.parse(localStorage.getItem('satya:' + k)) ?? d } catch { return d } },
  set: (k, v) => { try { localStorage.setItem('satya:' + k, JSON.stringify(v)) } catch { /* private mode */ } },
}

// A first look at a stock (no feed items for it, no previous run here) is the same for everyone, so it comes
// from the shared, CDN-cached stream: no AI tokens spent when another visitor just ran it. Whoever misses the
// cache sees each step live; a cached answer arrives at once and is paced so the Evidence Flow still builds up.
export async function analyzeShared(ticker, onStage) {
  const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  const paced = pace(onStage, still ? 0 : 450)
  let res
  try {
    res = await readStream(fetch(API + '/api/analyze/' + encodeURIComponent(ticker)), paced.push)
  } catch {
    return analyzeStream({ ticker }, onStage)  // a shared stream may hold a cached failure: recompute uncached
  }
  await paced.done()
  return res
}
