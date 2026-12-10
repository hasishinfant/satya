// Streams the analysis as JSON lines ({type:"stage"} per real step, then {type:"result"}).
// If the host buffers the stream, the stages simply arrive together with the result.
export async function readStream(request, onStage) {
  const r = await request
  if (!r.ok || !r.body) {
    const j = await r.json().catch(() => ({}))
    throw new Error(j.detail || `Request failed (${r.status})`)
  }
  const reader = r.body.getReader(), dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (value) buf += dec.decode(value, { stream: !done })
    if (done) buf += '\n' // a last line without its newline still counts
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


// The stage events a finished result implies, so a cached (shared) result can replay the same build-up
// of the Evidence Flow as a live run. Mirrors what the server streams.
export function stagesFrom(res) {
  const cited = {}
  for (const r of ['bull', 'bear', 'skeptic']) cited[r] = [...new Set((res.debate[r]?.arguments || []).map((a) => a.evidence_id))]
  const f = res.forecast
  return [
    { stage: 'research', status: 'done', items: res.evidence.length + res.rejected.length, name: res.meta.name,
      sources: new Set([...res.evidence, ...res.rejected].map((e) => e.source)).size,
      evidence: [...res.evidence, ...res.rejected].map((e) => ({ id: e.id, kind: e.kind, origin: e.origin, source: e.source })) },
    { stage: 'screen', status: 'done', accepted: res.evidence.length, blocked: res.rejected.map((r) => ({ id: r.id, status: r.status })) },
    { stage: 'debate', status: 'done', reused: false, cited, dropped: res.citations.dropped_as_hallucination.length,
      arguments: Object.fromEntries(Object.entries(cited).map(([r]) => [r, res.debate[r]?.arguments.length || 0])) },
    { stage: 'judge', status: 'done', probability: f.probability, llm_probability: f.llm_probability, prior: f.statistical_prior },
  ]
}
