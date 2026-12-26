import { expect, type Route } from '@playwright/test'
import { createMode, test, uploadEvidence } from './evidence-fixtures'

test('review finishes untouched traces first and undo restores the latest decision across filters', async ({
  workspace: { page },
}) => {
  await uploadEvidence(
    page,
    'readings.jsonl',
    ['A', 'B', 'C'].map((run) => ({
      input: 'Meter ' + run,
      result: '8',
      run,
    })),
  )
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  const heading = page.getByRole('heading', { name: /^Trace #/ })
  const first = await heading.innerText()
  await page.setViewportSize({ width: 320, height: 280 })
  await page.getByRole('button', { name: 'Jump to decision' }).click()
  await page.getByRole('button', { name: /^Defer/ }).click()
  const pass = page.getByRole('button', { name: /^Pass/ })
  await expect(page.getByText('0 done · 1 deferred · 2 untouched')).toBeVisible()
  await expect(heading).not.toHaveText(first)
  const evidence = page.getByRole('region', { name: 'Execution details' })
  await expect(evidence).toBeFocused()
  await expect(page.getByRole('link', { name: 'Items', exact: true })).toBeInViewport()
  await pass.click()
  await expect(page.getByText('1 done · 1 deferred · 1 untouched')).toBeVisible()
  await expect(page.getByText('3 / 3', { exact: true })).toBeVisible()
  const last = await heading.innerText()
  await pass.click()
  await expect(heading).toHaveText(first)
  await expect(page.getByText('Saved · Defer')).toBeVisible()
  const filter = page.getByLabel('Review status')
  await filter.selectOption('Done')
  await expect(page.getByText('1 / 2', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: /Undo last label/ }).click()
  await expect(filter).toHaveValue('All')
  await expect(heading).toHaveText(last)
  await expect(page.getByText('1 done · 1 deferred · 1 untouched')).toBeVisible()
  await expect(evidence).toBeFocused()
})

for (const issue of ['a busy queue', 'a lost connection']) {
  test(`Review and its only trace can retry after ${issue} without reloading or saving`, async ({
    workspace: { page },
  }) => {
    await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8' })
    const busy = issue === 'a busy queue'
    const fail = (route: Route) =>
      busy ? route.fulfill({ status: 503, json: { detail: 'project_busy' } }) : route.abort()
    await page.route('**/api/review', fail, { times: 2 })
    await page.route('**/api/items/*', fail, { times: 1 })
    const requests: string[] = []
    page.on('request', (request) => {
      if (request.isNavigationRequest()) requests.push('reload')
      if (request.url().endsWith('/api/review')) requests.push(request.postDataJSON().kind)
    })
    await page.getByRole('link', { name: 'Review', exact: true }).click()
    const alert = page.getByRole('alert')
    const waiting = 'Another save is still running'
    const retry = page.getByRole('button', { name: 'Try again' })
    for (let attempt = 0; attempt < 2; attempt++) {
      await expect(alert).toContainText(busy ? waiting : 'Could not open review')
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      await expect(retry).toBeVisible()
      await expect(retry).toBeFocused()
      const request = page.waitForRequest('**/api/review')
      await page.keyboard.press('Enter')
      await request
    }
    await expect(page.getByRole('heading', { name: /^Trace #/ })).toBeVisible()
    await expect(alert).toContainText(busy ? waiting : 'Could not load this trace')
    await expect(page.getByRole('button', { name: /^Pass/ })).toHaveCount(0)
    await expect(retry).toBeFocused()
    await page.keyboard.press('p')
    await page.keyboard.press('Enter')
    await expect(page.getByText('Meter', { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: /^Pass/ })).toBeEnabled()
    await expect(page.getByText('0 done · 0 deferred · 1 untouched')).toBeVisible()
    expect(requests).toEqual(['open', 'open', 'open'])
  })
}

test('an expired link or a changed project needs fresh access before retrying', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8' })
  const review = page.getByRole('link', { name: 'Review', exact: true })
  const retry = page.getByRole('button', { name: 'Try again' })
  await page.route('**/api/review', (route) => route.fulfill({ status: 401 }), { times: 1 })
  await review.click()
  await expect(page.getByRole('alert')).toContainText('Open the private access link')
  await expect(retry).toHaveCount(0)
  await page.getByRole('link', { name: 'Back to Items' }).click()
  await page.route('**/api/items/*', (route) =>
    route.fulfill({ status: 409, json: { detail: 'project_changed' } }),
  )
  await review.click()
  await expect(page.getByRole('alert')).toContainText('project changed')
  await expect(retry).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Pass/ })).toHaveCount(0)
})

test('moving past a stalled trace cancels its request and only enables the new verdict', async ({
  workspace: { page },
}) => {
  await uploadEvidence(
    page,
    'readings.jsonl',
    ['A', 'B', 'C'].map((run) => ({
      input: 'Meter ' + run,
      result: '8',
      run,
    })),
  )
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  const pass = page.getByRole('button', { name: /^Pass/ })
  await expect(pass).toBeEnabled()
  let stalled: Route | undefined
  await page.route(
    '**/api/items/*',
    (route) => {
      stalled = route
    },
    { times: 1 },
  )
  const next = page.getByRole('button', { name: 'Next trace' })
  await next.click()
  await expect.poll(() => !!stalled).toBe(true)
  await expect(pass).toHaveCount(0)
  await page.keyboard.press('p')
  await next.click()
  await expect(page.getByText('3 / 3', { exact: true })).toBeVisible()
  await expect(pass).toBeEnabled()
  await expect.poll(() => stalled?.request().failure()).toBeTruthy()
  await expect(page.getByText('0 done · 0 deferred · 3 untouched')).toBeVisible()
  await pass.click()
  await expect(page.getByText('1 done · 0 deferred · 2 untouched')).toBeVisible()
})

test('a busy trace read explains the delay without allowing an unseen verdict', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8' })
  await page.route('**/api/items/*', (route) =>
    route.fulfill({ status: 503, json: { detail: 'project_busy' } }),
  )
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Another save is still running')
  await page.keyboard.press('p')
  await expect(page.getByText('0 done · 0 deferred · 1 untouched')).toBeVisible()
  await page.unroute('**/api/items/*')
  await page.reload()
  await expect(page.getByText('Meter', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: /^Pass/ })).toBeEnabled()
})

