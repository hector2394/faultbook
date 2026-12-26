import { itemHref } from '@/local/itemRoutes'
import type { LocalApi } from '@/local/api'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { current, exportNotes, modes } from './session'
import { Editor } from './Editor'
import { control, type Props } from './fields'

export function Modes(props: Props & { api: LocalApi; project: string }) {
  const { state, save, busy, dirty } = props
  const options = modes(state)
  const [editing, setEditing] = useState<number>()
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [selected, setSelected] = useState<number[]>([])
  const [target, setTarget] = useState(options[0]?.id ?? 0)
  const notes = [...current(state).values()].filter((label) => label.value === 'Fail')
  const shown = notes.filter((label) => {
    const groups = state.groups[label.id] ?? []
    return (
      label.note.toLowerCase().includes(query.toLowerCase()) &&
      (filter === 'all' || (filter === 'none' ? !groups.length : groups.includes(Number(filter))))
    )
  })
  function noteCount(id: number) {
    const count = notes.filter((note) => state.groups[note.id]?.includes(id)).length
    return count === 1 ? '1 note' : count + ' notes'
  }
  const checked = shown.filter((note) => selected.includes(note.id)).map((note) => note.id)
  async function group(operation: 'add' | 'move' | 'remove') {
    if (await save({ kind: 'group', operation, notes: checked, mode: target })) setSelected([])
  }
  return (
    <main className="page grid w-full gap-8 overflow-y-auto [overflow-wrap:anywhere] lg:grid-cols-[1.4fr_1fr]">
      <section className="min-w-0 space-y-4">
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
            className={control + ' max-w-48'}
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
        <fieldset disabled={busy || exporting} className="space-y-2 rounded-lg bg-muted p-3">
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
          <a className="text-link underline" href="#/regressions">
            Build a regression pair
          </a>
          {exportError && (
            <p role="alert" className="text-danger">
              {exportError}
            </p>
          )}
        </fieldset>
        {!shown.length && (
          <p className="text-secondary">
            {notes.length
              ? 'No matching notes.'
              : 'Save a Fail with a note in Outcome to start grouping.'}
          </p>
        )}
        {shown.map((note) => (
          <div key={note.id} className="flex gap-3 border-b pb-4">
            <input
              type="checkbox"
              className="mt-1 size-4 shrink-0"
              id={'note-' + note.id}
              checked={selected.includes(note.id)}
              onChange={(event) =>
                setSelected(
                  event.target.checked
                    ? [...selected, note.id]
                    : selected.filter((id) => id !== note.id),
                )
              }
            />
            <div className="space-y-1">
              <a
                className="text-xs text-link hover:underline"
                href={itemHref(props.project, note.execution)}
                onClick={(event) => {
                  if (editing !== undefined || busy) event.preventDefault()
                }}
              >
                Inspect trace #{note.execution}
              </a>
              <label
                className="block cursor-pointer whitespace-pre-wrap"
                htmlFor={'note-' + note.id}
              >
                {note.note}
              </label>
              {options
                .filter((m) => state.groups[note.id]?.includes(m.id))
                .map((m) => (
                  <span key={m.id} className="badge mr-1 bg-accent text-link">
                    {m.name}
                  </span>
                ))}
            </div>
          </div>
        ))}
      </section>
      <section className="min-w-0 space-y-4">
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
