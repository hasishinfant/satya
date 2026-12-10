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
  await page.locator('.flow .node', { hasText: 'Accepted' }).getByText('Accepted').click()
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
