import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { expect } from '@playwright/test'
import { itemLinks, test, uploadEvidence } from './evidence-fixtures'

test('confirm a local command in the terminal and inspect the new attempt in Compare', async ({
  workspace: { page },
  recovery,
}) => {
  await uploadEvidence(page, 'first.jsonl', {
    input: 'Read the total',
    input_id: 'meter',
    run: 'meter-1',
    error: 'timeout',
    calls: ['connect', 'timeout'],
  })
  const [link] = await itemLinks(page, 1)
  await page.getByRole('list', { name: 'Executions' }).getByRole('link').click()
  await page.getByText('Run this input locally').click()
  const key = link?.split('/').pop()
  if (!key || !/^[a-f0-9]{32}$/.test(key)) throw new Error('Missing local item ID')
  await expect(page.getByText('--item ' + key, { exact: false })).toBeVisible()
  const root = new URL('../../../', import.meta.url)
  const receipt = execFileSync(
    'uv',
    [
      'run',
      '--offline',
      '--locked',
      'faultbook',
      'run',
      '--project',
      'recovery',
      '--home',
      recovery.home,
      '--item',
      key,
      '--',
      fileURLToPath(new URL('.venv/bin/python', root)),
      '-I',
      'examples/quickstart/meter.py',
    ],
    { cwd: root, encoding: 'utf8', input: 'RUN\n', timeout: 10000 },
  )
  expect(receipt).toContain('Type RUN')
  expect(receipt).toContain('Saved run-')
  await page.getByRole('link', { name: 'Compare', exact: true }).click()
  await page.getByRole('combobox', { name: 'Before', exact: true }).selectOption({ index: 1 })
  await page.getByRole('combobox', { name: 'After', exact: true }).selectOption({ index: 1 })
  await expect(page.getByRole('button', { name: 'Recovered 1' })).toBeVisible()
  await page.getByText('Compare recorded evidence').click()
  await expect(page.getByText('First changed evidence entry at position 2')).toBeVisible()
  await expect(page.getByText('"42 MWh"', { exact: true })).toBeVisible()
})