test('a failed phone save stays visible with the draft and retry saves once', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', {
    input: 'Meter',
    run: 'one',
    result: 'Reading\n'.repeat(80),
  })
  await page.setViewportSize({ width: 360, height: 640 })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: 'Jump to decision' }).click()
  await page.getByRole('button', { name: /^Fail\b/ }).click()
  const note = page.getByLabel('First problem')
  await note.fill('No unit shown')
  await page.route('**/api/review', (route) =>
    route.fulfill({ status: 503, json: { detail: 'project_busy' } }),
  )
  const save = page.getByRole('button', { name: 'Save failure' })
  await save.click()
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('Another save is still running')
  await expect(alert).toBeInViewport()
  await expect(save).toBeInViewport()
  await expect(note).toHaveValue('No unit shown')
  await expect(page.getByText('0 done · 0 deferred · 1 untouched')).toBeVisible()
  await page.unroute('**/api/review')
  await save.click()
  await expect(alert).toHaveCount(0)
  await expect(page.getByText('Saved · Fail')).toBeVisible()
  await expect(page.getByText('Review history (1)')).toBeVisible()
})

test('discarding a failure revision restores the saved label and unlocks navigation', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: /^Pass/ }).click()
  const reason = page.getByLabel('Reason for revision')
  await reason.fill('Check the unit')
  await page.getByRole('button', { name: /^Fail\b/ }).click()
  await page.getByLabel('First problem').fill('Missing units')
  await page.getByRole('button', { name: 'Discard' }).click()
  await expect(page.getByRole('complementary', { name: 'Review decision' })).toBeFocused()
  await expect(reason).toHaveValue('')
  await expect(page.getByLabel('Review status')).toBeEnabled()
  await expect(page.getByText('Saved · Pass')).toBeVisible()
  await expect(page.getByText('Review history (1)')).toBeVisible()
  await page.getByRole('button', { name: /^Fail\b/ }).click()
  await expect(page.getByLabel('First problem')).toHaveValue('')
})

test('an unfinished revision blocks undo and switching rubrics until cleared', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Failure modes' }).click()
  await page.getByRole('button', { name: /^Present/ }).click()
  const reason = page.getByLabel('Reason for revision')
  await reason.fill('Check the unit')
  await reason.blur()
  const undo = page.getByRole('button', { name: /Undo last label/ })
  await expect(undo).toBeDisabled()
  await expect(page.getByLabel('Active rubric')).toBeDisabled()
  await expect(page.getByLabel('Review status')).toBeDisabled()
  await page.keyboard.press('u')
  await expect(reason).toHaveValue('Check the unit')
  await reason.clear()
  await expect(page.getByLabel('Active rubric')).toBeEnabled()
  await reason.fill('Check the unit again')
  await page.getByRole('button', { name: 'Discard' }).click()
  await expect(reason).toHaveValue('')
  await expect(page.getByLabel('Active rubric')).toBeEnabled()
  await undo.click()
  await expect(page.getByText('0 done · 0 deferred · 1 untouched')).toBeVisible()
})
