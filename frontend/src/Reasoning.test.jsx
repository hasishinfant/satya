import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { Reasoning, level, pts } from './Reasoning'

const rows = [
  { kind: 'start', label: 'Starting point: no edge', value: 0.5 },
  { kind: 'factor', label: '3-month mean reversion vs NIFTY', detail: '+2.0 pp vs NIFTY', effect: -0.006 },
  { kind: 'subtotal', label: 'Statistical model', value: 0.494 },
  { kind: 'step', label: 'Outperformed the index', effect: 0.03, evidence_id: 'E2', quote: 'so it outperformed' },
  { kind: 'step', label: 'Momentum may fade', effect: -0.08, evidence_id: 'E1', quote: 'Its 3-month return' },
  { kind: 'subtotal', label: "Judge's view", value: 0.444 },
  { kind: 'blend', label: 'Blended 50/50 with the statistical model', effect: 0.025 },
  { kind: 'final', label: 'Final forecast, rounded', value: 0.47, exact: 0.469 },
]

describe('reasoning waterfall', () => {
  it('formats changes as signed points', () => {
    expect(pts(0.03)).toBe('+3.0 pts')
    expect(pts(-0.08)).toBe('−8.0 pts')
    expect(pts(0)).toBe('+0.0 pts')
  })

  it('keeps one decimal on in-between values so the steps add up', () => {
    expect(level(0.494, 'subtotal')).toBe('49.4%')
    expect(level(0.5, 'start')).toBe('50%')
    expect(level(0.47, 'final')).toBe('47%')
  })

  it('shows every row in order, with a source chip on each cited step', () => {
    const html = renderToStaticMarkup(<Reasoning rows={rows} onOpen={() => {}} />)
    expect(html).toContain('How Satya got to 47%')
    expect(html).toContain('2 cited steps')
    expect(html.match(/<li/g)).toHaveLength(rows.length)
    expect(html.match(/class="cite"/g)).toHaveLength(2)
    expect(html.indexOf('Statistical model')).toBeLessThan(html.indexOf('Outperformed the index'))
    expect(html).toContain('−8.0 pts')
  })

  it('says plainly when the judge had no cited reason to move', () => {
    const html = renderToStaticMarkup(<Reasoning rows={rows.filter((r) => r.kind !== 'step')} onOpen={() => {}} />)
    expect(html).toContain('no cited reason to move')
  })

  it('says which steps were set aside as double counting', () => {
    const html = renderToStaticMarkup(<Reasoning rows={rows} ignored={[{ evidence_id: 'E2', claim: 'x' }]} onOpen={() => {}} />)
    expect(html).toContain('Set aside 1 step citing E2')
    expect(renderToStaticMarkup(<Reasoning rows={rows} onOpen={() => {}} />)).not.toContain('Set aside')
  })

  it('renders nothing without rows', () => {
    expect(renderToStaticMarkup(<Reasoning rows={[]} onOpen={() => {}} />)).toBe('')
  })
})
