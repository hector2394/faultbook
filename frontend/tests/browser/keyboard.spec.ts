import type { Locator, Page } from '@playwright/test'
import { checkLayout, expect, test } from './checks'

function tabKey(page: Page) {
  const webkit = page.context().browser()?.browserType().name() === 'webkit'
  return webkit && process.platform === 'darwin' ? 'Alt+Tab' : 'Tab'
}

async function tabTo(page: Page, target: Locator) {
  for (let i = 0; i < 30; i++) {
    await page.keyboard.press(tabKey(page))
    if (await target.evaluate((node) => node === document.activeElement)) break
  }
  await expect(target).toBeFocused()
  expect(await target.evaluate((node) => getComputedStyle(node).outlineStyle)).not.toBe('none')
}

test('keyboard-only journey and commands stay usable offline', async ({ page, context }) => {
  await page.goto('/')
  await page.evaluate(() => document.fonts.ready)
  const requests: string[] = []
  page.on('request', (request) => requests.push(request.url()))
  await context.setOffline(true)
  await tabTo(page, page.getByRole('link', { name: 'Review trace' }))
  await page.keyboard.press('Enter')
  await expect(page.getByText('[]', { exact: true })).toBeVisible()
  await page.keyboard.press('e')
  await expect(page.getByText(/Binder error:/)).toBeVisible()
  await tabTo(page, page.getByRole('button', { name: 'Inspect call 2' }))
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: /02 run_sql/ })).toBeFocused()
  await tabTo(page, page.getByRole('main').getByRole('link', { name: 'Overview' }))
  await page.keyboard.press('Enter')
  await expect(page.getByText('Human only')).toBeVisible()
  await tabTo(page, page.getByRole('link', { name: 'Judge report' }))
  await page.keyboard.press('Enter')
  await expect(page.getByText('Development disagreement')).toBeVisible()
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await page.keyboard.press('Control+k')
  const search = page.getByRole('textbox')
  await expect(search).toBeFocused()
  await page.keyboard.type('try-003')
  await page.keyboard.press(tabKey(page))
  await page.keyboard.press('Enter')
  await expect(page.getByText('Unlabeled')).toBeVisible()
  await page.keyboard.press('p')
  await expect(page.getByText(/1 of 4 reviewed/)).toBeVisible()
  expect(requests).toEqual([])
})

test('theme override, narrow reflow and dialogs', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 540 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Theme, system' }).click()
  await page.getByRole('menuitemradio', { name: 'Dark' }).click()
  await expect(page.locator('html')).toHaveCSS('color-scheme', 'dark')
  await checkLayout(page)
  await page.getByRole('button', { name: /Rubric/ }).click()
  await expect(page.getByRole('dialog')).toContainText('correct number')
  await checkLayout(page)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: /Rubric/ })).toBeFocused()
  await page.getByText('Review trace').click()
  await page.getByRole('link', { name: 'Practice' }).click()
  await expect(page.getByText('Unlabeled')).toBeVisible()
  await checkLayout(page)
  await page.getByRole('button', { name: 'Theme, dark' }).click()
  await page.getByRole('menuitemradio', { name: 'Light' }).click()
  await expect(page.locator('html')).toHaveCSS('color-scheme', 'light')
})
