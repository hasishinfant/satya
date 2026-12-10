import { describe, expect, it } from 'vitest'

import { readStream } from './stream'

// A Response whose body arrives in the given chunks (split anywhere, even inside a character).
const respond = (chunks, init = {}) => new Response(new ReadableStream({
  start(c) { chunks.forEach((x) => c.enqueue(typeof x === 'string' ? new TextEncoder().encode(x) : x)); c.close() },
}), { status: 200, ...init })

describe('readStream', () => {
  it('reports each stage, then returns the result, even when lines are split across chunks', async () => {
    const stages = []
    const out = await readStream(Promise.resolve(respond([
      '{"type":"stage","stage":"research","status":"done"}\n{"type":"sta',
      'ge","stage":"screen","status":"done"}\n\n',
      '{"type":"result","data":{"ticker":"TCS.NS"}}',
    ])), (e) => stages.push(e.stage))
    expect(stages).toEqual(['research', 'screen'])
    expect(out).toEqual({ ticker: 'TCS.NS' })
  })

  it('keeps multi-byte characters intact when a chunk ends mid-character', async () => {
    const bytes = new TextEncoder().encode('{"type":"result","data":{"name":"₹ रिलायंस"}}\n')
    const out = await readStream(Promise.resolve(respond([bytes.slice(0, 33), bytes.slice(33)])), () => {})
    expect(out.name).toBe('₹ रिलायंस')
  })

  it('raises the server error from inside the stream', async () => {
    await expect(readStream(Promise.resolve(respond(['{"type":"error","detail":"No price data"}\n'])), () => {}))
      .rejects.toThrow('No price data')
  })

  it('raises the API error detail for a rejected request', async () => {
    const bad = new Response(JSON.stringify({ detail: 'Use an NSE symbol' }), { status: 400 })
    await expect(readStream(Promise.resolve(bad), () => {})).rejects.toThrow('Use an NSE symbol')
  })

  it('says so when the connection closes before the result', async () => {
    await expect(readStream(Promise.resolve(respond(['{"type":"stage","stage":"research"}\n'])), () => {}))
      .rejects.toThrow('closed before the analysis finished')
  })
})
