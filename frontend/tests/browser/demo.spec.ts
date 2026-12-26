import { readFileSync } from 'node:fs'
import { checkLayout, expect, test } from './checks'

const project = readFileSync(new URL('../../../pyproject.toml', import.meta.url), 'utf8')
const version = /^version = "(.+)"$/m.exec(project)![1]!

test('a visitor sees who records their address and how to install this version', async ({
  page,
}) => {
  await page.goto('/')
  const about = page.getByRole('complementary', { name: 'About this demo' })
  await expect(about.getByText('GitHub records visitors')).toBeVisible()
  await about.getByText('Install or read the code').click()
  await expect(about.getByText(/^uv tool install/)).toContainText(
    `/v${version}/faultbook-${version}-py3-none-any.whl`,
  )
  await checkLayout(page)
})

test('the banner opens an answer the judge passed and the human failed', async ({ page }) => {
  await page.goto('/#/items')
  await page
    .getByRole('complementary', { name: 'About this demo' })
    .getByRole('link', { name: 'See an answer the judge passed without evidence.' })
    .click()
  await expect(page.getByRole('heading', { name: 'Human review Fail' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Judge Pass' })).toBeVisible()
})

test('review fits a small laptop screen below the banner', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 640 })
  await page.goto('/#/review/evidence/dev-042')
  const transcript = page.getByRole('region', { name: 'Scroll transcript' })
  const install = page.getByText('Install or read the code')
  for (const state of ['closed', 'open']) {
    if (state === 'open') await install.click()
    await expect(transcript, `install section ${state}`).toBeInViewport({ ratio: 1 })
    const hidden = await page.evaluate(
      () => document.documentElement.scrollHeight - window.innerHeight,
    )
    expect(hidden, `install section ${state}`).toBeLessThanOrEqual(0)
  }
  await page.setViewportSize({ width: 1024, height: 320 })
  await transcript.scrollIntoViewIfNeeded()
  await expect(transcript.getByRole('heading', { name: 'Question' })).toBeInViewport({ ratio: 1 })
  await expect(
    transcript.getByText('How much energy did Beacon Solar generate yesterday?'),
  ).toBeInViewport({ ratio: 1 })
})

test('the example stays on the first phone screen below the banner', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 })
  await page.goto('/')
  await expect(page.getByRole('link', { name: 'Review trace' })).toBeInViewport({ ratio: 1 })
  await page.getByText('Install or read the code').click()
  await checkLayout(page)
})

test('start the exercise from the banner and choose whether to give public feedback', async ({
  page,
}) => {
  await page.goto('/')
  const about = page.getByRole('complementary', { name: 'About this demo' })
  await about.getByRole('link', { name: 'Try two runs yourself' }).click()
  await expect(page).toHaveURL(/#\/review\/evidence\/try-001$/)
  await expect(page.getByRole('heading', { name: 'try-001' })).toBeVisible()
  const feedback = page.getByRole('main').getByRole('link', { name: 'Give feedback on GitHub' })
  await expect(feedback).toHaveCount(0)
  await page.keyboard.press('p')
  await expect(page.getByText(/1 of 4 reviewed/)).toBeVisible()
  await page.keyboard.press('j')
  await expect(page.getByRole('heading', { name: 'try-002' })).toBeVisible()
  await page.keyboard.press('p')
  await expect(page.getByText(/2 of 4 reviewed/)).toBeVisible()
  await expect(feedback).toHaveCount(0)
  await page.getByText('Reveal judge').click()
  await expect(feedback).toHaveAttribute(
    'href',
    'https://github.com/hector2394/faultbook/issues/new?template=review.yml',
  )
  await expect(feedback).toHaveAttribute('rel', /noreferrer/)
  await expect(page.getByText('Use fictional examples only.', { exact: false })).toBeVisible()
  await page.setViewportSize({ width: 375, height: 667 })
  await checkLayout(page)
})
