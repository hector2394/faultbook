import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import { Dialog } from '@/components/ui/dialog'
import { sample } from '@/fixtures/sample'
import { fixture } from '@/ingest/fixture'
import { ImportWizard } from '@/ingest/ImportWizard'
import { Commands } from '@/layout/Commands'
import { getRoute } from '@/layout/navigation'
import { Sidebar } from '@/layout/Sidebar'

it('opens Items and offers import before any reviews or judge reports exist', () => {
  const project = { ...sample, reports: [], development: [], practice: [] }
  expect(getRoute(project, '')).toEqual({ page: 'items' })
  const route = getRoute(project, '#/items')
  const html = renderToStaticMarkup(
    <Dialog>
      <Sidebar route={route} sample={project} close={() => {}} showKeys={() => {}} />
      <Commands sample={project} report={project.reports[0]} />
    </Dialog>,
  )
  expect(html).toContain('#/items')
  expect(html).toContain('#/import')
  expect(html).not.toContain('#/judges/')
  expect(html).not.toContain('#/review/')
})

it.each([
  { examples: [] },
  { sources: [] },
  {
    preview: () => {
      throw new Error('hidden details')
    },
  },
])('offers a safe return when the catalog or preview is unavailable (%#)', (unavailable) => {
  const html = renderToStaticMarkup(
    <ImportWizard
      adapter={{ ...fixture, ...unavailable }}
      workspace={{ items: [], mappings: new Map() }}
      apply={() => {}}
    />,
  )
  expect(html).toContain('Import unavailable')
  expect(html).toContain('#/items')
  expect(html).not.toMatch(/hidden details|Retry|Validate full file/)
})
