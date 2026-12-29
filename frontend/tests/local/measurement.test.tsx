import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import { describeRule } from '@/judges/blind/BlindReport'
import { Configuration, initial, type Settings } from '@/judges/Settings'

it('presents the optional measurement check with fixed evidence and the same blind label', () => {
  const value: Settings = {
    ...initial,
    rule: { check: 'measurement' },
    fields: ['input', 'answer', 'tool_results'],
  }
  const html = renderToStaticMarkup(
    <Configuration value={value} models={[]} change={() => undefined} />,
  )
  expect(html).toContain(`value="measurement" selected="">${describeRule(value.rule)}</option>`)
  expect(html).toContain('{input} {answer}')
  expect(html).not.toContain('type="checkbox"')
  expect(html).not.toContain('Allowed errors')
})
