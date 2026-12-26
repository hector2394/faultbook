import { checkLayout, expect, test } from './checks'

test('a narrow screen with larger text keeps the demo and theme controls in view', async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 568 })
  await page.goto('/#/overview/evidence')
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible()
  const theme = page.getByRole('button', { name: /^Theme,/ })
  for (const size of ['125%', '200%']) {
    await page.evaluate((size) => {
      document.documentElement.style.fontSize = size
    }, size)
    await checkLayout(page)
    await expect(page.getByText('Fictional data', { exact: true })).toBeInViewport({ ratio: 1 })
    await theme.click()
    await expect(page.getByRole('menuitemradio', { name: 'Dark' })).toBeInViewport({ ratio: 1 })
    await page.keyboard.press('Escape')
    await expect(theme).toBeFocused()
  }
  const menu = page.getByRole('button', { name: 'Open navigation' })
  await menu.press('Enter')
  const close = page.getByRole('button', { name: 'Close dialog' })
  await expect(close).toBeInViewport({ ratio: 1 })
  await page.getByRole('button', { name: /Shortcuts/ }).press('Enter')
  await expect(page.getByRole('dialog', { name: 'Shortcuts' })).toBeVisible()
  await close.click()
  await expect(menu).toBeFocused()
})

test('stacked charts show the actual maximum for the selected mode', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  const plot = page.getByRole('row', { name: /Misses/ })
  await expect(plot.getByText('50%', { exact: true }).last()).toBeVisible({ timeout: 1500 })
  await page.keyboard.press('2')
  await expect(plot.getByText('100%', { exact: true }).last()).toBeVisible()
})

for (const theme of ['light', 'dark'] as const) {
  test(`${theme} report to evidence to selected mode and back`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme })
    await page.goto('/')
    await expect(page.getByText('Fictional data')).toBeVisible()
    await expect(
      page.getByRole('img', { name: /20%, interval unavailable, preset limit 15%/ }),
    ).toBeVisible()
    await expect(page.getByText('Correction withheld')).toBeVisible()
    await page.getByText('Verdict breakdown').click()
    await expect(page.getByRole('table', { name: 'Confusion matrix' })).toBeVisible()
    await checkLayout(page)
    await page.getByRole('link', { name: 'Review trace' }).click()
    await expect(page.getByRole('heading', { name: 'dev-042' })).toBeVisible()
    await expect(page.getByText('[]', { exact: true })).toBeVisible()
    await expect(page.getByText(/No tool result supports/)).toBeVisible()
    await expect(page.getByText(/answer matches the expected/)).toBeVisible()
    await expect(page.getByText('Rubric v1.3')).toBeVisible()
    await page.getByRole('button', { name: /02 run_sql/ }).click()
    await page.getByText('Inspect call 2').click()
    await expect(page.getByRole('button', { name: /02 run_sql/ })).toBeFocused()
    await checkLayout(page)
    await page.getByText('Compare other run').click()
    await expect(page.getByText(/"unit": "MWh"/)).toBeVisible()
    await expect(page.getByText('Beacon Solar generated 42 MWh yesterday.')).toBeVisible()
    await page.reload()
    await expect(page.getByRole('heading', { name: 'dev-043' })).toBeVisible()
    await page.getByRole('main').getByText('Overview').click()
    await expect(page.getByRole('main').locator('[aria-current=true]')).toContainText(
      'Unsupported answer',
    )
    await expect(page.getByText(/72 \/ 400/)).toBeVisible()
    await checkLayout(page)
    await page.getByRole('link', { name: 'Judge report' }).click()
    await expect(page.getByText('Development disagreement')).toBeVisible()
  })
}

test('misleading unit stays selected through the small-screen journey', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('link', { name: 'Misleading unit' }).click()
  await expect(page.getByText('Exceeds limit')).toBeVisible()
  await checkLayout(page)
  await page.getByText('Review trace').click()
  await expect(page.getByText(/"unit": "MW"/)).toBeVisible()
  await expect(page.getByText(/rated capacity of 18 MWh/)).toBeVisible()
  await expect(page.getByText(/Use a desktop/)).toBeVisible()
  await page.getByRole('button', { name: 'Jump to review' }).click()
  const review = page.getByRole('region', { name: 'Review panel' })
  await expect(review).toBeFocused()
  await expect(review.getByRole('heading', { name: 'Misleading unit' })).toBeInViewport()
  await checkLayout(page)
  await page.getByRole('link', { name: 'Overview' }).click()
  await expect(page.getByRole('main').locator('[aria-current=true]')).toContainText(
    'Misleading unit',
  )
  await checkLayout(page)
  await page.getByRole('link', { name: 'Judge report' }).click()
  await expect(page.getByRole('heading', { name: 'Misleading unit' })).toBeVisible()
})

test('navigation between different rubrics keeps the sidebar and return route in sync', async ({
  page,
}) => {
  await page.goto('/#/review/evidence/dev-043')
  await expect(page.getByRole('heading', { name: 'Unsupported answer' })).toBeVisible()
  await page.keyboard.press('j')
  await expect(page.getByRole('heading', { name: 'Misleading unit' })).toBeVisible()
  await expect(
    page.getByRole('navigation', { name: 'Failure modes' }).locator('[aria-current=true]'),
  ).toHaveText('Misleading unit')
  await page.getByRole('main').getByRole('link', { name: 'Overview' }).click()
  await expect(page.getByRole('main').locator('[aria-current=true]')).toContainText(
    'Misleading unit',
  )
  await page.keyboard.press('3')
  await page.getByRole('link', { name: 'Judge report' }).click()
  await expect(page.getByText('Human outcome')).toBeVisible()
  await page.getByRole('link', { name: 'Review trace' }).click()
  await expect(page.getByText(/Binder error:/)).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Human outcome Pass' })).toBeVisible()
})

test('incomplete verdicts show paired counts without claiming reliability', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByText('0 missing', { exact: true })).toBeVisible()
  await expect(page.getByText('4 failed', { exact: true })).toBeVisible()
  await page.getByText('Verdict breakdown').click()
  await expect(page.getByText(/Three empty replies and one invalid verdict/)).toBeVisible()
  const table = page.getByRole('table', { name: /Error rates/ })
  await expect(table.getByText('4 / 20')).toBeVisible()
  await expect(table.getByText('3 / 76')).toBeVisible()
  await expect(table.getByText('Inconclusive')).toHaveCount(2)
  await expect(table.getByText('Unavailable')).toHaveCount(2)
  await expect(table.getByRole('img', { name: /confidence interval/ })).toHaveCount(0)
  await page.keyboard.press('2')
  await expect(
    table.getByRole('img', { name: /60%, 95% confidence interval 26.2%–87.8%, preset limit 20%/ }),
  ).toBeVisible()
  await expect(table.getByText('Exceeds limit')).toBeVisible()
  await expect(table.getByText('Meets limit')).toBeVisible()
})
