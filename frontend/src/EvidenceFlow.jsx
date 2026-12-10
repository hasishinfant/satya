import { useEffect, useMemo, useState } from 'react'

// One picture of the whole run: where each piece of evidence came from, what the Gatekeeper did with it,
// who used it in the debate, and which way it pushed the forecast. Blocked items stop at the Gatekeeper.
const COLUMNS = ['Source', 'Gatekeeper', 'Reasoning', 'Impact']
const NODES = {
  'src:market': [0, 'Market data', 'info'],
  'src:filing': [0, 'Filings & results', 'info'],
  'src:news': [0, 'News', 'info'],
  'src:user': [0, 'Your feed', 'sand'],
  'gate:ACCEPTED': [1, 'Accepted', 'ok'],
  'gate:HYPE': [1, 'Hype', 'warn'],
  'gate:UNVERIFIED': [1, 'Unverified', 'warn'],
  'gate:COORDINATED': [1, 'Coordinated', 'bad'],
  'gate:QUARANTINED': [1, 'Quarantined', 'bad'],
  'why:bull': [2, 'Bull', 'ok'],
  'why:bear': [2, 'Bear', 'bad'],
  'why:skeptic': [2, 'Skeptic', 'warn'],
  'why:model': [2, 'Statistical model', 'info'],
  'why:none': [2, 'Not cited', 'info'],
  'out:up': [3, 'Raises forecast', 'ok'],
  'out:down': [3, 'Lowers forecast', 'bad'],
  'out:temper': [3, 'Tempers confidence', 'warn'],
  'out:context': [3, 'Context only', 'info'],
}
const ORDER = Object.keys(NODES)
const OUTCOME = { bull: 'out:up', bear: 'out:down', skeptic: 'out:temper' }

const sourceOf = (e) => (e.origin === 'user' ? 'src:user'
  : ['filing', 'fundamentals'].includes(e.kind) ? 'src:filing'
    : e.kind === 'news' ? 'src:news' : 'src:market')

export function buildFlow(res) {
  const links = new Map()
  const items = {}
  const add = (a, b, id) => {
    const key = `${a}>${b}`
    const l = links.get(key) || { source: a, target: b, ids: new Set(), value: 0 }
    l.ids.add(id); l.value += 1
    links.set(key, l)
  }
  for (const e of res.evidence) {
    items[e.id] = { id: e.id, text: e.text, source: e.source, gate: 'Accepted', usedBy: [] }
    add(sourceOf(e), 'gate:ACCEPTED', e.id)
  }
  for (const r of res.rejected) {
    const gate = NODES[`gate:${r.status}`] ? `gate:${r.status}` : 'gate:UNVERIFIED'
    items[r.id] = { id: r.id, text: r.text, source: r.source, gate: NODES[gate][1], usedBy: [] }
    add(sourceOf(r), gate, r.id)
  }
  const cite = (id, why, out, who) => {
    if (!items[id]) return
    add('gate:ACCEPTED', why, id); add(why, out, id)
    if (!items[id].usedBy.includes(who)) items[id].usedBy.push(who)
  }
  for (const role of ['bull', 'bear', 'skeptic']) {
    for (const a of res.debate[role]?.arguments || []) cite(a.evidence_id, `why:${role}`, OUTCOME[role], NODES[`why:${role}`][1])
  }
  for (const c of res.forecast.prior_components || []) {
    if (c.evidence_id && typeof c.effect === 'number' && c.effect !== 0) {
      cite(c.evidence_id, 'why:model', c.effect > 0 ? 'out:up' : 'out:down', 'Statistical model')
    }
  }
  for (const e of res.evidence) if (!items[e.id].usedBy.length) cite(e.id, 'why:none', 'out:context', 'Not cited')
  return { links: [...links.values()], items }
}

const W = 1000, H = 440, TOP = 34, NODE_W = 12, GAP = 16
const X = [24, 300, 560, 800]

