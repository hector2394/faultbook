import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import { StartForm } from '@/judges/blind/StartForm'

const judge = {
  id: 1,
  snapshot: {
    approvals: [],
    check_version: 1,
    output: 'Fictional output',
    criteria: { mode: 1, rubric: 1, definition: 'Unit', rule: 'Unit', passed: 'Yes', failed: 'No' },
    settings: {
      instructions: 'Require the unit',
      fields: ['answer' as const],
      rule: { check: 'contains' as const, text: 'metres', case_sensitive: false },
    },
  },
}

function renderForm(leftOut: { seen: number; held: number; unusable: number }) {
  return renderToStaticMarkup(
    <StartForm
      judge={judge}
      locked={{
        available: 5,
        left_out: leftOut,
        hand_picked: false,
        digest: 'synthetic',
        sources: [],
      }}
      busy={false}
      start={() => undefined}
    />,
  )
}

it('rules out a random draw when an input cannot be tested', () => {
  const html = renderForm({ seen: 0, held: 0, unusable: 1 })
  expect(html).toMatch(/type="checkbox" disabled=""/)
  expect(html).toContain('Left out: 1 with conflicting evidence or no input ID or full input.')
})

it('gives each reason for leaving inputs out without ruling out a random draw', () => {
  const html = renderForm({ seen: 3, held: 2, unusable: 0 })
  expect(html).not.toMatch(/type="checkbox" disabled=""/)
  expect(html).toContain(
    'Left out: 3 already seen or used, 2 in another failure mode&#x27;s open test.',
  )
  expect(renderForm({ seen: 0, held: 0, unusable: 0 })).not.toContain('Left out')
})
