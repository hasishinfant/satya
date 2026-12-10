// @vitest-environment jsdom
// The whole app against a fake backend that serves real API responses: the flows a user goes through.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import App from './App'
import { clone, fixture, openStream, stream, setupBrowser } from './test/helpers'

const backend = setupBrowser()
const name = fixture.first.meta.name
const verdictShown = () => screen.findByRole('heading', { name, level: 2 })
const drawer = () => screen.getByRole('dialog')

async function firstRun() {
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: 'Analyse RELIANCE.NS' }))
  await verdictShown()
}

describe('a first look at a stock', () => {
  it('shows each step live, then the verdict, and keeps the memo and position', async () => {
    const live = openStream()
    backend().routes['GET /api/analyze/'] = () => live.response
    render(<App />)
    fireEvent.click((await screen.findAllByRole('button', { name: 'TCS' }))[0])
    expect(backend().calls.at(-1).url).toBe('/api/analyze/TCS.NS')
    expect(screen.getByRole('heading', { name: 'Working on it…' })).toBeTruthy()

    await act(async () => live.send(fixture.stages.slice(0, 4)))  // researched and screened, debate not done
    await screen.findByText('live')
    expect(screen.getByRole('heading', { name: 'Analysing TCS.NS' })).toBeTruthy()
    expect(screen.getByRole('button', { name: /^Debating… / })).toBeTruthy()
    await act(async () => live.send(fixture.stages.slice(4, 6)))  // debated, not yet judged
    expect(screen.getByRole('button', { name: /^Judging… / })).toBeTruthy()
    await act(async () => live.send(fixture.stages.slice(6)))
    expect(screen.queryByRole('button', { name: /^Judging… / })).toBeNull()
    await act(async () => { live.send([{ type: 'result', data: fixture.first }]); live.end() })

    await verdictShown()
    expect(screen.getByText(fixture.first.forecast.statement)).toBeTruthy()
    expect(screen.queryByText(/What changed since run/)).toBeNull()
    expect(screen.getByRole('button', { name: 'Re-run' })).toBeTruthy()
    expect(JSON.parse(localStorage.getItem('satya:memos'))['TEST.NS']).toBe(fixture.first.memo)
    expect(Object.keys(JSON.parse(localStorage.getItem('satya:positions')))).toEqual(['TEST.NS'])
    await screen.findByRole('heading', { name: /^Paper portfolio ·/ })
  })

  it('opens the evidence behind a flow node, by click or keyboard', async () => {
    await firstRun()
    const node = screen.getAllByRole('button', { name: /^Accepted / })[0]
    fireEvent.mouseEnter(node)
    expect(node.getAttribute('class')).toContain(' on')
    fireEvent.mouseLeave(node)
    fireEvent.click(node)
    await waitFor(() => expect(Element.prototype.scrollIntoView).toHaveBeenCalled())
    fireEvent.keyDown(node, { key: 'Enter' })
    fireEvent.keyDown(node, { key: 'a' })
    await waitFor(() => expect(Element.prototype.scrollIntoView).toHaveBeenCalledTimes(2))
  })

  it('runs straight away for a stock named in the link', async () => {
    window.history.pushState({}, '', '/?t=INFY')
    render(<App />)
    await verdictShown()
    expect(backend().calls.some((c) => c.url === '/api/analyze/INFY.NS')).toBe(true)
    window.history.pushState({}, '', '/')
  })

  it('shows the server error when a run fails, and ignores an empty search', async () => {
    const fail = () => new Response(JSON.stringify({ detail: 'Unknown stock' }), { status: 404 })
    backend().routes['GET /api/analyze/'] = fail
    backend().routes['POST /api/analyze/stream'] = fail
    render(<App />)
    const box = await screen.findByRole('combobox', { name: 'NSE stock symbol' })
    fireEvent.change(box, { target: { value: '   ' } })
    fireEvent.submit(box.closest('form'))
    expect(backend().calls.filter((c) => c.url.includes('analyze'))).toHaveLength(0)
    fireEvent.change(box, { target: { value: 'nope' } })
    fireEvent.submit(box.closest('form'))
    expect((await screen.findByRole('alert')).textContent).toBe('Unknown stock')
  })
})

