import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import { History } from '@/judges/History'

type Props = Parameters<typeof History>[0]

function show(check: 'model' | 'contains', stale: boolean, replaced = false) {
  const judge = {
    id: 1,
    reason: 'First',
    frozen: true,
    stale,
    snapshot: { criteria: { rule: 'Unit' }, settings: { rule: { check } } },
  }
  const run = {
    id: 1,
    candidate: 1,
    status: 'interrupted',
    completed: 1,
    total: 2,
    predictions: [],
  }
  const candidates = replaced ? [judge, { ...judge, id: 2 }] : [judge]
  const data = { candidates, runs: [{ ...run, problem: 'It stopped.' }] }
  return renderToStaticMarkup(
    <History
      data={data as unknown as Props['data']}
      state={{ items: [] } as unknown as Props['state']}
      project="trial"
      reveal={() => {}}
      disabled={false}
    />,
  )
}

it('offers to continue a stopped run only when a paid judge still can', () => {
  expect(show('model', false)).toContain('continue with the rest')
  for (const html of [show('model', true), show('contains', false), show('model', false, true)]) {
    expect(html).toContain('It stopped. Finished results are saved.')
    expect(html).not.toContain('continue with the rest')
  }
})
