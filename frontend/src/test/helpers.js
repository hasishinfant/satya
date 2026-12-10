// Shared set-up for the component tests: a fake backend serving real API responses (fixture.json, made by
// backend/tests/make_ui_fixture.py) and the few browser features jsdom does not have.
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

import fixture from './fixture.json'

export { fixture }
export const clone = (x) => structuredClone(x)

const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
export const lines = (events) => events.map((e) => JSON.stringify(e)).join('\n') + '\n'
export const stream = (result, stages = fixture.stages) =>
  new Response(lines([...stages, { type: 'result', data: result }]))

// A stream the test feeds by hand, to look at the page while a run is still going.
export function openStream() {
  let ctl
  const body = new ReadableStream({ start(c) { ctl = c } })
  const enc = new TextEncoder()
  return {
    response: new Response(body),
    send: (events) => ctl.enqueue(enc.encode(lines(events))),
    end: () => ctl.close(),
  }
}

// Routes by method and path. A test overrides one route with `routes['POST /api/analyze/stream'] = ...`.
export function fakeBackend() {
  const calls = []
  const routes = {
    'GET /api/universe': () => json(fixture.universe),
    'GET /api/calibration': () => json(fixture.calibration),
    'GET /api/samples': () => json(fixture.samples),
    'POST /api/portfolio': () => json(fixture.portfolio),
    'GET /api/analyze/': () => stream(fixture.first),
    'POST /api/analyze/stream': () => stream(fixture.rerun),
    'POST /api/feed': (body) => json({ ...JSON.parse(body), source: JSON.parse(body).source || 'Unknown' }),
    'POST /api/feed/upload': () => json({ title: 'Uploaded report', body: 'text', source: 'Uploaded document', ticker: 'TEST.NS' }),
  }
  const fetch = vi.fn(async (url, opts = {}) => {
    const method = opts.method || 'GET'
    calls.push({ method, url, body: opts.body })
    const key = Object.keys(routes).find((k) => {
      const [m, p] = k.split(' ')
      return m === method && (p.endsWith('/') ? url.startsWith(p) : url === p)
    })
    if (!key) throw new Error(`unexpected request ${method} ${url}`)
    return routes[key](opts.body)
  })
  return { fetch, routes, calls }
}

// matchMedia answering "reduce motion" (so nothing animates or waits) and, when asked, "is a phone".
export function media({ phone = false, reduce = true } = {}) {
  window.matchMedia = (q) => ({
    matches: q.includes('reduced-motion') ? reduce : phone,
    addEventListener: () => {}, removeEventListener: () => {},
  })
}

export function setupBrowser() {
  let backend
  beforeEach(() => {
    backend = fakeBackend()
    globalThis.fetch = backend.fetch
    localStorage.clear()
    media()
    Element.prototype.scrollIntoView = vi.fn()
  })
  afterEach(() => { cleanup(); vi.useRealTimers() })
  return () => backend
}