function layout(links) {
  const nodes = {}
  for (const id of ORDER) nodes[id] = { id, col: NODES[id][0], label: NODES[id][1], tone: NODES[id][2], in: 0, out: 0, ids: new Set() }
  for (const l of links) {
    nodes[l.source].out += l.value; nodes[l.target].in += l.value
    l.ids.forEach((i) => { nodes[l.source].ids.add(i); nodes[l.target].ids.add(i) })
  }
  const live = ORDER.map((id) => nodes[id]).filter((n) => n.in || n.out)
  live.forEach((n) => { n.value = Math.max(n.in, n.out) })
  const cols = COLUMNS.map((_, c) => live.filter((n) => n.col === c))
  const k = Math.min(...cols.filter((c) => c.length).map((c) => (H - TOP - GAP * (c.length - 1)) / c.reduce((s, n) => s + n.value, 0)))
  cols.forEach((col) => {
    let y = TOP
    col.forEach((n) => { n.x = X[n.col]; n.y = y; n.h = Math.max(n.value * k, 6); y += n.h + GAP })
  })
  // Stack ribbons on each node in the order of the node at the other end, so they cross as little as possible.
  const placed = links.map((l) => ({ ...l, s: nodes[l.source], t: nodes[l.target], w: Math.max(l.value * k, 1.5) }))
  live.forEach((n) => {
    let off = 0
    placed.filter((l) => l.s === n).sort((a, b) => a.t.y - b.t.y).forEach((l) => { l.y0 = n.y + off + l.w / 2; off += l.w })
    off = (n.h - n.in * k) / 2
    placed.filter((l) => l.t === n).sort((a, b) => a.s.y - b.s.y).forEach((l) => { l.y1 = n.y + Math.max(off, 0) + l.w / 2; off += l.w })
  })
  return { nodes: live, links: placed }
}

const tone = (t) => `var(--${t})`

// The impact node that best explains the verdict: where the trace pulse starts.
function verdictNode(nodes, direction) {
  const want = direction === 'outperform' ? 'out:up' : direction === 'underperform' ? 'out:down' : null
  const impact = nodes.filter((n) => n.col === 3 && n.id !== 'out:context')
  return impact.find((n) => n.id === want) || impact.sort((a, b) => b.value - a.value)[0]
}

