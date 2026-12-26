import { useEffect, useState } from 'react'
import { ArrowLeft, LoaderCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { focusIfLost } from '@/components/utils'
import { ThemeMenu } from '@/layout/ThemeMenu'
import { canUseShortcut } from '@/layout/keys'
import { LocalApiError, accessProblem, projectBusyNotice, type LocalApi } from '@/local/api'
import { modes, type State, type Save } from './session'
import { pages, readPreferences, savePreferences } from './preferences'
import { BlindTests } from '@/judges/blind/BlindTests'
import { Judges } from '@/judges/Judges'
import { Queue } from './Queue'
import { Modes } from './Modes'

const openFailure = 'Could not open review. Check the import server.'

function Pending({ label }: { label: string }) {
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    // Keep fast keyboard saves free of flashing messages.
    const timer = window.setTimeout(() => setVisible(true), 250)
    return () => clearTimeout(timer)
  }, [])
  if (!visible) return null
  return (
    <p
      role="status"
      className="pointer-events-none fixed inset-x-[12px] top-[12px] z-30 mx-auto flex w-fit items-center gap-2 rounded-lg border bg-panel px-3 py-2 text-sm leading-tight font-medium shadow-md max-sm:gap-1.5 max-sm:px-2 max-sm:py-1"
    >
      <LoaderCircle
        aria-hidden="true"
        className="size-4 shrink-0 text-link motion-safe:animate-spin"
      />
      {label}
    </p>
  )
}

