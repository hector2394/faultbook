import { useCallback, useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { canUseShortcut, moveBy } from '@/layout/keys'
import type { ItemPage, ItemSearch, LocalApi } from './api'
import { itemHref } from './itemRoutes'
import { ReadError } from './ReadError'
import { useLocalRead } from './useLocalRead'

export const initialSearch: ItemSearch = { search: '', filter: 'all', page: 0 }

const filters = {
  all: 'All executions',
  conflict: 'Conflict',
  review: 'Needs review',
  response: 'Response',
  error: 'Error',
  missing: 'Missing',
  unresolved: 'Unresolved',
} satisfies Record<ItemSearch['filter'], string>

type BrowserProps = {
  api: LocalApi
  project: string
  query: ItemSearch
  returnTo?: string
  update: (next: ItemSearch) => void
}

function searchFields(form: HTMLFormElement) {
  const fields = new FormData(form)
  return {
    search: String(fields.get('search') ?? '').trim(),
    filter: fields.get('filter') as ItemSearch['filter'],
  }
}

export function ItemBrowser(props: BrowserProps) {
  const { query, update } = props
  const [pending, setPending] = useState(false)
  return (
    <div className="space-y-4">
      <h1>Items</h1>
      <form
        className="flex flex-wrap items-stretch gap-2"
        role="search"
        onChange={(event) => {
          const fields = searchFields(event.currentTarget)
          setPending(fields.search !== query.search || fields.filter !== query.filter)
        }}
        onSubmit={(event) => {
          event.preventDefault()
          setPending(false)
          update({ ...searchFields(event.currentTarget), page: 0 })
        }}
      >
        <input
          type="search"
          name="search"
          aria-label="Search executions"
          maxLength={256}
          placeholder="Input preview, source or producer ID"
          defaultValue={query.search}
          className="min-w-0 grow basis-64 rounded-md border bg-background px-3 py-2"
        />
        <select
          name="filter"
          aria-label="Filter executions"
          defaultValue={query.filter}
          className="rounded-md border bg-background px-3 py-2 max-sm:grow"
        >
          {Object.entries(filters).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
        <Button className="min-h-10">Search</Button>
        {pending && (
          <p role="status" className="w-full text-sm text-secondary">
            Select Search to apply your changes.
          </p>
        )}
      </form>
      <Results {...props} pending={pending} />
    </div>
  )
}

function Results({
  api,
  project,
  query,
  update,
  returnTo,
  pending,
}: BrowserProps & { pending: boolean }) {
  const result = useLocalRead(useCallback((signal) => api.searchItems(query, signal), [api, query]))
  if (!result) return <p role="status">Loading executions…</p>
  const focusMessage = returnTo ? focusResult : undefined
  if (result.kind !== 'ready') {
    return (
      <ReadError {...result} ref={focusMessage}>
        Could not load Items.
      </ReadError>
    )
  }
  const { items, more } = result.value
  if (!items.length && !query.search && query.filter === 'all' && !query.page) {
    return (
      <div className="panel flex flex-col items-center gap-3 bg-panel px-5 py-12 text-center">
        <h2 ref={focusMessage} tabIndex={-1}>
          No executions yet
        </h2>
        <p className="max-w-[46ch] text-body">
          Import a JSONL file or an OpenTelemetry export to review your agent’s answers.
        </p>
        <Button asChild>
          <a href="#/import">Import an execution file</a>
        </Button>
      </div>
    )
  }
  const paged = more || query.page > 0
  return (
    <div>
      {(items.length > 0 || paged) && (
        <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2 bg-background py-2 text-sm text-secondary">
          <span className="max-sm:hidden">J / K to move · Enter to open</span>
          <span aria-live="polite" className={paged ? 'sm:ml-auto max-sm:sr-only' : ''}>
            {items.length} {paged ? 'shown' : items.length === 1 ? 'execution' : 'executions'}
          </span>
          {paged && (
            <nav
              aria-label="Execution pages"
              className="flex items-center justify-between gap-2 text-center max-sm:w-full max-sm:gap-1 sm:ml-3 max-sm:[&_button]:px-[6px]"
            >
              <Button
                variant="outline"
                disabled={!query.page || pending}
                onClick={() => update({ ...query, page: query.page - 1 })}
              >
                Previous
              </Button>
              <span aria-live="polite">Page {query.page + 1}</span>
              <Button
                variant="outline"
                disabled={!more || pending}
                onClick={() => update({ ...query, page: query.page + 1 })}
              >
                Next
              </Button>
            </nav>
          )}
        </div>
      )}
      {items.length ? (
        <ExecutionRows items={items} project={project} returnTo={returnTo} />
      ) : (
        <p role="status" ref={focusMessage} tabIndex={-1}>
          No matching executions on this page.
        </p>
      )}
    </div>
  )
}

function focusResult(element: HTMLElement | null) {
  if (element && document.activeElement?.matches('body, main')) focusRow(element)
}

function focusRow(link?: HTMLElement) {
  link?.scrollIntoView({ block: 'nearest' })
  link?.focus({ preventScroll: true })
}

function ExecutionRows({
  items,
  project,
  returnTo,
}: {
  items: ItemPage['items']
  project: string
  returnTo?: string
}) {
  const list = useRef<HTMLUListElement>(null)
  useEffect(() => {
    if (!returnTo) return
    const index = items.findIndex((item) => item.id === returnTo)
    focusResult(list.current?.querySelectorAll('a')[Math.max(0, index)] ?? null)
  }, [items, returnTo])
  useEffect(() => {
    function navigate(event: KeyboardEvent) {
      if (!canUseShortcut(event) || event.ctrlKey || event.metaKey) return
      const step = moveBy(event)
      if (!step) return
      const links = Array.from(list.current?.querySelectorAll('a') ?? [])
      if (!links.length) return
      const current = links.findIndex((link) => link === document.activeElement)
      event.preventDefault()
      focusRow(links[current < 0 ? 0 : current + step])
    }
    window.addEventListener('keydown', navigate)
    return () => window.removeEventListener('keydown', navigate)
  }, [])
  return (
    <ul
      className="divide-y overflow-hidden rounded-lg border bg-panel"
      aria-label="Executions"
      ref={list}
      onKeyDown={(event) => {
        if (event.key === 'Enter' && event.repeat) event.preventDefault()
      }}
    >
      <li
        aria-hidden="true"
        className="hidden gap-2 bg-muted px-3 py-2 text-xs font-medium text-secondary sm:grid sm:grid-cols-[minmax(0,1fr)_min(30%,10rem)_min(24%,8rem)]"
      >
        <span>Input and ID</span>
        <span>Source</span>
        <span>Outcome</span>
      </li>
      {items.map((item) => (
        <li key={item.id}>
          <a
            className="grid scroll-mt-16 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-2 gap-y-1 p-3 hover:bg-hover focus-visible:bg-active focus-visible:outline-offset-[-3px] sm:grid-cols-[minmax(0,1fr)_min(30%,10rem)_min(24%,8rem)]"
            href={itemHref(project, item.id)}
          >
            <div className="[overflow-wrap:anywhere] max-sm:col-span-2">
              <span className="line-clamp-2 font-medium text-link">
                {item.input ?? 'Open execution'}
                {item.input === '' && 'Empty input'}
              </span>
              <span className="font-mono text-xs text-secondary">
                {item.execution_id || 'Trace #' + item.id}
              </span>
            </div>
            <span className="text-sm text-secondary [overflow-wrap:anywhere]">{item.source}</span>
            <div className="text-sm max-sm:text-right">
              <span
                className={
                  item.outcome === 'error'
                    ? 'badge bad'
                    : item.outcome === 'response'
                      ? 'badge bg-accent text-link'
                      : 'badge warn'
                }
              >
                {filters[item.outcome]}
              </span>
              {item.needs_review && (
                <p className="text-warning">{item.conflicting ? 'Conflict' : 'Needs review'}</p>
              )}
            </div>
          </a>
        </li>
      ))}
    </ul>
  )
}
