// @vitest-environment jsdom
// The parts of the screen the user flows in App.test.jsx do not reach: rare data, phones, motion, keyboard.
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { safeHref, store } from './lib'
import { Portfolio } from './Portfolio'
import { Results } from './Results'
import { clone, fixture, media, setupBrowser } from './test/helpers'
import { Drawer, Fold, Spark, useCountUp } from './ui'
import { Verdict } from './Verdict'

setupBrowser()
const noop = () => {}

describe('drawer', () => {
  function Dialog({ onClose = noop }) {
    return (
      <>
        <button type="button">Opener</button>
        <Drawer title="Panel" open onClose={onClose}><input aria-label="Field" /><button type="button">Last</button></Drawer>
      </>
    )
  }

  it('keeps Tab and Shift+Tab inside and closes from the scrim', () => {
    const onClose = vi.fn()
    render(<Dialog onClose={onClose} />)
    const dialog = screen.getByRole('dialog')
    expect(document.activeElement.id).toBe('drawer-title')
    fireEvent.keyDown(window, { key: 'Tab', shiftKey: true })  // from the heading: wrap to the last control
    expect(document.activeElement.textContent).toBe('Last')
    fireEvent.keyDown(window, { key: 'Tab' })  // from the last control: wrap to the first
    expect(document.activeElement.textContent).toBe('Close')
    within(dialog).getByLabelText('Field').focus()
    fireEvent.keyDown(window, { key: 'Tab' })  // in the middle: the browser moves focus as usual
    expect(document.activeElement.getAttribute('aria-label')).toBe('Field')
    screen.getByText('Opener').focus()
    fireEvent.keyDown(window, { key: 'Tab' })  // focus escaped somehow: bring it back
    expect(within(dialog).getAllByRole('button')).toContain(document.activeElement)
    fireEvent.click(document.querySelector('.scrim'))
    expect(onClose).toHaveBeenCalled()
  })

  it('leaves Tab alone when there is nothing to focus', () => {
    render(<Drawer title="Empty" open onClose={noop} />)
    document.querySelector('.drawer button').remove()
    fireEvent.keyDown(window, { key: 'Tab' })
    expect(document.activeElement.id).toBe('drawer-title')
  })
})

describe('small parts', () => {
  it('folds sections on phones', () => {
    media({ phone: true })
    render(<Fold title="Evidence used" badge={3}><p>body</p></Fold>)
    expect(document.querySelector('details summary').textContent).toBe('Evidence used 3')
  })

  it('draws a falling price in red words', () => {
    render(<Spark series={[110, 100, 90]} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toContain('down from ₹110 to ₹90')
  })

  it('counts up to the probability when motion is allowed', () => {
    media({ reduce: false })
    const frames = []
    window.requestAnimationFrame = (f) => frames.push(f)
    window.cancelAnimationFrame = noop
    let shown
    function Show() { shown = useCountUp(0.7, 100); return null }
    render(<Show />)
    act(() => frames.shift()(performance.now() + 50))
    expect(shown).toBeGreaterThan(0.5)
    expect(shown).toBeLessThan(0.7)
    act(() => frames.shift()(performance.now() + 500))
    expect(shown).toBeCloseTo(0.7)
  })

  it('only links to web pages, and survives storage that throws', () => {
    expect(safeHref('javascript:alert(1)')).toBeNull()
    expect(safeHref('not a url')).toBeNull()
    expect(safeHref('https://rbi.org.in')).toBe('https://rbi.org.in/')
    const get = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('full') })
    expect(store.get('feed', [])).toEqual([])
    expect(() => store.set('feed', [1])).not.toThrow()
    get.mockRestore(); set.mockRestore()
  })
})

describe('verdict', () => {
  it('says when the tested model has an edge, and leaves out missing numbers', () => {
    const res = clone(fixture.rerun)
    res.forecast.tested_edge = { ...res.forecast.tested_edge, edge: 'up', band: [0.55, 0.6], observed: 0.58, n: 1200, interval: [0.55, 0.61] }
    res.price.beta = null
    res.price.idx_r3m = null
    res.forecast.scenarios.cases = [
      { name: 'Bear', excess_return: -0.05, on_1_lakh: -5000, odds: '1 in 4' },
      { name: 'Base', excess_return: 0, on_1_lakh: 0, odds: '1 in 2' },
      { name: 'Bull', excess_return: 0.05, on_1_lakh: 5000, odds: '1 in 4' },
    ]
    res.consistency_check = 'Same evidence, same number.'
    res.rejected = []
    render(<Verdict res={res} onOpen={noop} calib={null} />)
    expect(screen.getByText('Tested edge')).toBeTruthy()
    expect(screen.queryByText('Beta to NIFTY')).toBeNull()
    expect(screen.queryByText('3-month vs NIFTY 50')).toBeNull()
    expect(screen.getByText('Bear').parentElement.className).toBe('scenario down')
    expect(screen.getByText('Base').parentElement.className).toBe('scenario ')
    expect(screen.getByText(/−₹5,000 on ₹1 lakh/)).toBeTruthy()
    expect(screen.getByText(/Consistency check: Same evidence/)).toBeTruthy()
    expect(document.querySelector('.alert')).toBeNull()
  })

  it('puts the most serious blocked item first, even of an unknown kind', () => {
    const res = clone(fixture.rerun)
    res.rejected = [{ ...res.rejected[0], id: 'F9', status: 'NEW_KIND', reason: 'odd' }]
    const onOpen = vi.fn()
    render(<Verdict res={res} onOpen={onOpen} calib={fixture.calibration} />)
    fireEvent.click(screen.getByText(/NEW_KIND · F9: odd/))
    expect(onOpen).toHaveBeenCalledWith('F9')
  })
})