describe('a news shock', () => {
  it('adds a ready-made shock, re-runs with it and says what changed', async () => {
    await firstRun()
    fireEvent.click(screen.getByRole('button', { name: /News feed/ }))
    fireEvent.click(await within(drawer()).findByRole('button', { name: 'Real shock: RBI rate hike' }))
    await within(drawer()).findByText('F1')
    fireEvent.click(within(drawer()).getByRole('button', { name: 'Re-run TEST with this news' }))

    await screen.findByText(/What changed since run #1/)
    const sent = JSON.parse(backend().calls.find((c) => c.url === '/api/analyze/stream').body)
    expect(sent.memo).toBe(fixture.first.memo)
    expect(sent.feed.map((x) => x.id)).toEqual(['F1'])
    expect(screen.getByText(fixture.rerun.change)).toBeTruthy()
    expect(screen.getByText(/1 item · add/)).toBeTruthy()
  })

  it('adds typed news for the whole market, uploads a document and clears the feed', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /News feed/ }))
    const form = within(drawer())
    fireEvent.submit(form.getByPlaceholderText('Headline').closest('form'))
    expect(form.getByRole('alert').textContent).toBe('Add a headline')

    fireEvent.change(form.getByPlaceholderText('Headline'), { target: { value: 'RBI cuts rates' } })
    fireEvent.change(form.getByPlaceholderText(/Body/), { target: { value: 'By 25 bp.' } })
    fireEvent.change(form.getByPlaceholderText(/Source \(/), { target: { value: 'RBI' } })
    fireEvent.change(form.getByPlaceholderText(/https/), { target: { value: 'https://rbi.org.in' } })
    fireEvent.click(form.getByRole('button', { name: 'Whole market' }))
    expect(form.getByRole('button', { name: 'Whole market' }).getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(form.getByRole('button', { name: 'Add to feed' }))
    await form.findByText('F1')
    expect(JSON.parse(backend().calls.at(-1).body)).toMatchObject({ title: 'RBI cuts rates', ticker: 'MARKET', source: 'RBI' })

    const file = new File(['quarterly report'], 'report.txt', { type: 'text/plain' })
    fireEvent.change(document.querySelector('input[type=file]'), { target: { files: [file] } })
    await form.findByText('F2')
    expect(backend().calls.at(-1).body.get('ticker')).toBe('MARKET')

    fireEvent.click(form.getByRole('button', { name: 'Clear feed' }))
    expect(form.queryByText('F1')).toBeNull()
    expect(JSON.parse(localStorage.getItem('satya:feed'))).toEqual([])
  })

  it('shows why the server refused an item', async () => {
    backend().routes['POST /api/feed'] = () => new Response(JSON.stringify({ detail: 'URL must be http(s)' }), { status: 422 })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /News feed/ }))
    fireEvent.change(within(drawer()).getByPlaceholderText('Headline'), { target: { value: 'x' } })
    fireEvent.click(within(drawer()).getByRole('button', { name: 'Add to feed' }))
    expect((await within(drawer()).findByRole('alert')).textContent).toBe('URL must be http(s)')
  })
})

describe('plain words and help', () => {
  it('switches the summary to Hindi and reads it aloud', async () => {
    const speak = vi.fn(), cancel = vi.fn()
    window.speechSynthesis = { speak, cancel }
    window.SpeechSynthesisUtterance = function Utterance(text) { this.text = text }
    await firstRun()
    fireEvent.click(screen.getByRole('button', { name: 'हिंदी' }))
    expect(screen.getByText(fixture.first.explanation.summary_hi).getAttribute('lang')).toBe('hi')
    fireEvent.click(screen.getByRole('button', { name: 'Listen' }))
    expect(speak.mock.calls[0][0]).toMatchObject({ lang: 'hi-IN', text: fixture.first.explanation.summary_hi })
    act(() => speak.mock.calls[0][0].onend())
    fireEvent.click(screen.getByRole('button', { name: 'Listen' }))
    fireEvent.click(screen.getByRole('button', { name: 'Stop reading' }))
    expect(cancel).toHaveBeenCalled()
    delete window.speechSynthesis
  })

  it('explains the journey and starts a run from it; Escape closes the drawer', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'How it works' }))
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'How it works' }))
    fireEvent.click(await within(drawer()).findByRole('button', { name: 'Start with Reliance' }))
    await verdictShown()
    fireEvent.click(screen.getByRole('button', { name: 'How it works' }))
    expect(within(drawer()).getAllByText('Done').length).toBe(3)
    fireEvent.click(await within(drawer()).findByRole('button', { name: 'Try a news shock' }))
    expect(within(drawer()).getByRole('heading', { name: 'News feed' })).toBeTruthy()
  })

  it('reports a degraded run and the guardrail rewrites', async () => {
    const res = clone(fixture.first)
    res.degraded = { message: 'The AI judge is busy, so this forecast is the statistical model alone.' }
    res.guardrails.rewrites = ["rewrote 'guaranteed'"]
    res.cost.reused_debate = true
    backend().routes['GET /api/analyze/'] = () => stream(res)
    await firstRun()
    expect(screen.getByRole('status', { name: '' }).textContent).toContain('AI judge is busy')
    expect(screen.getByText(/guardrail rewrites: rewrote 'guaranteed'/)).toBeTruthy()
    expect(screen.getByText(/previous debate was reused/)).toBeTruthy()
  })
})
