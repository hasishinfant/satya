// Streams the analysis as JSON lines ({type:"stage"} per real step, then {type:"result"}).
// If the host buffers the stream, the stages simply arrive together with the result.
export async function readStream(request, onStage) {
  const r = await request
  if (!r.ok || !r.body) throw await failure(r)
  const reader = r.body.getReader(), dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (value) buf += dec.decode(value, { stream: !done })
    if (done) buf += '\n' // a last line without its newline still counts
    const [rest, result] = drain(buf, onStage)
    if (result) return result.data
    buf = rest
    if (done) throw new Error('The connection closed before the analysis finished. Please try again.')
  }
}

async function failure(r) {
  const j = await r.json().catch(() => ({}))
  return new Error(j.detail || `Request failed (${r.status})`)
}

// Handles every complete line in the buffer. Returns what is left over, and the result once it has arrived.
function drain(buf, onStage) {
  let nl
  while ((nl = buf.indexOf('\n')) >= 0) {
    const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1)
    const result = line ? handle(JSON.parse(line), onStage) : null
    if (result) return [buf, result]
  }
  return [buf, null]
}

function handle(e, onStage) {
  if (e.type === 'error') throw new Error(e.detail)
  if (e.type === 'stage') onStage(e)
  return e.type === 'result' ? { data: e.data } : null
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
