import { useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { projectBusyNotice, type LocalApi } from '@/local/api'
import { useLocalRead } from '@/local/useLocalRead'
import { Button } from '@/components/ui/button'
import { TraceNavigation } from '@/trace/TraceNavigation'
import { current, status, type Label, type Mode, type State, type Save } from './session'
import { Decisions } from './Decisions'

type Summary = State['items'][number]

type Props = {
  project: string
  api: LocalApi
  state: State
  mode?: Mode
  save: Save
  busy: boolean
  error: string
  hasDraft: boolean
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
  retry,
  ...props
}: { item: Summary; api: LocalApi; retry: () => void } & Omit<
  React.ComponentProps<typeof Decisions>,
  'trace' | 'revision'
>) {
  const result = useLocalRead(useCallback((signal) => api.getItem(item.id, signal), [api, item.id]))
  const label = props.label?.id ?? 0
  const previousLabel = useRef(label)
  useLayoutEffect(() => {
    if (!result) window.scrollTo(0, 0)
    if (result?.kind !== 'ready') return
    // Saving the last trace replaces the decision controls without changing the trace.
    const saved = label > previousLabel.current
    previousLabel.current = label
    if (document.activeElement === document.body) {
      document.getElementById(saved ? 'review-panel' : 'evidence')?.focus({ preventScroll: !saved })
    }
  }, [label, result])
  if (!result)
    return (
      <p className="page" role="status">
        Loading evidence…
      </p>
    )
  if (result.kind !== 'ready')
    return (
      <div className="page space-y-3">
        <p role="alert">
          {result.kind === 'over-budget'
            ? 'This trace exceeds the display limit. The original evidence is still retained.'
            : (result.kind === 'error' && result.message) ||
              'Trace unavailable. Reload the review queue.'}
        </p>
        {result.kind === 'error' && result.message === projectBusyNotice && (
          <Button onClick={retry}>Try again</Button>
        )}
      </div>
    )
  return (
    <Decisions
      key={label}
      trace={result.value}
      revision={item.revision}
      {...props}
    />
  )
}

export function Queue({
  project,
  api,
  state,
  mode,
  save,
  busy,
  error,
  hasDraft,
  dirty,
  allow,
  position,
  select,
  filter,
  setFilter,
}: Props) {
  const [attempt, setAttempt] = useState(0)
  const { labels, counts, last } = useMemo(() => {
    const labels = current(state, mode)
    const counts = { Untouched: state.items.length - labels.size, Deferred: 0, Done: 0 }
    let last: Label | undefined
    for (const label of labels.values()) {
      counts[status(label)]++
      if (!last || label.id > last.id) last = label
    }
    return { labels, counts, last }
  }, [state, mode])
  const items = useMemo(
    () =>
      filter === 'All'
        ? state.items
        : state.items.filter((item) => status(labels.get(item.id)) === filter),
    [state.items, filter, labels],
  )
  const active =
    (position ? items.find((item) => item.id === position) : undefined) ??
    items.find((item) => status(labels.get(item.id)) === 'Untouched') ??
    items.find((item) => status(labels.get(item.id)) === 'Deferred') ??
    items[0]
  const index = active ? items.indexOf(active) : -1
  function advance() {
    let deferred: Summary | undefined
    for (let offset = 1; offset < items.length; offset++) {
      const item = items[(index + offset) % items.length]!
      const value = status(labels.get(item.id))
      if (value === 'Untouched') return select(item.id)
      if (value === 'Deferred') deferred ??= item
    }
    if (deferred) select(deferred.id)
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
  return (
    <main className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3 max-lg:gap-y-1.5 max-lg:py-2 max-lg:[&>div]:contents max-lg:[&_button]:size-9 max-sm:[&_h1]:mr-0 max-sm:[&_h1]:w-full max-sm:[&_h1]:text-xs sm:px-5">
        {active && (
          <TraceNavigation
            id={'Trace #' + active.id}
            position={index}
            total={items.length}
            onMove={move}
            disabled={busy || hasDraft}
          />
        )}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-secondary">
          <progress
            aria-label="Review progress"
            className="h-1.5 w-24 appearance-none overflow-hidden rounded-full bg-track max-lg:order-last max-lg:w-full [&::-moz-progress-bar]:bg-primary [&::-webkit-progress-bar]:bg-track [&::-webkit-progress-value]:bg-primary"
            value={counts.Done}
            max={state.items.length || 1}
          />
          <span role="status" className="max-lg:order-last">
            {counts.Done} done · {counts.Deferred} deferred · {counts.Untouched} untouched
          </span>
          <select
            aria-label="Review status"
            value={filter}
            disabled={busy || hasDraft}
            className="ml-auto rounded-md border bg-background p-2"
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
          key={active.id + ':' + active.revision + ':' + attempt}
          retry={() => setAttempt((n) => n + 1)}
          item={active}
          mode={mode}
          label={labels.get(active.id)}
          history={state.history.filter(
            (entry) => entry.execution === active.id && entry.mode === (mode?.id ?? 0),
          )}
          move={(delta) => move(index + delta)}
          advance={advance}
          undo={undo}
          canUndo={!!last && !hasDraft}
          dirty={dirty}
          save={save}
          busy={busy}
          error={error}
        />
      ) : (
        <div className="page space-y-3">
          <h1>
            {state.items.length
              ? 'No traces match this filter.'
              : 'No development traces available.'}
          </h1>
          {state.items.length ? (
            <Button onClick={() => setFilter('All')}>Show all traces</Button>
          ) : (
            <Button asChild>
              <a href="#/import">Import an execution file</a>
            </Button>
          )}
        </div>
      )}
    </main>
  )
}