describe('results and portfolio', () => {
  it('shows dropped claims, a debater that failed and one with nothing verified', () => {
    const res = clone(fixture.rerun)
    res.citations.dropped_as_hallucination = [{ agent: 'bull', claim: 'Profit doubled', why: 'not in source' }]
    res.debate.bear = { ...res.debate.bear, error: 'LLM unavailable', arguments: [] }
    res.evidence[0].flags = ['stale']
    res.evidence[0].url = 'javascript:alert(1)'
    render(<Results res={res} onOpen={noop} openId={res.evidence[1].id} />)
    expect(screen.getByText('LLM unavailable')).toBeTruthy()
    expect(screen.getAllByText('No verified arguments.').length).toBeGreaterThan(0)
    expect(screen.getByText(/“Profit doubled”/)).toBeTruthy()
    expect(screen.getByText(/· stale/)).toBeTruthy()
    expect(document.getElementById('ev-' + res.evidence[1].id).className).toBe('hl')
    expect(document.querySelectorAll('a[href^="javascript"]')).toHaveLength(0)
  })

  it('handles no portfolio yet, an empty one, and one without risk history', () => {
    const { container, rerender } = render(<Portfolio p={null} />)
    expect(container.innerHTML).toBe('')
    rerender(<Portfolio p={{ empty: true, message: 'Analyse a stock first.' }} />)
    expect(screen.getByText('Analyse a stock first.')).toBeTruthy()
    const p = clone(fixture.portfolio)
    p.risk = { days: 0 }
    p.notes = []
    p.positions = p.positions.map((x) => ({ ...x, weight: 0, amount_inr: 0, stop_loss: null, why_not: 'no tested edge' }))
    rerender(<Portfolio p={p} />)
    expect(screen.queryByText('Volatility')).toBeNull()
    expect(screen.getAllByText(/Not held: no tested edge/).length).toBe(p.positions.length)
  })

  it('shows the paper-trade ledger, newest first, and resets it', () => {
    const trade = (ticker, side, why) => ({ at: '2026-12-10T10:00:00+00:00', ticker, side, qty: 10, price: 1500, value_inr: 15000, cost_inr: 15, why })
    const ledger = {
      cash: 970000, realised: -1200, costs: 45, holdings: [], value_inr: 994000, pnl_inr: -6000, return: -0.006, unrealised_inr: -4800,
      trades: [trade('OLD.NS', 'BUY', 'new position'), trade('NEW.NS', 'SELL', 'stop-loss hit at 1,380.00')],
      last_trades: [],
    }
    const onReset = vi.fn()
    const { rerender } = render(<Portfolio p={{ ...clone(fixture.portfolio), ledger }} onReset={onReset} />)
    expect(screen.getByText('−₹6,000 (-0.6%)')).toBeTruthy()
    expect(screen.getByText(/No trades this rebalance/)).toBeTruthy()
    const rows = within(screen.getByRole('table', { name: /Paper trade ledger/ })).getAllByRole('row')
    expect(rows[1].textContent).toContain('stop-loss hit')  // newest first
    expect(rows[2].textContent).toContain('OLD.NS')
    fireEvent.click(screen.getByRole('button', { name: 'Reset paper trades' }))
    expect(onReset).toHaveBeenCalled()
    rerender(<Portfolio p={{ empty: true, message: 'Analyse a stock first.', ledger: { ...ledger, last_trades: [ledger.trades[1]] } }} />)
    expect(screen.getByText('This rebalance: 1 trade.', { exact: false })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Reset paper trades' })).toBeNull()
  })

  it('shows the risk numbers and a stress breach', () => {
    const p = clone(fixture.portfolio)
    p.risk = { ...p.risk, days: 120, volatility: 0.18, var_level: 0.95, var_1d_inr: 2100, es_1d_inr: 3000, diversification: null }
    p.stress_tests[0].within_budget = false
    render(<Portfolio p={p} />)
    expect(screen.getByText('Expected shortfall')).toBeTruthy()
    expect(screen.getByText('Breach')).toBeTruthy()
  })
})
