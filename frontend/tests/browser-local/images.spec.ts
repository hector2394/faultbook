import { fileURLToPath } from 'node:url'
import { expect, type Page } from '@playwright/test'
import { checkLayout } from '../browser/checks'
import { test } from './evidence-fixtures'

function example(file: string) {
  return fileURLToPath(new URL('../../../examples/quickstart/images/' + file, import.meta.url))
}

async function generated(page: Page) {
  await page.getByRole('link', { name: 'Images', exact: true }).click()
  await page.getByLabel('Source', { exact: true }).fill('Studio')
  await page.getByLabel('Run ID').fill('Boats')
  await page
    .getByLabel('Original prompt')
    .fill('Draw exactly two red boats. <img src="https://invalid.invalid/x">')
  await page.getByLabel('Prompt group').fill('boats')
  await page.getByLabel('Image files').setInputFiles([example('cove.webp'), example('lake.webp')])
  await page.getByRole('button', { name: 'Import and review' }).click()
  await expect(page.getByRole('button', { name: /^Pass\b/ })).toBeEnabled()
}

test('inspect originals, keep a draft, label, reopen the exact image and undo', async ({
  workspace: { page },
}) => {
  await generated(page)
  const pane = page.getByRole('region', { name: 'Image viewer' })
  const picture = pane.getByRole('img')
  await expect(page.getByText('Draw exactly two red boats.', { exact: false })).toBeVisible()
  expect(await picture.evaluate((img) => img.clientWidth)).toBeLessThan(1440)
  await checkLayout(page)
  await page.keyboard.press('z')
  await expect(picture).toHaveCSS('width', '1440px')
  const box = (await pane.boundingBox())!
  const left = await pane.evaluate((el) => el.scrollLeft)
  await page.mouse.move(box.x + 120, box.y + 100)
  await page.mouse.down()
  await page.mouse.move(box.x + 200, box.y + 100)
  await page.mouse.up()
  await expect.poll(() => pane.evaluate((el) => el.scrollLeft)).toBeLessThan(left)
  await page.mouse.wheel(0, -120)
  await expect.poll(() => picture.evaluate((img) => img.clientWidth)).toBeGreaterThan(1440)
  await page.getByRole('button', { name: 'Fit', exact: true }).click()
  await page.keyboard.press('f')
  const note = page.getByRole('textbox', { name: 'First problem' })
  await expect(note).toBeFocused()
  await note.pressSequentially('Just one boat. z')
  await page.getByRole('link', { name: 'All batches' }).click()
  await expect(note).toHaveValue('Just one boat. z')
  await note.press('Control+Enter')
  await expect(pane.getByRole('img', { name: /lake.webp/ })).toBeVisible()
  await expect(page.getByRole('button', { name: /^Pass\b/ })).toBeEnabled()
  await page.keyboard.press('p')
  await expect(page.getByText('Saved · Pass')).toBeVisible()
  await page.reload()
  await expect(pane.getByRole('img', { name: /lake.webp/ })).toBeVisible()
  await expect(page.getByText('Saved · Pass')).toBeVisible()
  await page.keyboard.press('u')
  await expect(page.getByText('1 done · 0 deferred · 1 untouched', { exact: false })).toBeVisible()
  await page.keyboard.press('d')
  await expect(page.getByText('Saved · Defer')).toBeVisible()
  await page.getByRole('button', { name: 'Previous image' }).click()
  await expect(page.getByText('Just one boat. z').first()).toBeVisible()
  await page.emulateMedia({ colorScheme: 'dark' })
  await page.setViewportSize({ width: 360, height: 800 })
  await checkLayout(page)
})

test('an unavailable original never substitutes another image or enables a verdict', async ({
  workspace: { page },
}) => {
  await generated(page)
  await page.route('**/api/images/*/*/file', (route) => route.fulfill({ status: 404 }))
  await page.reload()
  await expect(page.getByText('The original image could not be opened.')).toBeVisible()
  await expect(page.getByRole('button', { name: /^Pass\b/ })).toBeDisabled()
  await expect(page.getByRole('button', { name: /^Fail\b/ })).toBeDisabled()
  await expect(page.getByRole('button', { name: /^Defer\b/ })).toBeEnabled()
})

test('a stale tab keeps its draft without overwriting the first decision', async ({
  workspace: { page, openTab },
}) => {
  await generated(page)
  const second = await openTab()
  await second.goto(page.url())
  await second.getByRole('button', { name: /^Fail\b/ }).click()
  const note = second.getByRole('textbox', { name: 'First problem' })
  await note.fill('One boat only.')
  await page.getByRole('button', { name: /^Defer\b/ }).click()
  await expect(page.getByRole('img', { name: /lake.webp/ })).toBeVisible()
  await second.getByRole('button', { name: 'Save failure' }).click()
  await expect(second.getByRole('alert')).toContainText('Review changed in another tab')
  await expect(note).toHaveValue('One boat only.')
  await second.getByRole('button', { name: 'Discard' }).click()
  await second.reload()
  await expect(second.getByText('Saved · Defer')).toBeVisible()
})

async function files(page: Page, folder: string, names: string[]) {
  await page.getByLabel('COCO references').setInputFiles(example(folder + 'references.json'))
  await page.getByLabel('COCO predictions').setInputFiles(example(folder + 'predictions.json'))
  await page.getByLabel('Completion records').setInputFiles(example(folder + 'completion.json'))
  await page.getByLabel('Image files').setInputFiles(names.map((name) => example(folder + name)))
}

