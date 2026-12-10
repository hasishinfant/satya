import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

let errors
test.beforeEach(async ({ page }) => {
  errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
})
test.afterEach(() => expect(errors).toEqual([]))

test('analysing a stock shows the flow, the verdict, its range and scenarios', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /^Analyse/ }).first().click()
  await expect(page.getByRole('heading', { name: 'Evidence Flow' })).toBeVisible()
  const verdict = page.getByRole('complementary', { name: 'Verdict' })
  await expect(verdict.getByText(/probability that .* beats the NIFTY 50/)).toBeVisible()
  await expect(verdict.getByText(/Likely range \d+%–\d+%/)).toBeVisible()
  await expect(verdict.getByRole('group', { name: /Scenarios/ }).locator('.scenario')).toHaveCount(3)
  await expect(page.locator('.flow .node')).not.toHaveCount(0)
  await expect(page.locator('.particle').first()).toBeAttached()
})

test('a poisoned document from the feed is stopped at the Gatekeeper', async ({ page }) => {
  await page.goto('/?t=RELIANCE')
  await expect(page.getByRole('heading', { name: 'Evidence Flow' })).toBeVisible()
  await page.getByRole('button', { name: /News feed/ }).click()
  await page.getByRole('button', { name: 'Poisoned document' }).click()
  await expect(page.getByRole('list', { name: 'Items in the feed' })).toContainText('F1')
  await page.getByRole('button', { name: /Re-run .* with this news/ }).click()
  await expect(page.locator('.flow .node', { hasText: 'Quarantined' })).toBeVisible()
  await expect(page.locator('.tile', { hasText: 'Blocked' }).locator('.num')).toHaveText('1')
})

test('clicking a flow node jumps to the evidence behind it', async ({ page }) => {
  await page.goto('/?t=TCS')
  await expect(page.locator('.flow-panel:not(.is-live)')).toBeVisible()  // the finished flow, not the build-up
  await page.locator('.flow-panel:not(.is-live) .flow .node', { hasText: 'Accepted' }).getByText('Accepted').click()
  const item = page.locator('[id^="ev-"]:focus')  // the first item behind that node, scrolled to and focused
  await expect(item).toBeVisible()
  await expect(item).toBeInViewport()
})

test('no moving evidence when the user prefers reduced motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/?t=INFY')
  await expect(page.getByRole('heading', { name: 'Evidence Flow' })).toBeVisible()
  await expect(page.locator('.particles')).toBeHidden()
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })

  test('long sections start folded and a citation chip unfolds the evidence it points to', async ({ page }) => {
    await page.goto('/?t=HDFCBANK')
    const evidence = page.locator('details.fold', { hasText: 'Evidence used' })
    await expect(evidence).not.toHaveAttribute('open', '')
    await expect(page.getByRole('heading', { name: "Judge's thesis" })).toBeVisible()  // the key reasoning stays open
    const thesis = page.locator('section.card', { has: page.getByRole('heading', { name: "Judge's thesis" }) })
    await thesis.locator('.cite').first().click()
    await expect(evidence).toHaveAttribute('open', '')
    await expect(page.locator('[id^="ev-"]:focus')).toBeInViewport()
  })

  test('the page never scrolls sideways', async ({ page }) => {
    await page.goto('/?t=TCS')
    await expect(page.locator('.flow-panel:not(.is-live)')).toBeVisible({ timeout: 20000 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  })
})

test('the paper portfolio takes a sized position when there is an edge', async ({ page }) => {
  await page.goto('/?t=TCS')
  const card = page.locator('.card', { hasText: 'Paper portfolio' }).first()
  await expect(card).toBeVisible()
  await expect(card.locator('tbody tr').first()).toContainText(/Held \(paper\)|stays in cash/)
})

test('the paper-trade ledger is kept in the browser and sent back on every visit', async ({ page }) => {
  await page.goto('/')
  await page.evaluate(() => localStorage.setItem('satya:ledger', JSON.stringify({
    cash: 985000, realised: 0, costs: 15, holdings: [{ ticker: 'KEPT.NS', qty: 10, avg_price: 1500, stop: 1380, last_price: 1500 }],
    trades: [{ at: '2026-12-10T10:00:00+00:00', ticker: 'KEPT.NS', side: 'BUY', qty: 10, price: 1500, value_inr: 15000, cost_inr: 15, why: 'new position' }],
  })))
  const sent = page.waitForRequest((r) => r.url().endsWith('/api/portfolio'))
  await page.reload()
  expect(JSON.parse((await sent).postData()).ledger.holdings[0].ticker).toBe('KEPT.NS')
  await expect(page.getByRole('heading', { name: 'Paper trades' })).toBeVisible()
  await expect(page.getByRole('table', { name: /Paper trade ledger/ })).toContainText('KEPT.NS')
  await page.getByRole('button', { name: 'Reset paper trades' }).click()
  await expect(page.getByRole('heading', { name: 'Paper trades' })).toBeHidden()
  expect(JSON.parse(await page.evaluate(() => localStorage.getItem('satya:ledger'))).trades).toEqual([])
})

