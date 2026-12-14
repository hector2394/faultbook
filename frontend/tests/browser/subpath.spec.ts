import { checkLayout, expect, test } from './checks'
import { projectSite } from './sitePaths'

test.use({ baseURL: projectSite.href })

test('project-subpath evidence stays exact and the static import remains offline-only', async ({
  page,
  context,
}) => {
  await page.goto('./')
  await expect(page.getByText('Fictional data', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Review trace' }).click()
  await expect(page.getByRole('heading', { name: 'dev-042', exact: true })).toBeVisible()
  await expect(page).toHaveURL(projectSite.href + '#/review/evidence/dev-042')
  await expect(page.getByText('[]', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Human review Fail' })).toBeVisible()
  await checkLayout(page)

  await page.getByText('Compare other run', { exact: true }).click()
  await expect(page.getByRole('heading', { name: 'dev-043', exact: true })).toBeVisible()
  const pairedLink = page.url()
  expect(pairedLink).toBe(projectSite.href + '#/review/evidence/dev-043')
  await page.reload()
  await expect(page).toHaveURL(pairedLink)
  await expect(page.getByRole('heading', { name: 'dev-043', exact: true })).toBeVisible()
  await expect(page.getByText(/"unit": "MWh"/)).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Human review Pass' })).toBeVisible()

  for (const hash of [
    '#/review/unknown-mode/dev-042',
    '#/review/evidence/not-in-sample',
    '#/review/tool/dev-042',
    '#/review/evidence/reserved-audit-placeholder',
  ]) {
    await page.goto('./' + hash)
    await expect(
      page.getByRole('heading', { name: 'Example unavailable', exact: true }),
    ).toBeVisible()
    await expect(page).toHaveURL(projectSite.href + hash)
    await expect(page.getByRole('main')).not.toContainText('42 MWh')
  }

  const requests: string[] = []
  page.on('request', (request) => requests.push(request.url()))
  await context.setOffline(true)
  await page.goto('./#/import')
  await expect(page.getByRole('heading', { name: 'Import examples', exact: true })).toBeVisible()
  await expect(page.getByText('Simulation', { exact: true })).toBeVisible()
  await expect(page.locator('input[type=file]')).toHaveCount(0)
  await expect(page.locator('meta[name=faultbook-mode]')).toHaveCount(0)
  await expect(page.getByRole('navigation', { name: 'Local workspace' })).toHaveCount(0)
  await checkLayout(page)
  expect(requests).toEqual([])
})
