import { useCallback, useEffect, useRef } from 'react'
import { Button } from '@/components/ui/button'
import { canUseShortcut, moveBy } from '@/layout/keys'
import type { ItemPage, ItemSearch, LocalApi } from './api'
import { itemHref } from './itemRoutes'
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
  update: (next: ItemSearch) => void
}

export function ItemBrowser(props: BrowserProps) {
  const { query, update } = props
  return (
    <div className="space-y-4">
      <h1>Items</h1>
      <form
        className="flex flex-wrap gap-2"
        role="search"
        onSubmit={(event) => {
          event.preventDefault()
          const fields = new FormData(event.currentTarget)
          update({
            search: String(fields.get('search') ?? '').trim(),
            filter: fields.get('filter') as ItemSearch['filter'],
            page: 0,
          })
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
          className="rounded-md border bg-background px-3 py-2"
        >
          {Object.entries(filters).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
        <Button>Search</Button>
      </form>
      <Results key={JSON.stringify(query)} {...props} />
    </div>
  )
}

function Results({ api, project, query, update }: BrowserProps) {
  const result = useLocalRead(useCallback(() => api.searchItems(query), [api, query]))
  if (!result) return <p role="status">Loading executions…</p>
  if (result.kind !== 'ready') {
    return (
      <p role="alert">{(result.kind === 'error' && result.message) || 'Could not load Items.'}</p>
    )
  }
  const { items, more } = result.value
  if (!items.length && !query.search && query.filter === 'all' && !query.page) {
    return (
      <div className="space-y-2">
        <p>No executions yet</p>
        <a className="text-link underline" href="#/import">
          Import an execution file
        </a>
      </div>
    )
  }
  return (
    <>
      {items.length ? (
        <ExecutionRows items={items} project={project} />
      ) : (
        <p role="status">No matching executions on this page.</p>
      )}
      <div className="flex flex-wrap items-center gap-2 text-sm text-secondary">
        <p className="mr-auto">J / K to move · Enter to open</p>
        <Button
          variant="outline"
          disabled={!query.page}
          onClick={() => update({ ...query, page: query.page - 1 })}
        >
          Previous
        </Button>
        <span aria-live="polite">Page {query.page + 1}</span>
        <Button
          variant="outline"
          disabled={!more}
          onClick={() => update({ ...query, page: query.page + 1 })}
        >
          Next
        </Button>
      </div>
    </>
  )
}

function ExecutionRows({ items, project }: { items: ItemPage['items']; project: string }) {
  const list = useRef<HTMLUListElement>(null)
  useEffect(() => {
    function navigate(event: KeyboardEvent) {
      if (!canUseShortcut(event) || event.ctrlKey || event.metaKey) return
      const step = moveBy(event)
      const links = Array.from(list.current?.querySelectorAll('a') ?? [])
      if (!step || !links.length) return
      const current = links.findIndex((link) => link === document.activeElement)
      event.preventDefault()
      links[current < 0 ? 0 : current + step]?.focus()
    }
    window.addEventListener('keydown', navigate)
    return () => window.removeEventListener('keydown', navigate)
  }, [])
  return (
    <ul
      className="divide-y overflow-hidden rounded-lg border bg-panel"
      aria-label="Executions"
      ref={list}
    >
      <li
        aria-hidden="true"
        className="hidden gap-2 bg-muted px-3 py-2 text-xs font-medium text-secondary sm:grid sm:grid-cols-[minmax(0,1fr)_10rem_8rem]"
      >
        <span>Input and producer ID</span>
        <span>Source</span>
        <span>Outcome</span>
      </li>
      {items.map((item) => (
        <li key={item.id}>
          <a
            className="grid gap-2 p-3 hover:bg-hover focus-visible:bg-active focus-visible:outline-offset-[-3px] sm:grid-cols-[minmax(0,1fr)_10rem_8rem] sm:items-center"
            href={itemHref(project, item.id)}
          >
            <div className="[overflow-wrap:anywhere]">
              <span className="line-clamp-2 font-medium text-link">
                {item.input ?? 'Open execution'}
                {item.input === '' && 'Empty input'}
              </span>
              <span className="font-mono text-xs text-secondary">
                {item.execution_id ?? 'No producer ID'}
              </span>
            </div>
            <span className="text-sm text-secondary [overflow-wrap:anywhere]">{item.source}</span>
            <div className="text-sm">
              <span>{filters[item.outcome]}</span>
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