async function detection(page: Page) {
  await page.getByRole('link', { name: 'Images', exact: true }).click()
  await page.getByRole('button', { name: 'Object detection' }).click()
  await page.getByLabel('Source', { exact: true }).fill('Marina')
  await page.getByLabel('Run ID').fill('harbor-01')
  await files(page, '', ['cove.webp', 'lake.webp', 'harbor.webp'])
  await expect(page.getByLabel('Object class')).toHaveValue('7')
  await checkLayout(page)
  await page.getByRole('button', { name: 'Import and review' }).click()
  await expect(page.getByRole('button', { name: /^Pass\b/ })).toBeEnabled()
}

test('inspect aligned boxes, cycle by keyboard and compare only completed images', async ({
  workspace: { page },
}) => {
  await detection(page)
  const pane = page.getByRole('region', { name: 'Image viewer' })
  const rows = pane.locator('svg g')
  const inspect = page.getByLabel('Inspect a box')
  const reveal = page.getByRole('button', { name: 'Lock labels and reveal' })
  await expect(reveal).toBeDisabled()
  await expect(rows).toHaveCount(3)
  await expect(inspect).not.toContainText('IoU')
  await checkLayout(page)
  async function aligned() {
    const original = (await pane.getByRole('img').boundingBox())!
    // Measure the box coordinates themselves. The painted border extends past each edge.
    const reference = await rows
      .first()
      .locator('rect')
      .first()
      .evaluate((rect: SVGRectElement) => {
        const { x, y, width, height } = rect.getBBox()
        const transform = rect.getScreenCTM()!
        const start = new DOMPoint(x, y).matrixTransform(transform)
        const end = new DOMPoint(x + width, y + height).matrixTransform(transform)
        return { x: start.x, y: start.y, width: end.x - start.x, height: end.y - start.y }
      })
    expect(reference.x - original.x).toBeCloseTo((original.width * 170) / 1440, 1)
    expect(reference.y - original.y).toBeCloseTo((original.height * 310) / 900, 1)
    expect(reference.width).toBeCloseTo((original.width * 330) / 1440, 1)
    expect(reference.height).toBeCloseTo((original.height * 358) / 900, 1)
  }
  await aligned()
  await page.keyboard.press('z')
  await expect(pane.getByRole('img')).toHaveCSS('width', '1440px')
  await aligned()
  await page.keyboard.press('z')
  await page.keyboard.press('o')
  await expect(rows).toHaveCount(1)
  await page.keyboard.press('o')
  await expect(rows).toHaveCount(2)
  await rows.first().hover()
  await expect(page.getByText('Confidence 0.91 · xywh', { exact: false })).toBeVisible()
  await inspect.focus()
  await inspect.selectOption('Prediction9')
  await expect(page.getByText('Confidence 0.81 · xywh', { exact: false })).toBeVisible()
  await inspect.blur()
  await page.keyboard.press('o')
  await expect(rows).toHaveCount(0)
  await page.keyboard.press('o')
  await inspect.focus()
  await inspect.press('r')
  await expect(inspect).toHaveValue('Reference1')
  await expect(page.getByText('Reference 1 · boat · xywh', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: /^Pass\b/ }).click()
  await expect(pane.getByRole('img', { name: /lake.webp/ })).toBeVisible()
  await page.getByRole('button', { name: /^Fail\b/ }).click()
  await page.getByRole('textbox', { name: 'First problem' }).fill('Neither boat has a prediction.')
  await page.getByRole('button', { name: 'Save failure' }).click()
  await expect(reveal).toBeEnabled()
  await expect(page.getByText(/0 untouched · 1 excluded/)).toBeVisible()
  await reveal.click()
  await expect(page.getByText('Missed object', { exact: true })).toBeVisible()
  await expect(page.getByText('Images with a missed object').locator('..')).toContainText('1 of 2')
  await expect(page.getByText(/1 missing evidence/)).toBeVisible()
  await expect(page.getByRole('button', { name: /^Pass\b/ })).toHaveCount(0)
  await page.getByRole('button', { name: 'Previous image' }).click()
  await expect(inspect).toContainText('IoU 0.886')
  await expect(inspect).toContainText('Extra prediction')
  await page.reload()
  await expect(page.getByText('No missed objects')).toBeVisible()
  await page.keyboard.press('f')
  await expect(page.getByRole('textbox', { name: 'First problem' })).toHaveCount(0)
  await page.emulateMedia({ colorScheme: 'dark' })
  await page.setViewportSize({ width: 360, height: 800 })
  await checkLayout(page)
  await page.getByRole('link', { name: 'All batches' }).click()
  await page.getByRole('button', { name: 'Import images' }).click()
  await page.getByRole('button', { name: 'Object detection' }).click()
  await page
    .getByRole('combobox', { name: 'Check', exact: true })
    .selectOption({ label: 'Test · Marina · harbor-01' })
  await expect(page.getByText('Frozen rule')).toBeVisible()
  await checkLayout(page)
  await page.getByLabel('Source', { exact: true }).fill('Marina')
  await page.getByLabel('Run ID').fill('harbor-02')
  await files(page, 'test/', ['inlet.webp'])
  await page.getByRole('button', { name: 'Import and review' }).click()
  await page.getByRole('button', { name: /^Pass\b/ }).click()
  await reveal.click()
  await expect(page.getByText('Test results are aggregate only.', { exact: false })).toBeVisible()
  await expect(page.getByText('Images with a missed object').locator('..')).toContainText('0 of 1')
  await expect(inspect).not.toContainText('IoU')
  await expect(page.getByText('No missed objects')).toHaveCount(0)
  await checkLayout(page)
})
