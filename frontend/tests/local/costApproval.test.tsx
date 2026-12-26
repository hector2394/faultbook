import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import { CostApproval } from '@/judges/paid/CostApproval'

type Props = Parameters<typeof CostApproval>[0]

function show(requests: number, skipped: number, second?: Partial<Props['quote']>) {
  const quote: Props['quote'] = {
    model: 'gpt-5.4-mini-2026-03-17',
    destination: 'api.openai.com',
    cost_basis: 'Based on token limits.',
    notice: 'Check the retention policy.',
    missing_key: null,
    fields: ['answer'],
    requests,
    skipped,
    likely: requests * 100,
    maximum: requests * 1000,
    token: 'synthetic',
  }
  return renderToStaticMarkup(
    <CostApproval
      api={{} as Props['api']}
      quote={quote}
      second={second ? { ...quote, token: 'other', ...second } : undefined}
      busy={false}
      setPending={() => {}}
      approve={() => {}}
      cancel={() => {}}
    />,
  )
}

it('names everything a request carries', () => {
  const html = show(2, 0)
  for (const part of ['actual answer', 'definition', 'decision rule', 'examples', 'instructions'])
    expect(html).toContain(part)
})

it('records missing evidence without asking for a key or a budget', () => {
  const html = show(0, 3)
  expect(html).toContain('3 traces lack the selected evidence')
  expect(html).toContain('Record the results')
  expect(html).not.toContain('disabled=""')
  expect(html).not.toContain('budget')
  expect(html).not.toContain('api.openai.com')
})

it('blocks even a free request if the other service needs a key', () => {
  const html = show(0, 1, {
    requests: 1,
    skipped: 0,
    model: 'lab/meter:3',
    destination: 'https://judge.test/score',
    missing_key: 'LAB_API_KEY',
  })
  expect(html).toContain('Set LAB_API_KEY')
  expect(html).toContain('https://judge.test/score')
  expect(html).toContain('disabled=""')
  expect(html).not.toContain('api.openai.com')
})