export function Workspace({
  api,
  project,
  locked,
}: {
  api: LocalApi
  project: string
  locked: React.RefObject<boolean>
}) {
  const [state, setState] = useState<State>()
  const [attempt, setAttempt] = useState(0)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [pending, setPending] = useState('')
  const busy = !!pending
  const [dirty, setDirty] = useState(false)
  const [page, setPage] = useState('Outcome')
  const [active, setActive] = useState(0)
  const [positions, setPositions] = useState<Record<number, string>>({})
  const [filters, setFilters] = useState<Record<number, string>>({})
  const options = state ? modes(state) : []
  const mode =
    page === 'Failure modes'
      ? (options.find((item) => item.id === active) ?? options[0])
      : undefined
  const key = mode?.id ?? 0
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    api
      .updateReview({ kind: 'open' }, signal)
      .then((data) => {
        if (signal.aborted) return
        const view = readPreferences(project)
        if (view === null) setNotice('Queue preferences could not be loaded. Using defaults.')
        if (view) {
          setPage(view.page)
          setActive(view.active)
          setPositions(view.positions)
          setFilters(view.filters)
        }
        setState(data)
      })
      .catch((reason: unknown) => {
        if (!signal.aborted) setError(accessProblem(reason) ?? openFailure)
      })
    return () => controller.abort()
  }, [api, project, attempt])
  useEffect(() => {
    if (state && !savePreferences(project, { page, active, positions, filters })) {
      setNotice(
        'Queue preferences could not be saved in this browser. Decisions stay in the project.',
      )
    }
  }, [project, state, page, active, positions, filters])
  function allow() {
    if (busy || dirty) return false
    setError('')
    return true
  }
  useEffect(() => {
    locked.current = busy || dirty
    function leave(event: BeforeUnloadEvent) {
      if (dirty || busy) event.preventDefault()
    }
    function keydown(event: KeyboardEvent) {
      if (!canUseShortcut(event) || event.metaKey || event.ctrlKey || !mode) return
      const next = options[Number(event.key) - 1]
      if (next && allow()) {
        event.preventDefault()
        setActive(next.id)
      }
    }
    window.addEventListener('beforeunload', leave)
    window.addEventListener('keydown', keydown)
    return () => {
      locked.current = false
      window.removeEventListener('beforeunload', leave)
      window.removeEventListener('keydown', keydown)
    }
  })
  if (!state)
    return error ? (
      <main className="page space-y-3">
        <h1>Review unavailable</h1>
        <p role="alert">{error}</p>
        <div className="flex items-center gap-4">
          {(error === projectBusyNotice || error === openFailure) && (
            <Button
              ref={focusIfLost}
              onClick={() => {
                setError('')
                setAttempt((n) => n + 1)
              }}
            >
              Try again
            </Button>
          )}
          <a className="text-link underline" href="#/items">
            Back to Items
          </a>
        </div>
      </main>
    ) : (
      <p className="page" role="status">
        Opening review…
      </p>
    )
  const save: Save = async (change) => {
    if (busy) return false
    setPending('Saving changes…')
    setError('')
    try {
      const next = await api.updateReview({ ...change, version: state.version })
      if (
        change.kind === 'define' &&
        change.mode &&
        modes(next).find((m) => m.id === change.mode)?.revision !==
          options.find((m) => m.id === change.mode)?.revision
      ) {
        setPositions((prev) => ({ ...prev, [change.mode]: '' }))
        setFilters((prev) => ({ ...prev, [change.mode]: 'All' }))
      }
      setState(next)
      return true
    } catch (reason) {
      setError(
        accessProblem(reason) ??
          (reason instanceof LocalApiError && reason.status === 413
            ? 'Trace evidence exceeds the display budget. Defer or leave it unreviewed.'
            : undefined) ??
          (reason instanceof LocalApiError && reason.status === 409 ? reason.problem : undefined) ??
          'Save failed. Check the fields and try again.',
      )
      return false
    } finally {
      setPending('')
    }
  }
  return (
    <>
      <header className="flex min-h-14 flex-wrap items-center justify-between gap-2 border-b px-3 py-2 sm:px-5">
        <Button asChild size="sm" variant="ghost">
          <a
            href="#/items"
            aria-disabled={dirty || busy}
            className="aria-disabled:cursor-not-allowed aria-disabled:opacity-45"
            onClick={(event) => {
              if (!allow()) event.preventDefault()
            }}
          >
            <ArrowLeft />
            Items
          </a>
        </Button>
        <nav
          aria-label="Review queues"
          className="flex flex-wrap gap-1 max-md:order-last max-md:w-full"
        >
          {pages.map((name) => (
            <Button
              size="sm"
              key={name}
              className="max-sm:h-9 max-sm:grow max-sm:basis-[30%] max-sm:px-1"
              variant={page === name ? 'soft' : 'ghost'}
              aria-pressed={page === name}
              disabled={dirty || busy}
              onClick={() => {
                if (allow()) setPage(name)
              }}
            >
              {name}
            </Button>
          ))}
        </nav>
        <ThemeMenu />
      </header>
      <div className="review-frame">
        {pending && <Pending label={pending} />}
        {notice && (
          <p role="status" className="bg-muted px-5 py-2 text-sm">
            {notice}
          </p>
        )}
        {error && page === 'Group notes' && (
          <p role="alert" className="bg-muted px-5 py-2 text-danger">
            {error}
          </p>
        )}
        {dirty && (
          <p role="status" className="bg-muted px-5 py-2 text-sm text-secondary">
            Save or discard your draft before leaving.
          </p>
        )}
        {page === 'Group notes' ? (
          <Modes
            api={api}
            project={project}
            state={state}
            save={save}
            busy={busy}
            dirty={setDirty}
          />
        ) : page === 'Judges' && options.length ? (
          <Judges
            api={api}
            project={project}
            state={state}
            active={active}
            select={setActive}
            busy={busy}
            setPending={setPending}
            dirty={dirty}
            setDirty={setDirty}
          />
        ) : page === 'Blind tests' && options.length ? (
          <BlindTests
            api={api}
            state={state}
            active={active}
            select={setActive}
            busy={busy}
            setPending={setPending}
            openJudges={() => setPage('Judges')}
          />
        ) : page !== 'Outcome' && !mode ? (
          <main className="page space-y-4">
            <h1>No failure modes yet</h1>
            <p>Group failure notes and write a decision rule to start this pass.</p>
            <Button onClick={() => setPage('Group notes')}>Create a mode</Button>
          </main>
        ) : (
          <>
            {mode && (
              <div
                role="region"
                aria-label="Rubric selection"
                className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b px-5 py-2 text-sm"
              >
                <label className="shrink-0" htmlFor="active-mode">
                  Active rubric
                </label>
                <select
                  className="min-w-0 grow basis-32 rounded-md border bg-background p-1.5"
                  id="active-mode"
                  disabled={busy || dirty}
                  value={mode.id}
                  onChange={(event) => setActive(Number(event.target.value))}
                >
                  {options.map((m, i) => (
                    <option key={m.id} value={m.id}>
                      {i + 1}. {m.name} · v{m.revision}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <Queue
              project={project}
              api={api}
              key={key}
              state={state}
              mode={mode}
              save={save}
              busy={busy}
              error={error}
              hasDraft={dirty}
              dirty={(value) => {
                if (!value) setError('')
                setDirty(value)
              }}
              allow={allow}
              position={positions[key]}
              select={(id) => setPositions((prev) => ({ ...prev, [key]: id }))}
              filter={filters[key] ?? 'All'}
              setFilter={(value) => setFilters((prev) => ({ ...prev, [key]: value }))}
            />
          </>
        )}
      </div>
    </>
  )
}
