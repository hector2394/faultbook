import { fileURLToPath } from 'node:url'
import { expect, type Page } from '@playwright/test'
import { checkLayout } from '../browser/checks'
import { test, uploadEvidence } from './evidence-fixtures'

async function openOutcome(page: Page, width: number) {
  await page.setViewportSize({ width, height: 800 })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  const evidence = page.getByRole('region', { name: 'Execution details' })
  await expect(evidence).toBeFocused()
  await expect(evidence.getByRole('heading', { name: 'Question', exact: true })).toBeInViewport()
  await expect(
    evidence.getByRole('heading', { name: 'Final answer', exact: true }),
  ).toBeInViewport()
  return evidence
}

for (const width of [1360, 360]) {
  test(`Review shows the imported OTLP conversation before tools at ${width}px`, async ({
    workspace: { page },
  }) => {
    await page.getByRole('link', { name: 'Import', exact: true }).click()
    await page.getByRole('textbox', { name: /^Source/ }).fill('meter')
    await page
      .getByLabel('Execution file', { exact: true })
      .setInputFiles(
        fileURLToPath(new URL('../../../examples/quickstart/spans.jsonl', import.meta.url)),
      )
    await page.getByRole('button', { name: 'Check file format' }).click()
    await page.getByRole('button', { name: 'Confirm import' }).click()
    await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible()
    const evidence = await openOutcome(page, width)
    const question = 'How much electricity did the Delta meter record in June?'
    const answer = 'The Delta meter recorded 42 MWh in June.'
    await expect(evidence.getByText(question, { exact: true })).toBeInViewport()
    await expect(evidence.getByText(answer, { exact: true })).toBeInViewport()
    const trace = evidence.getByRole('region', { name: 'Trace evidence' })
    await expect(trace.locator('details[open]')).toHaveCount(0)
    const shown = await evidence.innerText()
    expect(shown).not.toContain('You report meter readings')
    await expect(evidence.getByText('A tool call failed.', { exact: true })).toBeVisible()
    expect(shown).toContain('Retry not confirmed.')
    expect(shown.indexOf(answer)).toBeLessThan(shown.indexOf('Retry not confirmed.'))
    expect(shown.indexOf('Retry not confirmed.')).toBeLessThan(shown.indexOf('Trace evidence'))
    await checkLayout(page)
    await page.keyboard.press('e')
    await expect(trace.getByText(/Unknown column/).first()).toBeVisible()
    await page.keyboard.press('e')
    await expect(trace.locator('details[open]')).toHaveCount(0)
  })

  test(`Review switches JSONL answers without showing the reference at ${width}px`, async ({
    workspace: { page },
  }) => {
    const readings = ['8 MWh', '9 MWh'].map((result, index) => ({
      input: 'Read meter ' + index,
      run: 'meter-' + index,
      result,
      reference: 'Private expected value',
      calls: ['Meter lookup ' + index],
    }))
    await uploadEvidence(page, 'readings.jsonl', readings)
    const evidence = await openOutcome(page, width)
    const index = (await evidence.getByText(readings[0]!.input).isVisible()) ? 0 : 1
    for (const i of [index, 1 - index]) {
      const { input, result, calls } = readings[i]!
      await expect(evidence.getByText(input, { exact: true })).toBeInViewport()
      await expect(evidence.getByText(result, { exact: true })).toBeInViewport()
      await expect(evidence).not.toContainText(readings[1 - i]!.result)
      await expect(evidence).not.toContainText('Private expected value')
      await expect(evidence.getByText(calls[0]!, { exact: true })).toBeVisible()
      const shown = await evidence.innerText()
      expect(shown.indexOf(result)).toBeLessThan(shown.indexOf(calls[0]!))
      if (i === index) await page.keyboard.press('j')
    }
    await checkLayout(page)
    await page.keyboard.press('p')
    await expect(page.getByText('1 done · 0 deferred · 1 untouched')).toBeVisible()
    await expect(evidence.getByText(readings[index]!.result, { exact: true })).toBeVisible()
  })
}
