import { useMemo } from 'react'
import { importPath } from '@/layout/navigation'
import { selectedVersion } from '@/ingest/display'
import { ArrowRight, FilePlus2, ListFilter, Search } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { ItemTable } from './ItemTable'
import { itemSignals, type ItemsState } from './useItems'

function ImportLink() {
  return (
    <Button asChild>
      <a href={importPath}>
        <FilePlus2 /> Import examples
      </a>
    </Button>
  )
}

function Filters({ state }: { state: ItemsState }) {
  const {
    filters,
    groups,
    filter,
    clear,
    workspace: { items },
  } = state
  const facets = useMemo(() => {
    const signals = items.flatMap((item) =>
      itemSignals(item, groups).concat(selectedVersion(item) ? ['Conflict'] : []),
    )
    return [
      ['batch', 'batches', [...new Set(items.flatMap((item) => item.batches))]],
      ['outcome', 'outcomes', [...new Set(items.map((item) => item.outcome))]],
      ['mode', 'modes', [...new Set(items.flatMap((item) => item.modes))]],
      ['signal', 'signals', [...new Set(signals)]],
    ] as const
  }, [items, groups])
  return (
    <div className="flex flex-wrap items-center gap-2">
      <label className="flex h-[34px] min-w-[min(100%,12rem)] flex-1 items-center gap-2 rounded-md border px-3 text-secondary focus-within:outline-2 focus-within:outline-link">
        <Search className="size-4 shrink-0" />
        <input
          type="search"
          className="min-w-0 flex-1 text-[13px] text-foreground outline-none placeholder:text-secondary"
          aria-label="Search items"
          placeholder="Search inputs or IDs"
          value={filters.search}
          onChange={(event) => filter({ search: event.target.value })}
        />
      </label>
      {facets.map(([field, name, values]) => (
        <select
          key={field}
          aria-label={'Filter by ' + field}
          className="ingest-select max-w-full flex-auto sm:flex-initial"
          value={filters[field]}
          onChange={(event) => filter({ [field]: event.target.value })}
        >
          <option value="">All {name}</option>
          {values.map((value) => (
            <option key={value}>{value}</option>
          ))}
        </select>
      ))}
      <Button
        size="sm"
        variant="ghost"
        disabled={!Object.values(filters).some(Boolean)}
        onClick={clear}
      >
        Clear filters
      </Button>
    </div>
  )
}

export function ItemsPage({ state }: { state: ItemsState }) {
  const empty = !state.workspace.items.length
  return (
    <div className="page space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Items</h1>
          <p className="mt-1.5 text-[13px] text-secondary">
            Simulated imports in this tab. Reloading clears them.
          </p>
        </div>
        {!empty && <ImportLink />}
      </div>
      {empty ? (
        <section className="panel flex flex-col items-center gap-4 bg-panel px-5 py-16 text-center">
          <ListFilter className="size-8 text-link" />
          <h2>No executions yet</h2>
          <p className="max-w-[46ch] text-body">
            Start with spans.jsonl to compare identical answers and see which run retrieved
            evidence.
          </p>
          <ImportLink />
        </section>
      ) : (
        <>
          <Filters state={state} />
          <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-secondary">
            <span role="status">
              {state.filtered.length} of {state.workspace.items.length} executions
            </span>
            <span>
              <kbd>J</kbd> <kbd>K</kbd> Move <kbd>Enter</kbd> Open trace
            </span>
          </div>
          {state.filtered.length ? (
            <ItemTable state={state} />
          ) : (
            <div className="panel space-y-3 p-10 text-center">
              <h2>No matching executions</h2>
              <Button variant="outline" onClick={state.clear}>
                Show all items <ArrowRight />
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  )
}
