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


// Hands finished steps on at least `gap` ms apart. A live run's steps are seconds apart and pass straight
// through; a cached answer arrives in one burst and gets spaced out, so the Evidence Flow still builds up.
export function pace(onStage, gap) {
  let chain = Promise.resolve(), last = -Infinity
  return {
    push: (e) => {
      chain = chain.then(async () => {
        if (e.status === 'done') {  // "running" notices go straight on; only finished steps are spaced
          const wait = last + gap - Date.now()
          if (wait > 0) await new Promise((r) => setTimeout(r, wait))
          last = Date.now()
        }
        onStage(e)
      })
    },
    done: () => chain,
  }
}
