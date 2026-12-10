import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

// Satya uses drawn line icons (icons.jsx) and plain text, never emoji.
const EMOJI = /\p{Extended_Pictographic}|\p{Emoji_Presentation}/u
const root = new URL('..', import.meta.url).pathname
const files = [
  ...readdirSync(join(root, 'src')).filter((f) => /\.(jsx?|css)$/.test(f) && !f.includes('.test.')).map((f) => join(root, 'src', f)),
  join(root, 'index.html'),
]

describe('no emoji in the UI source', () => {
  it.each(files)('%s', (file) => {
    const hits = readFileSync(file, 'utf8').split('\n')
      .map((line, i) => [i + 1, line]).filter(([, line]) => EMOJI.test(line))
    expect(hits).toEqual([])
  })
})
