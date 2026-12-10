import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { ICON_NAMES, Icon } from './icons'
import { STATUS } from './ui'

const dir = new URL('.', import.meta.url).pathname
const source = readdirSync(dir).filter((f) => f.endsWith('.jsx') && !f.includes('.test.'))
  .map((f) => readFileSync(join(dir, f), 'utf8')).join('\n')
// Every icon name written in the UI: name="x", the quoted results inside name={...} (not the values a
// ternary compares against), the STATUS icon fields and icon: 'x' in step lists.
const used = new Set([
  ...[...source.matchAll(/<Icon name="(\w+)"/g)].map((m) => m[1]),
  ...[...source.matchAll(/<Icon name=\{([^}]+)\}/g)].flatMap((m) => [...m[1].matchAll(/'(\w+)'\s*(?=:|$)/g)].map((q) => q[1])),
  ...Object.values(STATUS).map((s) => s.icon),
  ...[...source.matchAll(/\bicon: '(\w+)'/g)].map((m) => m[1]),
])

describe('icons', () => {
  it.each([...used])('"%s" is in the icon set', (name) => expect(ICON_NAMES).toContain(name))

  it.each(ICON_NAMES)('"%s" draws shapes, follows the text colour and is hidden from screen readers', (name) => {
    const html = renderToStaticMarkup(<Icon name={name} />)
    expect(html).toMatch(/<(path|circle|rect) /)
    expect(html).toContain('stroke="currentColor"')
    expect(html).toContain('aria-hidden="true"')
  })

  it('every icon in the set is used somewhere', () => {
    expect(ICON_NAMES.filter((n) => !used.has(n))).toEqual([])
  })
})
