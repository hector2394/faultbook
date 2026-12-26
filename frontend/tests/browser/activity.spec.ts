import { checkLayout, expect, test } from './checks'
import { chooseExample, confirmImport, validateFile } from './importFlow'

const storageKey = 'faultbook.demo.activity.v1'

test('practice counts stay off until enabled and never contain the note or verdict', async ({
  page,
}) => {
  await page.goto('/#/review/evidence/try-001')
  const help = page.getByRole('button', { name: 'Help & activity' })
  const saved = () => page.evaluate((key) => localStorage.getItem(key), storageKey)
  await expect(page.getByRole('heading', { name: 'try-001' })).toBeVisible()
  expect(await saved()).toBeNull()
  await help.click()
  await page.getByRole('button', { name: 'Count activity here' }).click()
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await page.keyboard.press('f')
  await page.getByRole('textbox', { name: /Failure note/ }).fill('Fictional private note')
  await page.keyboard.press('Control+Enter')
  await page.keyboard.press('j')
  await expect(page.getByRole('heading', { name: 'try-002' })).toBeVisible()
  await page.keyboard.press('p')
  await page.getByText('Reveal judge').click()
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await chooseExample(page)
  await validateFile(page)
  await confirmImport(page)
  await page.reload()
  await help.click()
  expect(JSON.parse((await saved())!)).toEqual({ loads: 2, practice: 1, reveals: 1, imports: 1 })
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('Judge reveals')
  await expect(dialog).not.toContainText('Fictional private note')
  await page.setViewportSize({ width: 320, height: 640 })
  await checkLayout(page)
  await page.getByRole('button', { name: 'Turn off and erase counts' }).click()
  await page.reload()
  await expect(help).toBeVisible()
  expect(await saved()).toBeNull()
})

test('malformed local storage cannot opt in or display saved text', async ({ page }) => {
  await page.addInitScript(
    (key) => localStorage.setItem(key, '{"loads":1,"private":"old note"}'),
    storageKey,
  )
  await page.goto('/')
  await page.getByRole('button', { name: 'Help & activity' }).click()
  await expect(page.getByRole('alert')).toContainText('Activity counts unavailable')
  await expect(page.getByRole('dialog')).not.toContainText('old note')
  await page.getByRole('button', { name: 'Turn off and erase counts' }).click()
  await expect(page.getByRole('button', { name: 'Count activity here' })).toBeVisible()
})

test('blocked storage keeps practice usable and warns when counting fails', async ({ page }) => {
  await page.addInitScript(() => {
    Storage.prototype.setItem = () => {
      throw new DOMException('Full', 'QuotaExceededError')
    }
  })
  await page.goto('/#/review/evidence/try-001')
  await page.getByRole('button', { name: 'Help & activity' }).click()
  await page.getByRole('button', { name: 'Count activity here' }).click()
  await expect(page.getByRole('alert')).toContainText('Activity counts unavailable')
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await page.keyboard.press('p')
  await expect(page.getByText(/label 1 more run/)).toBeVisible()
})
