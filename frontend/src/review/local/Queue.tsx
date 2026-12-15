import { useEffect, useState } from 'react'
import type { LocalApi, Execution } from '@/local/api'
import { Button } from '@/components/ui/button'
import { TraceNavigation } from '@/trace/TraceNavigation'
import { current, status, type Mode, type State, type Save } from './session'
import { Decisions } from './Decisions'

type Summary = State['items'][number]

type Props = {
  project: string
  api: LocalApi
  state: State
  mode?: Mode
  save: Save
  busy: boolean
  dirty: (value: boolean) => void
  allow: () => boolean
  position?: string
  select: (id: string) => void
  filter: string
  setFilter: (value: string) => void
}

function Load({
  api,
  item,
  ...props
}: { item: Summary; api: LocalApi } & Omit<
  React.ComponentProps<typeof Decisions>,
  'trace' | 'revision'
>) {
  const [trace, setTrace] = useState<Execution>()
  const [error, setError] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    api
      .getItem(item.id)
      .then((data) => {
        if (!controller.signal.aborted) setTrace(data)
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(true)
      })
    return () => controller.abort()
  }, [api, item.id])
  if (error)
    return (
      <p className="page" role="alert">
        Trace unavailable. Reload the review queue.
      </p>
    )
  if (!trace)
    return (
      <p className="page" role="status">
        Loading evidence…
      </p>
    )
  return <Decisions key={props.label?.id ?? 0} trace={trace} revision={item.revision} {...props} />
}

export function Queue({
  project,
  api,
  state,
  mode,
  save,
  busy,
  dirty,
  allow,
  position,
  select,
  filter,
  setFilter,
}: Props) {
  const labels = current(state, mode)
  const items = state.items.filter(
    (item) => filter === 'All' || status(labels.get(item.id)) === filter,
  )
  const count = (value: string) =>
    state.items.filter((item) => status(labels.get(item.id)) === value).length
  const waiting = items.filter((item) => status(labels.get(item.id)) === 'Untouched')
  const active =
    items.find((item) => item.id === position) ??
    waiting[0] ??
    items.find((item) => status(labels.get(item.id)) === 'Deferred') ??
    items[0]
  const last = [...labels.values()].sort((a, b) => b.id - a.id)[0]
  function advance() {
    const rest = items
      .slice(items.indexOf(active!) + 1)
      .concat(items.slice(0, items.indexOf(active!)))
    const next =
      rest.find((item) => status(labels.get(item.id)) === 'Untouched') ??
      rest.find((item) => status(labels.get(item.id)) === 'Deferred')
    if (next) select(next.id)
  }
  function move(index: number) {
    const next = items[index]
    if (next && allow()) select(next.id)
  }
  async function undo() {
    if (last && (await save({ kind: 'undo', target: last.id }))) {
      setFilter('All')
      select(last.execution)
    }
  }
  const done = count('Done')
  return (
    <main className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-5 py-3">
        {active && (
          <TraceNavigation
            id={'Trace #' + active.id}
            position={items.indexOf(active)}
            total={items.length}
            onMove={move}
          />
        )}
        <div className="flex flex-wrap items-center gap-3 text-xs text-secondary">
          <progress
            aria-label="Review progress"
            className="h-1.5 w-24 overflow-hidden rounded-full accent-link"
            value={done}
            max={state.items.length || 1}
          />
          <span role="status">
            {done} done · {count('Deferred')} deferred · {count('Untouched')} untouched
          </span>
          <select
            aria-label="Review status"
            value={filter}
            disabled={busy}
            className="rounded-md border bg-background p-2"
            onChange={(event) => {
              if (allow()) {
                setFilter(event.target.value)
                select('')
              }
            }}
          >
            {['All', 'Untouched', 'Deferred', 'Done']
              .filter((name) => !mode || name !== 'Deferred')
              .map((name) => (
                <option key={name}>{name}</option>
              ))}
          </select>
        </div>
      </div>
      {active ? (
        <Load
          project={project}
          api={api}
          key={active.id + ':' + active.revision}
          item={active}
          mode={mode}
          label={labels.get(active.id)}
          history={state.history.filter(
            (entry) => entry.execution === active.id && entry.mode === (mode?.id ?? 0),
          )}
          move={(delta) => move(items.indexOf(active) + delta)}
          advance={advance}
          undo={undo}
          canUndo={!!last}
          dirty={dirty}
          save={save}
          busy={busy}
        />
      ) : (
        <div className="page space-y-3">
          <h2>
            {state.items.length
              ? 'No traces match this filter.'
              : 'No development traces available.'}
          </h2>
          {state.items.length ? (
            <Button onClick={() => setFilter('All')}>Show all traces</Button>
          ) : (
            <Button asChild>
              <a href="#/import">Import JSONL</a>
            </Button>
          )}
        </div>
      )}
    </main>
  )
}
