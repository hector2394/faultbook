import { Workspace } from '@/review/local/Workspace'
import { useEffect, useRef, useState } from 'react'
import { ThemeMenu } from '@/layout/ThemeMenu'
import { Help } from '@/layout/Help'
import { ImportedVerdicts } from './ImportedVerdicts'
import { Regressions } from './regressions/Regressions'
import { CompareRuns } from './compare/CompareRuns'
import type { Compare, WorkspaceConnection } from './api'
import { HistoricalEvidencePage } from './evidence/EvidenceHistory'
import { EvidenceReviewPage } from './evidence/EvidenceReview'
import { DemoReport } from './DemoReport'
import { ImportPage } from './ImportPage'
import { readLocalRoute } from './itemRoutes'
import { ExecutionPage, DemoItems } from './ItemsPage'
import { ItemBrowser, initialSearch } from './ItemBrowser'

export function LocalApp(connection: WorkspaceConnection) {
  const { api, project, mode } = connection
  const [hash, setHash] = useState(window.location.hash)
  const [query, setQuery] = useState(initialSearch)
  const [comparison, setComparison] = useState<Compare>()
  const reviewLocked = useRef(false)
  const main = useRef<HTMLElement>(null)
  const route = readLocalRoute(hash, project, mode)

  useEffect(() => {
    const navigate = () => {
      if (mode === 'local' && window.location.hash.startsWith('#access=')) return
      if (reviewLocked.current) {
        window.history.replaceState(null, '', '#/review')
        return
      }
      if (window.location.hash === '#/import') setQuery(initialSearch)
      setHash(window.location.hash)
      window.scrollTo(0, 0)
      main.current?.focus({ preventScroll: true })
    }
    window.addEventListener('hashchange', navigate)
    setHash(window.location.hash)
    return () => window.removeEventListener('hashchange', navigate)
  }, [mode])

  useEffect(() => {
    const title =
      hash === '#/review' && mode === 'local'
        ? 'Review'
        : route.kind === 'verdicts'
          ? 'Imported verdicts'
          : route.kind === 'regressions'
            ? 'Regression pairs'
            : route.kind === 'compare'
              ? 'Compare runs'
              : route.kind === 'import'
                ? 'Import'
                : route.kind === 'report'
                  ? 'Judge report'
                  : 'Items'
    document.title = title + (mode === 'read-only' ? ' · Read-only demo' : '') + ' · faultbook'
  }, [hash, mode, route.kind])

  if (mode === 'local' && hash === '#/review')
    return <Workspace locked={reviewLocked} api={api} project={project} />

  return (
    <>
      <header className="border-b bg-panel">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center gap-4 px-4 py-3 sm:px-6">
          <span className="font-semibold">faultbook</span>
          <nav
            aria-label={mode === 'local' ? 'Local workspace' : 'Read-only demo menu'}
            className="flex flex-wrap gap-3"
          >
            <a
              className="text-link underline"
              aria-current={route.kind === 'items' ? 'page' : undefined}
              href="#/items"
            >
              Items
            </a>
            {mode === 'local' && (
              <a
                className="text-link underline"
                aria-current={route.kind === 'import' ? 'page' : undefined}
                href="#/import"
              >
                Import
              </a>
            )}
            {mode === 'local' && (
              <a
                className="text-link underline"
                aria-current={route.kind === 'compare' ? 'page' : undefined}
                href="#/compare"
              >
                Compare
              </a>
            )}
            {mode === 'local' && (
              <a
                className="text-link underline"
                aria-current={route.kind === 'regressions' ? 'page' : undefined}
                href="#/regressions"
              >
                Regression pairs
              </a>
            )}
            {mode === 'local' && (
              <a
                className="text-link underline"
                aria-current={route.kind === 'verdicts' ? 'page' : undefined}
                href="#/verdicts"
              >
                Verdicts
              </a>
            )}
            {mode === 'read-only' && (
              <a
                className="text-link underline"
                aria-current={route.kind === 'report' ? 'page' : undefined}
                href="#/report"
              >
                Judge report
              </a>
            )}
            {mode === 'local' && (
              <a className="text-link underline" href="#/review">
                Review
              </a>
            )}
          </nav>
          <span className="ml-auto text-secondary">
            {mode === 'read-only' ? 'Read-only demo' : 'Local project'}
          </span>
          {mode === 'local' && <Help area="local" />}
          <ThemeMenu />
        </div>
      </header>
      <main className="mx-auto max-w-4xl p-4 sm:p-6" tabIndex={-1} ref={main}>
        {mode === 'read-only' && (
          <p className="mb-4 rounded-lg border bg-panel p-3 text-secondary">
            Fictional data only. Imports and decisions are disabled.
          </p>
        )}
        {route.kind === 'items' &&
          (mode === 'local' ? (
            <ItemBrowser api={api} project={project} query={query} update={setQuery} />
          ) : (
            <DemoItems api={api} project={project} />
          ))}
        {mode === 'read-only' && route.kind === 'report' && <DemoReport api={api} />}
        {mode === 'local' && route.kind === 'import' && <ImportPage api={api} project={project} />}
        {mode === 'local' && route.kind === 'compare' && (
          <CompareRuns api={api} project={project} spec={comparison} update={setComparison} />
        )}
        {mode === 'local' && route.kind === 'regressions' && (
          <Regressions api={api} project={project} />
        )}
        {mode === 'local' && route.kind === 'verdicts' && (
          <ImportedVerdicts api={api} project={project} />
        )}
        {route.kind === 'execution' && (
          <ExecutionPage key={route.id} {...connection} id={route.id} />
        )}
        {mode === 'local' && route.kind === 'version' && (
          <HistoricalEvidencePage
            key={hash}
            api={api}
            project={project}
            item={route.id}
            entry={route.entry}
          />
        )}
        {mode === 'local' && route.kind === 'review' && (
          <EvidenceReviewPage key={route.id} api={api} project={project} item={route.id} />
        )}
        {route.kind === 'unavailable' && (
          <div className="space-y-3">
            <h1>Example unavailable</h1>
            <a className="text-link underline" href="#/items">
              Back to items
            </a>
          </div>
        )}
      </main>
    </>
  )
}
