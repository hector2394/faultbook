import { itemHref } from '@/local/itemRoutes'
import type { LocalApi } from '@/local/api'
import { memo, useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { current, exportNotes, modes, type Label, type Mode } from './session'
import { Editor } from './Editor'
import { control, type Props } from './fields'

const notesPerBlock = 32

function keepFocusVisible(list: HTMLDivElement | null) {
  if (!list) return
  const observer = new ResizeObserver(() => {
    const active = document.activeElement
    if (active && list.contains(active)) active.scrollIntoView({ block: 'nearest' })
  })
  observer.observe(list)
  // The outer pane still shrinks once the list reaches its minimum height.
  if (list.parentElement) observer.observe(list.parentElement)
  return () => observer.disconnect()
}

const Note = memo(function Note({
  note,
  project,
  modes,
  locked,
  checked,
  hidden,
  toggle,
}: {
  note: Label
  project: string
  modes: Mode[]
  locked: boolean
  checked: boolean
  hidden: boolean
  toggle: (id: number, checked: boolean) => void
}) {
  return (
    <div hidden={hidden} className="flex gap-3 border-b pb-4">
      <input
        type="checkbox"
        className="mt-1 size-4 shrink-0"
        id={'note-' + note.id}
        checked={checked}
        onChange={(event) => toggle(note.id, event.target.checked)}
      />
      <div className="min-w-0 space-y-1">
        <a
          className="text-xs text-link hover:underline"
          href={itemHref(project, note.execution)}
          onClick={(event) => {
            if (locked) event.preventDefault()
          }}
        >
          Inspect trace #{note.execution}
        </a>
        <label className="block cursor-pointer whitespace-pre-wrap" htmlFor={'note-' + note.id}>
          {note.note}
        </label>
        {modes.map((mode) => (
          <span
            key={mode.id}
            className="badge mr-1 max-w-full bg-accent whitespace-normal text-link"
          >
            {mode.name}
          </span>
        ))}
      </div>
    </div>
  )
})

export function Modes(props: Props & { api: LocalApi; project: string }) {
  const { state, save, busy, dirty } = props
  const options = useMemo(() => modes(state), [state])
  const [editing, setEditing] = useState<number>()
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const list = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => keepFocusVisible(list.current), [])
  useLayoutEffect(() => {
    if (list.current) list.current.scrollTop = 0
  }, [filter, query])
  const [selected, setSelected] = useState<number[]>([])
  const [target, setTarget] = useState(options[0]?.id ?? 0)
  const { notes, blocks, counts } = useMemo(() => {
    const byId = new Map(options.map((mode) => [mode.id, mode]))
    const counts = new Map<number, number>()
    const notes = [...current(state).values()]
      .filter((label) => label.value === 'Fail')
      .map((note) => {
        const groups: Mode[] = []
        for (const id of state.groups[note.id] ?? []) {
          const mode = byId.get(id)
          if (mode) groups.push(mode)
          counts.set(id, (counts.get(id) ?? 0) + 1)
        }
        return { note, groups }
      })
    const blocks = []
    for (let i = 0; i < notes.length; i += notesPerBlock) {
      blocks.push(notes.slice(i, i + notesPerBlock))
    }
    return { notes, blocks, counts }
  }, [state, options])
  const shown = useMemo(() => {
    const needle = query.toLowerCase()
    const matches = new Set<number>()
    for (const { note } of notes) {
      if (needle && !note.note.toLowerCase().includes(needle)) continue
      const groups = state.groups[note.id] ?? []
      if (
        filter === 'all' ||
        (filter === 'none' ? !groups.length : groups.includes(Number(filter)))
      )
        matches.add(note.id)
    }
    return matches
  }, [notes, state.groups, query, filter])
  function noteCount(id: number) {
    const count = counts.get(id) ?? 0
    return count === 1 ? '1 note' : count + ' notes'
  }
  const toggle = useCallback((id: number, checked: boolean) => {
    setSelected((ids) => (checked ? [...ids, id] : ids.filter((value) => value !== id)))
  }, [])
  const selection = new Set(selected)
  const checked = [...shown].filter((id) => selection.has(id))
  async function group(operation: 'add' | 'move' | 'remove') {
    if (await save({ kind: 'group', operation, notes: checked, mode: target })) setSelected([])
  }
  return (
    <main className="page grid w-full gap-8 overflow-y-auto [overflow-wrap:anywhere] lg:flex-1 lg:grid-cols-[1.4fr_1fr] lg:grid-rows-[minmax(0,1fr)]">
      <section className="min-w-0 space-y-4 lg:flex lg:flex-col lg:overflow-y-auto lg:px-1">
        <h1>Group failure notes</h1>
        <p className="text-secondary">
          Group problems that need the same fix. A note can support several modes.
        </p>
        <div className="flex flex-wrap gap-2">
          <input
            type="search"
            aria-label="Search notes"
            placeholder="Search notes"
            className={control + ' min-w-0 flex-1'}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <select
            aria-label="Filter notes"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            className={control + ' max-w-48 max-sm:max-w-1/2'}
          >
            <option value="all">All notes ({notes.length})</option>
            <option value="none">Ungrouped</option>
            {options.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </div>
        <fieldset
          disabled={busy || exporting}
          className="min-w-0 space-y-2 rounded-lg bg-muted p-3"
        >
          <select
            className={control}
            value={target}
            onChange={(event) => setTarget(Number(event.target.value))}
            aria-label="Target mode"
          >
            <option value={0}>Select mode</option>
            {options.map((m) => (
              <option value={m.id} key={m.id}>
                {m.name}
              </option>
            ))}
          </select>
          <div className="flex flex-wrap gap-2">
            {(['add', 'move', 'remove'] as const).map((op) => (
              <Button
                key={op}
                variant="outline"
                size="sm"
                disabled={!checked.length || !target}
                onClick={() => group(op)}
              >
                {op[0]?.toUpperCase() + op.slice(1)}
              </Button>
            ))}
            <Button
              variant="ghost"
              size="sm"
              disabled={!state.last_group}
              onClick={() => state.last_group && save({ kind: 'undo', target: state.last_group })}
            >
              Undo grouping
            </Button>
          </div>
          <Button
            size="sm"
            variant="ghost"
            disabled={!checked.length || exporting}
            onClick={async () => {
              if (
                !window.confirm(
                  'Download the selected traces, tool data and review histories to this device?',
                )
              )
                return
              setExportError('')
              setExporting(true)
              try {
                await exportNotes(props.api, checked, state)
              } catch (reason) {
                setExportError(reason instanceof Error ? reason.message : 'Export failed.')
              } finally {
                setExporting(false)
              }
            }}
          >
            {exporting ? 'Exporting…' : `Export selected (${checked.length})`}
          </Button>
          {exportError && (
            <p role="alert" className="text-danger">
              {exportError}
            </p>
          )}
        </fieldset>
        {!shown.size && (
          <p className="text-secondary">
            {notes.length
              ? 'No matching notes.'
              : 'Save a Fail with a note in Outcome to start grouping.'}
          </p>
        )}
        <div
          ref={list}
          hidden={!shown.size}
          role="region"
          aria-label="Failure notes"
          className="-mx-1 space-y-4 overflow-y-auto p-1 max-lg:max-h-[50dvh] lg:min-h-32"
        >
          {blocks.map((block, index) => {
            const count = block.filter(({ note }) => shown.has(note.id)).length
            // Sparse matches need their real height to keep focused rows in view.
            const defer = count >= notesPerBlock / 2
            return (
              <div
                key={index}
                hidden={!count}
                className="space-y-4"
                style={
                  defer
                    ? {
                        contentVisibility: 'auto',
                        containIntrinsicBlockSize: `auto ${count * 5}rem`,
                      }
                    : undefined
                }
              >
                {block.map(({ note, groups }) => (
                  <Note
                    key={note.id}
                    note={note}
                    modes={groups}
                    project={props.project}
                    locked={editing !== undefined || busy}
                    checked={selection.has(note.id)}
                    hidden={count > 0 && !shown.has(note.id)}
                    toggle={toggle}
                  />
                ))}
              </div>
            )
          })}
        </div>
      </section>
      <section className="min-w-0 space-y-4 lg:overflow-y-auto lg:p-1">
        {editing !== undefined ? (
          <Editor
            {...props}
            mode={options.find((m) => m.id === editing)}
            close={() => {
              dirty(false)
              setEditing(undefined)
            }}
          />
        ) : (
          <>
            <div className="flex items-center justify-between">
              <h2>Failure modes</h2>
              <Button size="sm" onClick={() => setEditing(0)}>
                New mode
              </Button>
            </div>
            {options.map((m) => (
              <article key={m.id} className="space-y-2 rounded-lg border p-4">
                <div className="flex items-center justify-between gap-2">
                  <h2>{m.name}</h2>
                  <Button size="sm" variant="outline" onClick={() => setEditing(m.id)}>
                    Edit
                  </Button>
                </div>
                <p className="text-xs text-secondary">
                  Revision {m.revision} · {noteCount(m.id)} ·{' '}
                  {m.fix === 'None' ? 'No direct fix' : m.fix + ' fix'}
                </p>
                <p>{m.rule}</p>
                {m.predecessors.length > 0 && (
                  <p>
                    Derived from{' '}
                    {options
                      .filter((o) => m.predecessors.includes(o.id))
                      .map((o) => o.name)
                      .join(', ')}
                  </p>
                )}
              </article>
            ))}
          </>
        )}
      </section>
    </main>
  )
}
