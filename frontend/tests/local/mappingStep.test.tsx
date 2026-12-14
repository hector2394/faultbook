import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import type { SavedMapping } from '@/local/api'
import { MappingStep } from '@/local/MappingStep'

const saved: SavedMapping = {
  revision: 'invented-revision',
  version: 3,
  paths: { input: '/prior/input', response: '/prior/response' },
  compatible: true,
  new_fields: 5,
}

function renderOffer(offer: SavedMapping | null) {
  return renderToStaticMarkup(
    <MappingStep offer={offer} disabled={false} validated={false} onValidate={async () => {}} />,
  )
}

it('does not fill or validate the manual mapping merely because a saved one is offered', () => {
  const html = renderOffer(saved)
  expect(html).toContain('Saved mapping, version 3')
  expect(html).toContain('Use saved mapping')
  expect(html).toContain('Synthetic JSON template')
  expect(html).not.toContain('/prior/response')
  expect(html).not.toContain('invented-revision')
})

it('shows only structural counts when a saved mapping is not compatible', () => {
  const html = renderOffer({ ...saved, compatible: false })
  expect(html).toContain('The saved mapping is not compatible with this file.')
  expect(html).toContain('New field occurrences: 5.')
  expect(html).toContain('Synthetic JSON template')
  expect(html).not.toContain('Use saved mapping')
  expect(html).not.toContain('/prior/response')
  expect(html).not.toContain('invented-revision')
})
