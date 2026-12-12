import { ImportWizard } from '@/ingest/ImportWizard'
import { ItemsPage } from '@/items/ItemsPage'
import { TraceExplorer } from '@/items/TraceExplorer'
import { Overview } from '@/reports/Overview'
import { ReportPage } from '@/reports/ReportPage'
import { ReviewPage } from '@/review/ReviewPage'
import { Button } from '@/components/ui/button'
import type { IngestAdapter } from '@/ingest/display'
import type { ItemsState } from '@/items/useItems'
import type { Sample } from '@/model'
import type { PracticeControls } from '@/review/usePractice'
import { href, itemsPath, reviewLink, type getRoute } from './navigation'

type Props = {
  route: ReturnType<typeof getRoute>
  sample: Sample
  items: ItemsState
  ingest: IngestAdapter
  practice: PracticeControls
}

export function WorkspacePage({ route, sample, items, ingest, practice }: Props) {
  switch (route.page) {
    case 'items':
      return <ItemsPage state={items} />
    case 'import':
      return <ImportWizard adapter={ingest} workspace={items.workspace} apply={items.apply} />
    case 'trace':
      return (
        <TraceExplorer
          key={JSON.stringify([
            route.item.trace.id,
            route.evidence?.projection?.version,
            route.evidence?.batch,
          ])}
          state={items}
          item={route.item}
          evidence={route.evidence}
          step={route.step}
        />
      )
    case 'judges':
      return <ReportPage key={route.report.id} report={route.report} example={route.example} />
    case 'overview':
      return <Overview sample={sample} report={route.report} />
    case 'review':
      return (
        <ReviewPage
          key={reviewLink(route.item, route.report)}
          route={route}
          sample={sample}
          practice={practice}
        />
      )
    case 'unavailable':
      return (
        <div className="page space-y-5">
          <h1>Example unavailable</h1>
          <Button asChild>
            {sample.reports[0] ? (
              <a href={href('overview', sample.reports[0].id)}>Back to Overview</a>
            ) : (
              <a href={itemsPath}>Back to items</a>
            )}
          </Button>
        </div>
      )
  }
}
