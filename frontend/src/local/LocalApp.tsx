import { Help } from '@/layout/Help'
import { ImportedVerdicts } from './ImportedVerdicts'
import { Regressions } from './regressions/Regressions'
import { CompareRuns } from './compare/CompareRuns'
import { Images } from './images/Images'
import { Workspace } from '@/review/local/Workspace'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ThemeMenu } from '@/layout/ThemeMenu'
import mark from '@/mark.svg?inline'
import type { WorkspaceConnection } from './api'
import { HistoricalEvidencePage } from './evidence/EvidenceHistory'
import { EvidenceReviewPage } from './evidence/EvidenceReview'
import { DemoReport } from './DemoReport'
import { ImportPage } from './ImportPage'
import { readLocalRoute } from './itemRoutes'
import { ExecutionPage, DemoItems } from './ItemsPage'
import { ItemBrowser, initialSearch } from './ItemBrowser'

type Comparison = React.ComponentProps<typeof CompareRuns>['spec']

const sections = {
  images: 'Images',
  compare: 'Compare',
  regressions: 'Regression pairs',
  verdicts: 'Verdicts',
} as const

const titles: Partial<Record<ReturnType<typeof readLocalRoute>['kind'], string>> = {
  ...sections,
  images: 'Image review',
  compare: 'Compare runs',
  verdicts: 'Imported verdicts',
  import: 'Import',
  report: 'Judge report',
}

export function LocalApp(connection: WorkspaceConnection) {
  const { api, project, mode } = connection
  const [hash, setHash] = useState(window.location.hash)
  const [comparison, setComparison] = useState<Comparison>()
  const [query, setQuery] = useState(initialSearch)
  const [returnTo, setReturnTo] = useState<string>()
  const reviewLocked = useRef(false)
  const main = useRef<HTMLElement>(null)
  const previousHash = useRef(hash)
  const route = readLocalRoute(hash, project, mode)

  useEffect(() => {
    let activeHash = window.location.hash
    const navigate = () => {
      if (activeHash === window.location.hash) return
      if (mode === 'local' && window.location.hash.startsWith('#access=')) return
      if (reviewLocked.current) {
        window.history.replaceState(null, '', activeHash)
        return
      }
      if (window.location.hash === '#/import') setQuery(initialSearch)
      const previous = readLocalRoute(activeHash, project, mode)
      activeHash = window.location.hash
      setReturnTo(previous.kind === 'execution' ? previous.id : undefined)
      setHash(window.location.hash)
    }
    window.addEventListener('hashchange', navigate)
    setHash(window.location.hash)
    return () => window.removeEventListener('hashchange', navigate)
  }, [mode, project])

  // Leaving Review mounts a new main element.
  useLayoutEffect(() => {
    if (previousHash.current === hash) return
    previousHash.current = hash
    window.scrollTo(0, 0)
    main.current?.focus({ preventScroll: true })
  }, [hash])

  useEffect(() => {
    const title =
      hash === '#/review' && mode === 'local' ? 'Review' : (titles[route.kind] ?? 'Items')
    document.title = title + (mode === 'read-only' ? ' · Read-only demo' : '') + ' · faultbook'
  }, [hash, mode, route.kind])

  if (mode === 'local' && hash === '#/review')
    return <Workspace locked={reviewLocked} api={api} project={project} />

  return (
    <>
      <header className="border-b bg-panel">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-3 gap-y-2 px-[16px] py-2.5 sm:px-6">
          <span className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <img src={mark} alt="" className="size-6" />
            faultbook
          </span>
          <nav
            aria-label={mode === 'local' ? 'Local workspace' : 'Read-only demo menu'}
            className="workspace-links flex flex-wrap gap-1 max-sm:order-last max-sm:w-full"
          >
            <a
              aria-current={
                route.kind === 'items' ? 'page' : 'id' in route ? 'location' : undefined
              }
              href="#/items"
            >
              Items
            </a>
            {mode === 'local' && (
              <a aria-current={route.kind === 'import' ? 'page' : undefined} href="#/import">
                Import
              </a>
            )}
            {mode === 'local' &&
              Object.entries(sections).map(([kind, label]) => (
                <a
                  key={kind}
                  aria-current={route.kind === kind ? 'page' : undefined}
                  href={'#/' + kind}
                >
                  {label}
                </a>
              ))}
            {mode === 'read-only' && (
              <a aria-current={route.kind === 'report' ? 'page' : undefined} href="#/report">
                Judge report
              </a>
            )}
            {mode === 'local' && <a href="#/review">Review</a>}
          </nav>
          <span className="ml-auto text-xs text-secondary max-sm:min-w-min max-sm:flex-1 max-sm:text-right">
            {mode === 'read-only' ? 'Read-only demo' : 'Local project'}
          </span>
          {mode === 'local' && <Help area="local" />}
          <ThemeMenu />
        </div>
      </header>
      <main
        className={
          route.kind === 'images' && route.batch
            ? 'review-frame mx-auto max-w-[1600px] [overflow-wrap:anywhere]'
            : 'mx-auto max-w-5xl p-[16px] [overflow-wrap:anywhere] sm:p-6'
        }
        tabIndex={-1}
        ref={main}
      >
        {mode === 'read-only' && (
          <p className="mb-4 rounded-lg border bg-panel p-3 text-secondary">
            Fictional data only. Imports and decisions are disabled.
          </p>
        )}
        {route.kind === 'items' &&
          (mode === 'local' ? (
            <ItemBrowser
              api={api}
              project={project}
              query={query}
              returnTo={returnTo}
              update={(next) => {
                main.current?.focus({ preventScroll: true })
                setReturnTo('first')
                setQuery(next)
              }}
            />
          ) : (
            <DemoItems api={api} project={project} />
          ))}
        {mode === 'read-only' && route.kind === 'report' && <DemoReport api={api} />}
        {mode === 'local' && route.kind === 'import' && <ImportPage api={api} project={project} />}
        {mode === 'local' && route.kind === 'images' && (
          <Images
            key={route.batch}
            api={api}
            project={project}
            batch={route.batch}
            item={route.item}
            locked={reviewLocked}
          />
        )}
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
