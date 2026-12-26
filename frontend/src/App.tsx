import { useEffect, useRef, useState } from 'react'
import { ChevronRight, FlaskConical, Menu, PanelLeft, Search } from 'lucide-react'
import { Button } from './components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from './components/ui/dialog'
import type { IngestAdapter } from './ingest/display'
import { useItems } from './items/useItems'
import { Commands, Shortcuts } from './layout/Commands'
import { DemoBanner } from './layout/DemoBanner'
import { countActivity } from './layout/activity'
import { canUseShortcut } from './layout/keys'
import { getRoute, href } from './layout/navigation'
import { WorkspacePage } from './layout/WorkspacePage'
import { Sidebar } from './layout/Sidebar'
import { ThemeMenu } from './layout/ThemeMenu'
import { usePractice } from './review/usePractice'
import type { Sample } from './model'

const titles = {
  unavailable: 'Example unavailable',
  items: 'Items',
  import: 'Import',
  trace: 'Trace explorer',
  judges: 'Judge report',
  overview: 'Overview',
  review: 'Review',
}
type Overlay = 'Navigation' | 'Shortcuts' | 'Commands'

export function App({ sample, ingest }: { sample: Sample; ingest: IngestAdapter }) {
  const [hash, setHash] = useState(window.location.hash)
  const [collapsed, setCollapsed] = useState(false)
  const [overlay, setOverlay] = useState<Overlay | null>(null)
  const main = useRef<HTMLElement>(null)
  const returnTo = useRef<HTMLElement | null>(null)
  const items = useItems()
  const route = getRoute(sample, hash, items.workspace.items)
  const { page } = route
  const report = 'report' in route ? route.report : undefined
  const practice = usePractice(sample.practice)
  const practicing = route.page === 'review' && route.practice
  const wasPracticing = useRef(false)
  useEffect(() => {
    if (practicing && !wasPracticing.current) countActivity('demo', 'practice')
    wasPracticing.current = practicing
  }, [practicing])

  function open(name: Overlay) {
    if (!overlay && document.activeElement instanceof HTMLElement)
      returnTo.current = document.activeElement
    setOverlay(name)
  }
  useEffect(() => {
    let activeHash = window.location.hash
    function onRoute() {
      // Several queued events can describe the same current location.
      if (activeHash === window.location.hash) return
      activeHash = window.location.hash
      setHash(activeHash)
      window.scrollTo(0, 0)
      main.current?.focus({ preventScroll: true })
    }
    window.addEventListener('hashchange', onRoute)
    return () => window.removeEventListener('hashchange', onRoute)
  }, [])

  useEffect(() => {
    document.title = [titles[page], report?.name, 'faultbook'].filter(Boolean).join(' · ')
    function onKey(event: KeyboardEvent) {
      if (!canUseShortcut(event)) return
      if (event.ctrlKey || event.metaKey) {
        if (event.key.toLowerCase() !== 'k') return
        open('Commands')
      } else if (event.key === '?') open('Shortcuts')
      else {
        if (page !== 'judges' && page !== 'overview' && page !== 'review') return
        if (route.page === 'review' && route.practice) return
        const mode = sample.reports[Number(event.key) - 1]
        if (!mode) return
        window.location.hash = href(page, mode.id, page === 'review' ? mode.exampleId : undefined)
      }
      event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const sidebar = (
    <Sidebar
      sample={sample}
      route={route}
      close={() => setOverlay(null)}
      showKeys={() => open('Shortcuts')}
    />
  )
  return (
    <div className="min-h-dvh lg:flex">
      <a
        className="sr-only z-50 bg-background p-3 focus:not-sr-only focus:absolute"
        href="#content"
        onClick={(event) => {
          event.preventDefault()
          main.current?.focus()
        }}
      >
        Skip to content
      </a>
      {!collapsed && (
        <aside className="sticky top-0 hidden h-dvh w-[222px] shrink-0 border-r lg:block">
          {sidebar}
        </aside>
      )}
      <div className="demo-column min-w-0 flex-1">
        <header className="flex min-h-14 flex-wrap items-center justify-between gap-1 border-b px-2 py-1 sm:gap-2 sm:px-6">
          <div className="flex items-center gap-1.5 text-[13px] sm:gap-2.5">
            <Button
              className="hidden lg:inline-flex"
              variant="ghost"
              size="icon"
              aria-label="Toggle sidebar"
              aria-expanded={!collapsed}
              onClick={() => setCollapsed(!collapsed)}
            >
              <PanelLeft className="size-[17px]" />
            </Button>
            <Button
              className="lg:hidden"
              variant="ghost"
              size="icon"
              aria-label="Open navigation"
              onClick={() => open('Navigation')}
            >
              <Menu />
            </Button>
            <span className="mr-1 hidden h-4 border-r sm:block" />
            {page === 'judges' && (
              <>
                <span className="hidden text-secondary sm:block">Judges</span>
                <ChevronRight className="hidden size-3.5 text-secondary sm:block" />
              </>
            )}
            <span className="font-medium">{titles[page]}</span>
          </div>
          <div className="ml-auto flex min-w-0 items-center gap-1 [&>button]:shrink">
            <span className="mr-1 flex items-center gap-1.5 rounded-md bg-muted px-2 py-1 text-xs font-medium text-secondary sm:mr-3">
              <FlaskConical className="size-3.5" />
              Fictional data
            </span>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Search reports and traces"
              title="Commands (⌘K)"
              onClick={() => open('Commands')}
            >
              <Search className="size-[17px]" />
            </Button>
            <ThemeMenu />
          </div>
        </header>
        <DemoBanner practicing={practicing} />
        <main id="content" className="outline-none" ref={main} tabIndex={-1}>
          <WorkspacePage
            route={route}
            items={items}
            ingest={ingest}
            sample={sample}
            practice={practice}
          />
        </main>
      </div>
      <Dialog
        open={overlay !== null}
        onOpenChange={(shown) => {
          if (!shown) setOverlay(null)
        }}
      >
        <DialogContent
          className={
            overlay === 'Navigation'
              ? 'inset-y-0 left-0 right-auto m-0 max-h-none w-64 max-w-full translate-y-0 rounded-none bg-muted p-0'
              : ''
          }
          onCloseAutoFocus={(event) => {
            event.preventDefault()
            returnTo.current?.focus()
          }}
        >
          <DialogTitle className={overlay === 'Navigation' ? 'sr-only' : undefined}>
            {overlay}
          </DialogTitle>
          <DialogDescription
            className={overlay !== 'Shortcuts' ? 'sr-only' : 'mt-2 text-[13px] text-secondary'}
          >
            {overlay === 'Shortcuts'
              ? 'Label shortcuts work in Practice. Single keys pause while you type.'
              : 'Navigate the sample project.'}
          </DialogDescription>
          {overlay === 'Shortcuts' && <Shortcuts />}
          {overlay === 'Commands' && (
            <Commands report={report ?? sample.reports[0]} sample={sample} />
          )}
          {overlay === 'Navigation' && sidebar}
        </DialogContent>
      </Dialog>
    </div>
  )
}