export default function EvidenceFlow({ res, onOpen, focus, setFocus }) {
  const flow = useMemo(() => buildFlow(res), [res])
  const { nodes, links } = useMemo(() => layout(flow.links), [flow])
  // Once per result: a pulse runs from the verdict back through the evidence that produced it.
  const [trace, setTrace] = useState(null)
  useEffect(() => {
    const start = verdictNode(nodes, res.forecast.direction)
    if (!start) return undefined
    setTrace(start.ids)
    const t = setTimeout(() => setTrace(null), 2600)
    return () => clearTimeout(t)
  }, [nodes, res.forecast.direction])
  const traced = (ids) => trace && [...ids].some((i) => trace.has(i))
  const blocked = res.rejected.length

  const describe = (n) => {
    const ids = [...n.ids]
    return `${n.label}: ${ids.length} item${ids.length === 1 ? '' : 's'} (${ids.slice(0, 8).join(', ')}${ids.length > 8 ? '…' : ''})`
  }
  const lit = (ids) => focus && [...ids].some((i) => focus.has(i))

  return (
    <section className="glass panel flow-panel" aria-labelledby="flow-title">
      <div className="flow-head">
        <div>
          <h2 id="flow-title" className="panel-title">Evidence Flow</h2>
          <p className="muted">How each source reached the forecast. Blocked items stop at the Gatekeeper.</p>
        </div>
        <div className="tiles">
          <div className="tile"><span className="tile-icon" aria-hidden="true">▤</span><div><b>Evidence used</b><small>accepted items</small></div><span className="num">{res.evidence.length}</span></div>
          <div className="tile"><span className="tile-icon bad" aria-hidden="true">✕</span><div><b>Blocked</b><small>kept out</small></div><span className={'num' + (blocked ? ' bad' : '')}>{blocked}</span></div>
          <div className="tile"><span className="tile-icon" aria-hidden="true">↻</span><div><b>Run</b><small>this stock</small></div><span className="num">#{res.run_number}</span></div>
        </div>
      </div>

      <div className="flow-scroll">
        <svg viewBox={`0 0 ${W} ${H + 24}`} className="flow" role="group" aria-label="Evidence flow diagram. A table version follows.">
          <defs>
            {links.map((l, i) => (
              <linearGradient key={i} id={`fl${i}`} gradientUnits="userSpaceOnUse" x1={l.s.x} x2={l.t.x}>
                <stop offset="0" style={{ stopColor: tone(l.s.tone) }} />
                <stop offset="1" style={{ stopColor: tone(l.t.tone) }} />
              </linearGradient>
            ))}
            <filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="6" /></filter>
          </defs>
          {COLUMNS.map((c, i) => <text key={c} x={X[i]} y={14} className="col-label">{c.toUpperCase()}</text>)}

          <g aria-hidden="true">
            {links.map((l, i) => {
              const x0 = l.s.x + NODE_W, x1 = l.t.x, xm = (x0 + x1) / 2
              const on = lit(l.ids)
              return (
                <path key={i} d={`M${x0},${l.y0} C${xm},${l.y0} ${xm},${l.y1} ${x1},${l.y1}`}
                  stroke={`url(#fl${i})`} strokeWidth={l.w} fill="none"
                  className={'ribbon' + (focus ? (on ? ' on' : ' dim') : '') + (!focus && traced(l.ids) ? ' trace' : '')}
                  style={{ animationDelay: `${(2 - l.s.col) * 0.4}s` }}
                  onMouseEnter={() => setFocus(l.ids)} onMouseLeave={() => setFocus(null)} />
              )
            })}
          </g>

          {nodes.map((n) => {
            const on = lit(n.ids)
            const isBlocked = n.col === 1 && n.id !== 'gate:ACCEPTED'
            const labelRight = n.x + NODE_W + 8
            return (
              <g key={n.id} className={'node' + (on ? ' on' : '') + (focus && !on ? ' dim' : '') + (!focus && traced(n.ids) ? ' trace' : '')}
                style={{ '--delay': `${(3 - n.col) * 0.4}s` }} tabIndex={0} role="button"
                aria-label={describe(n) + (isBlocked ? ', blocked before the debate' : '') + '. Press Enter to see the first item.'}
                onMouseEnter={() => setFocus(n.ids)} onMouseLeave={() => setFocus(null)}
                onFocus={() => setFocus(n.ids)} onBlur={() => setFocus(null)}
                onClick={() => onOpen([...n.ids][0])}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen([...n.ids][0]) } }}>
                <title>{[...n.ids].slice(0, 6).map((i) => `${i} · ${(flow.items[i]?.text || '').slice(0, 70)}`).join('\n')}</title>
                {on && <rect x={n.x - 4} y={n.y - 4} width={NODE_W + 8} height={n.h + 8} rx={6} fill={tone(n.tone)} filter="url(#glow)" opacity=".8" />}
                <rect x={n.x} y={n.y} width={NODE_W} height={n.h} rx={4} fill={tone(n.tone)} className="node-bar" />
                {isBlocked && (
                  <g className="block-cap">
                    <circle cx={n.x + NODE_W + 12} cy={n.y + n.h / 2} r={9} />
                    <path d={`M${n.x + NODE_W + 8.5},${n.y + n.h / 2 - 3.5} l7,7 m0,-7 l-7,7`} />
                  </g>
                )}
                <text x={isBlocked ? labelRight + 18 : labelRight} y={n.y + Math.min(n.h / 2, 14) + 4} className="node-label">{n.label}</text>
                <text x={isBlocked ? labelRight + 18 : labelRight} y={n.y + Math.min(n.h / 2, 14) + 20} className="node-count">{n.ids.size}</text>
              </g>
            )
          })}
        </svg>
      </div>

      <div className="legend" aria-hidden="true">
        <b>Status</b>
        <span><i style={{ background: 'var(--ok)' }} />Accepted / raises</span>
        <span><i style={{ background: 'var(--warn)' }} />Hype / unverified</span>
        <span><i style={{ background: 'var(--bad)' }} />Blocked / lowers</span>
        <span><i style={{ background: 'var(--info)' }} />Context</span>
      </div>

      <table className="sr-only">
        <caption>Evidence flow as a table</caption>
        <thead><tr><th scope="col">Item</th><th scope="col">Source</th><th scope="col">Gatekeeper</th><th scope="col">Used by</th></tr></thead>
        <tbody>
          {Object.values(flow.items).map((it) => (
            <tr key={it.id}><td>{it.id}</td><td>{it.source}</td><td>{it.gate}</td><td>{it.usedBy.join(', ') || 'Blocked'}</td></tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
