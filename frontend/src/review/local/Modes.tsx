import { accessProblem, type LocalApi } from '@/local/api'
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { focusPanel, keepFocusVisible } from '@/components/utils'
import { current, exportNotes, modes, type Mode } from './session'
import { Editor } from './Editor'
import { NoteBlock } from './NoteBlock'
import { control, type Props } from './fields'

const notesPerBlock = 32

function showExportError(message: HTMLParagraphElement | null) {
  if (document.activeElement === document.body) focusPanel(message)
}

export function Modes(props: Props & { api: LocalApi; project: string }) {
  const { state, save, busy, dirty } = props
  const options = useMemo(() => modes(state), [state])
  const [editing, setEditing] = useState<number>()
  const [restore, setRestore] = useState<number>()
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const list = useRef<HTMLDivElement>(null)
  const following = useRef(false)
  function stopFollowing() {
    following.current = false
  }
  useLayoutEffect(() => {
    const pane = list.current!
    const stop = keepFocusVisible(pane)
    let frame = 0
    // Blocks above a focused note can change height after the browser scrolls.
    function revealNote() {
      if (!following.current) return
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const active = document.activeElement
        if (following.current && active && pane.contains(active))
          active.scrollIntoView({ block: 'nearest' })
      })
    }
    pane.addEventListener('contentvisibilityautostatechange', revealNote, true)
    return () => {
      cancelAnimationFrame(frame)
      pane.removeEventListener('contentvisibilityautostatechange', revealNote, true)
      stop?.()
    }
  }, [])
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
  const searchNotes = useMemo(() => {
    let texts: string[] | undefined
    return (needle: string) => {
      if (!needle) {
        texts = undefined
        return notes
      }
      const index = (texts ??= notes.map(({ note }) => note.note.toLowerCase()))
      return notes.filter((_, i) => index[i]!.includes(needle))
    }
  }, [notes])
  const shown = useMemo(() => {
    const matches = new Set<number>()
    for (const { note } of searchNotes(query.toLowerCase())) {
      const groups = state.groups[note.id] ?? []
      if (
        filter === 'all' ||
        (filter === 'none' ? !groups.length : groups.includes(Number(filter)))
      )
        matches.add(note.id)
    }
    return matches
  }, [searchNotes, state.groups, query, filter])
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
    if (await save({ kind: 'group', operation, notes: checked, mode: target })) {
      const submitted = new Set(checked)
      setSelected((ids) => ids.filter((id) => !submitted.has(id)))
    }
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
                setExportError(
                  accessProblem(reason) ??
                    (reason instanceof Error ? reason.message : 'Export failed.'),
                )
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
            <p ref={showExportError} tabIndex={-1} role="alert" className="scroll-mt-2 text-danger">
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
          onFocus={(event) => {
            following.current = event.target !== event.currentTarget
          }}
          onBlur={stopFollowing}
          onKeyDown={(event) => {
            if (event.key !== ' ' || !(event.target instanceof HTMLInputElement)) stopFollowing()
          }}
          onPointerDown={stopFollowing}
          onWheel={stopFollowing}
          onClick={(event) => {
            // A pointer click focuses the checkbox again after pointerdown. Space has no click count.
            if (event.detail > 0) stopFollowing()
            if ((editing !== undefined || busy) && event.target instanceof HTMLAnchorElement)
              event.preventDefault()
          }}
          className="-mx-1 space-y-4 overflow-y-auto p-1 max-lg:max-h-[50dvh] lg:min-h-32"
        >
          {blocks.map((block, index) => (
            <NoteBlock
              key={index}
              rows={block.map(({ note, groups }) => ({
                note,
                groups,
                visible: shown.has(note.id),
                checked: selection.has(note.id),
              }))}
              project={props.project}
              toggle={toggle}
            />
          ))}
        </div>
      </section>
      <section className="min-w-0 space-y-4 lg:overflow-y-auto lg:p-1">
        {editing !== undefined ? (
          <Editor
            {...props}
            mode={options.find((m) => m.id === editing)}
            close={() => {
              dirty(false)
              setRestore(editing)
              setEditing(undefined)
            }}
          />
        ) : (
          <>
            <div className="flex items-center justify-between">
              <h2>Failure modes</h2>
              <Button size="sm" autoFocus={restore === 0} onClick={() => setEditing(0)}>
                New mode
              </Button>
            </div>
            {options.map((m) => (
              <article key={m.id} className="space-y-2 rounded-lg border p-4">
                <div className="flex items-center justify-between gap-2">
                  <h2>{m.name}</h2>
                  <Button
                    size="sm"
                    variant="outline"
                    autoFocus={restore === m.id}
                    onClick={() => setEditing(m.id)}
                  >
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