test('the whole rendered page is text and line icons, with no emoji', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /^Analyse/ }).first().click()
  await expect(page.locator('.flow-panel:not(.is-live)')).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'How it works' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  const text = await page.locator('body').innerText()
  expect(text).not.toMatch(/\p{Extended_Pictographic}|\p{Emoji_Presentation}/u)
  await expect(page.locator('svg.icon').first()).toBeVisible()
  await dialog.getByRole('button', { name: 'Close' }).click()
  await expect(dialog).toBeHidden()
})

test('How it works walks a new user through the journey and starts it', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'How it works' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.locator('.journey-steps li')).toHaveCount(7)
  await expect(dialog.locator('.journey-steps li.done')).toHaveCount(0)
  await dialog.getByRole('button', { name: 'Start with Reliance' }).click()
  await expect(page.locator('.flow-panel:not(.is-live)')).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'How it works' }).click()
  await expect(dialog.locator('.journey-steps li.done')).toHaveCount(3)  // picked, saw the flow, read the verdict
  await dialog.getByRole('button', { name: 'Try a news shock' }).click()
  await expect(page.getByRole('dialog', { name: 'News feed' })).toBeVisible()
})

test('the paper portfolio still loads after more than 30 stocks have been analysed', async ({ page }) => {
  await page.goto('/?t=TCS')
  await expect(page.locator('.flow-panel:not(.is-live)')).toBeVisible({ timeout: 20000 })
  await page.evaluate(() => {  // 35 stored positions: more than the server accepts in one request
    const one = Object.values(JSON.parse(localStorage.getItem('satya:positions')))[0]
    const many = Object.fromEntries(Array.from({ length: 35 }, (_, i) => [`S${i}.NS`, { ...one, ticker: `S${i}.NS` }]))
    localStorage.setItem('satya:positions', JSON.stringify(many))
  })
  const answer = page.waitForResponse((r) => r.url().endsWith('/api/portfolio'))
  await page.reload()
  expect((await answer).status()).toBe(200)
})

test('no serious or critical accessibility issues (axe-core, WCAG 2.1 AA)', async ({ page }) => {
  await page.goto('/?t=RELIANCE')
  await expect(page.locator('.flow-panel:not(.is-live)')).toBeVisible()  // the finished result, not a loading state
  const { violations } = await new AxeBuilder({ page }).options({ preload: false }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  const serious = violations.filter((v) => ['serious', 'critical'].includes(v.impact))
  expect(serious.map((v) => `${v.id}: ${v.help} ${v.nodes.map((n) => n.html.slice(0, 160)).join(" | ")}`)).toEqual([])
})

test('drawers keep keyboard focus inside and return it to the button that opened them', async ({ page }) => {
  await page.goto('/')
  const opener = page.getByRole('button', { name: /News feed/ })
  await opener.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'News feed' })
  await expect(dialog).toBeVisible()
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press('Tab')
    expect(await dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true)
  }
  for (let i = 0; i < 5; i++) {
    await page.keyboard.press('Shift+Tab')
    expect(await dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true)
  }
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(opener).toBeFocused()
})

test('the verdict shows how the forecast was reached, adding up to the final number', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /^Analyse/ }).first().click()
  const verdict = page.getByRole('complementary', { name: 'Verdict' })
  const ladder = verdict.getByRole('region', { name: /How Satya got to \d+%/ })
  await expect(ladder).toBeVisible()
  const items = ladder.getByRole('listitem')
  await expect(items.first()).toContainText('Starting point: no edge')
  await expect(items.first()).toContainText('50%')
  await expect(items.last()).toContainText('Final forecast')
  const final = await verdict.locator('.kpi .sr-only').textContent()
  await expect(items.last()).toContainText(final.trim())
  await expect(ladder.getByText('Statistical model', { exact: true })).toBeVisible()
})

test('the strict CSP blocks nothing the app needs: no inline styles or scripts', async ({ page }) => {
  await page.addInitScript(() => {
    window.__csp = []
    document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`))
  })
  const res = await page.goto('/?t=RELIANCE')
  expect(res.headers()['content-security-policy']).not.toContain('unsafe-inline')
  await expect(page.locator('.flow-panel:not(.is-live)')).toBeVisible()
  // React's inline style changes: hovering lights a path, and the drawer opens and closes
  await page.locator('.flow-panel:not(.is-live) .flow .node', { hasText: 'Accepted' }).getByText('Accepted').hover()
  await page.getByRole('button', { name: /News feed/ }).click()
  await page.keyboard.press('Escape')
  expect(await page.evaluate(() => window.__csp)).toEqual([])
})
