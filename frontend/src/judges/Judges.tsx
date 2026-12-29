import { useCallback, useEffect, useMemo, useState } from 'react'
import { Button } from '@/components/ui/button'
import { focusPanel, keepFocusVisible } from '@/components/utils'
import type { LocalApi } from '@/local/api'
import { LongText } from '@/local/evidence/LongText'
import { itemHref } from '@/local/itemRoutes'
import { control } from '@/review/local/fields'
import { modes, type State, type Mode } from '@/review/local/session'
import { ModeHeader } from './ModeHeader'
import { Configuration, initial, type Settings } from './Settings'
import { judgeProblem, outcomeUnknown, useStatusCheck } from './useStatusCheck'
import { History, Changes } from './History'
import { CostApproval } from './paid/CostApproval'

type Props = {
  api: LocalApi
  project: string
  state: State
  active: number
  select: (id: number) => void
  busy: boolean
  setPending: (label: string) => void
  dirty: boolean
  setDirty: (dirty: boolean) => void
}
type Command = Parameters<LocalApi['updateJudge']>[0]
type Data = Awaited<ReturnType<LocalApi['updateJudge']>>
type WithoutMode<T> = T extends Command ? Omit<T, 'mode' | 'rubric'> : never

// The batch identifies the eligible traces and their order.
function reuseChoices(next: Data) {
  return (previous?: Data) =>
    previous?.batch === next.batch ? { ...next, eligible: previous.eligible } : next
}

const progress = {
  inspect: 'Opening judges…',
  preview: 'Preparing preview…',
  save: 'Saving draft…',
  freeze: 'Freezing revision…',
  quote: 'Checking cost…',
  run: 'Starting run…',
  reveal: 'Revealing result…',
}

export function Judges(props: Props) {
  const options = modes(props.state)
  const mode = options.find((m) => m.id === props.active) ?? options[0]!
  return (
    <main
      ref={keepFocusVisible}
      onClick={(event) => {
        if (
          (props.busy || props.dirty) &&
          event.target instanceof Element &&
          event.target.closest('a')
        )
          event.preventDefault()
      }}
      className="page w-full space-y-6 overflow-y-auto [overflow-wrap:anywhere]"
    >
      <ModeHeader
        title="Judges"
        about="Development only · Packaged checks run here. Model judges need your approval before sending evidence."
        options={options}
        mode={mode}
        select={props.select}
        disabled={props.dirty || props.busy}
      />
      <Editor key={mode.id} {...props} mode={mode} />
    </main>
  )
}

function Editor({
  api,
  project,
  state,
  mode,
  busy,
  setPending,
  dirty,
  setDirty,
}: Props & { mode: Mode }) {
  const [data, setData] = useState<Data>()
  const [runUnknown, setRunUnknown] = useState(false)
  const [approved, setApproved] = useState<string[]>()
  const [draft, setDraft] = useState<Settings>()
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [selected, setSelected] = useState('')
  const [preview, setPreview] = useState('')
  const [revealed, setRevealed] = useState<{ run: number; execution: string }>()
  const latest = data?.candidates.at(-1)
  const settings = draft ?? latest?.snapshot.settings ?? initial
  const sources = data?.sources.filter((s) => settings.fields.includes(s.field)) ?? []
  const approvals = sources.map((s) => s.token)
  const authorized =
    !sources.length ||
    JSON.stringify(approved ?? latest?.snapshot.approvals) === JSON.stringify(approvals)
  const { items, choices } = useMemo(() => {
    const eligible = new Set(data?.eligible)
    const items = state.items.filter((trace) => eligible.has(trace.id))
    // Matching fragment IDs spare the accessibility tree a page search per result link.
    const choices = state.items.map((trace, index) =>
      eligible.has(trace.id) ? (
        <option key={trace.id} id={itemHref(project, trace.id).slice(1)} value={trace.id}>
          {`Trace #${index + 1} · Evidence v${trace.revision}`}
        </option>
      ) : null,
    )
    return { items, choices }
  }, [project, data?.eligible, state.items])
  const item = items.find((t) => t.id === selected) ?? items[0]
  const running = data?.runs.find((run) => run.status === 'running')
  const model = latest?.snapshot.settings.rule.check === 'model'
  const schedule = useStatusCheck()
  useEffect(() => {
    if (error || (data && !running && !runUnknown)) return
    async function read(signal: AbortSignal) {
      try {
        const next = await api.updateJudge(
          { kind: 'inspect', mode: mode.id, rubric: mode.revision },
          signal,
        )
        if (signal.aborted) return
        setData(reuseChoices(next))
        setRunUnknown(false)
      } catch (error) {
        if (signal.aborted) return
        setError(
          judgeProblem(
            error,
            running || runUnknown
              ? 'Could not check the run. You can retry without starting it again.'
              : 'Could not load judges. Check that the local server is running.',
          ),
        )
      }
    }
    return schedule(read, running, !model && running?.candidate === latest?.id)
  }, [api, mode.id, mode.revision, data, running, runUnknown, error, schedule, model, latest?.id])
  const discard = useCallback(() => {
    setDraft(undefined)
    setApproved(undefined)
    setReason('')
    setDirty(false)
    setError('')
    setPreview('')
  }, [setDirty])
  const submit = useCallback(
    async (action: WithoutMode<Command>) => {
      setPending(progress[action.kind])
      setError('')
      setPreview('')
      if (action.kind === 'quote') setData((now) => now && { ...now, quote: null })
      try {
        const next = await api.updateJudge({ ...action, mode: mode.id, rubric: mode.revision })
        if (action.kind === 'preview') {
          if (next.candidates.at(-1)?.id !== latest?.id) {
            setError('Another tab changed this judge. Reload the page.')
            return
          }
          setPreview(
            next.missing ??
              JSON.stringify(next.request ? JSON.parse(next.request) : next.preview, null, 2),
          )
        }
        if (action.kind === 'save') discard()
        if (action.kind === 'reveal') setRevealed(action)
        setData(reuseChoices(next))
      } catch (error) {
        // The price may be the reason for the refusal, so it has to be asked for again.
        if (action.kind === 'run') setData((now) => now && { ...now, quote: null })
        if (action.kind === 'run' && outcomeUnknown(error)) {
          setRunUnknown(true)
          setError('Run status unknown. Refresh to see whether the run started.')
        } else {
          setError(
            judgeProblem(
              error,
              'Check the parameters, evidence fields and placeholders. Reload if the project changed.',
            ),
          )
        }
      } finally {
        setPending('')
      }
    },
    [api, discard, latest?.id, mode.id, mode.revision, setPending],
  )
  const reveal = useCallback(
    (run: number, execution: string) =>
      submit({ kind: 'reveal', run, execution, review_version: state.version }),
    [submit, state.version],
  )
  const warning = error && (
    <div ref={focusPanel} tabIndex={-1} role="alert" className="scroll-mt-2 text-danger">
      <p>{error}</p>
      {(!data || running || runUnknown) && (
        <Button onClick={() => setError('')}>Retry loading judges</Button>
      )}
    </div>
  )
  if (!data) return warning || <p role="status">Opening judges…</p>
  if (
    data.items.length !== state.items.length ||
    data.items.some(
      (t, i) => t.id !== state.items[i]?.id || t.revision !== state.items[i]?.revision,
    )
  )
    return <p role="alert">Development evidence changed. Reload to review the latest traces.</p>
  const locked = busy || !!running || runUnknown
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:grid-rows-[auto_1fr]">
      <section className="min-w-0 space-y-4">
        <div className="rounded-lg border p-5 space-y-4">
          <h2>
            {dirty
              ? 'New draft'
              : latest
                ? 'Judge #' + latest.id + (latest.frozen ? ' · Frozen' : ' · Draft')
                : 'Create a judge'}
          </h2>
          {latest?.stale && (
            <p className="text-warning">
              Stale revision. Check the rubric, evidence and destination, then save a new draft.
            </p>
          )}
          {latest?.snapshot.settings.rule.check === 'tool_errors' &&
            latest.snapshot.check_version < 4 &&
            settings.rule.check === 'tool_errors' && (
              <p className="text-warning">
                This saved revision requires an exact count. Preview uses the current check. Save
                and freeze a new revision to use error ranges.
              </p>
            )}
          <fieldset className="min-w-0 space-y-4" disabled={locked}>
            <Configuration
              value={settings}
              models={data.models}
              change={(next) => {
                if (next.fields !== settings.fields) setApproved([])
                setDraft(next)
                setDirty(true)
                setPreview('')
                setError('')
              }}
            />
            {sources.length > 0 && (
              <div className="space-y-2">
                <h3>JSONL sources and paths</h3>
                {sources.map((s) => (
                  <p key={s.token} className="font-mono text-sm whitespace-pre-wrap">
                    {s.source} · {s.field} · {s.path} · {s.token.slice(0, 8)}
                  </p>
                ))}
                <label>
                  <input
                    type="checkbox"
                    checked={authorized}
                    onChange={(event) => {
                      setApproved(event.target.checked ? approvals : [])
                      setDirty(true)
                      setPreview('')
                    }}
                  />{' '}
                  Approve selected JSONL fields
                </label>
              </div>
            )}
            <label className="block">
              Reason for this revision
              <input
                maxLength={4000}
                className={control}
                value={reason}
                onChange={(e) => {
                  setReason(e.target.value)
                  setDirty(true)
                }}
              />
            </label>
            {latest && dirty && (
              <Changes before={latest.snapshot} after={{ ...latest.snapshot, settings }} />
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                disabled={!reason.trim() || !authorized}
                onClick={() =>
                  submit({ kind: 'save', approvals, reason, settings, previous: latest?.id ?? 0 })
                }
              >
                Save draft
              </Button>
              {dirty && (
                <Button variant="ghost" onClick={discard}>
                  Discard
                </Button>
              )}
              {latest && !dirty && !latest.stale && (
                <Button
                  className="h-auto min-h-9 max-w-full whitespace-normal py-2"
                  disabled={!items.length}
                  onClick={() =>
                    submit({
                      kind: !latest.frozen ? 'freeze' : model ? 'quote' : 'run',
                      candidate: latest.id,
                      batch: data.batch,
                    })
                  }
                >
                  {latest.frozen
                    ? (model ? 'See the cost for ' : 'Run on ') +
                      items.length +
                      ' development ' +
                      (items.length === 1 ? 'trace' : 'traces')
                    : 'Freeze revision'}
                </Button>
              )}
            </div>
          </fieldset>
          {warning}
        </div>
        {latest && !dirty && data.quote && (
          <CostApproval
            key={data.quote.token}
            api={api}
            quote={data.quote}
            busy={busy}
            setPending={setPending}
            approve={() =>
              submit({
                kind: 'run',
                candidate: latest.id,
                batch: data.batch,
                approval: data.quote?.token,
              })
            }
            cancel={() => setData({ ...data, quote: null })}
          />
        )}
      </section>
      <aside className="min-w-0 space-y-5 lg:row-span-2">
        <section className="space-y-3 rounded-lg border bg-muted p-5 whitespace-pre-wrap">
          <h2>
            {mode.name} · Rubric v{mode.revision}
          </h2>
          <p>{mode.definition}</p>
          <p>
            <strong>Decision rule</strong> · {mode.rule}
          </p>
          <h3 className="border-t pt-3 font-medium">Approved training examples</h3>
          <p>Pass · {mode.passed}</p>
          <p>Fail · {mode.failed}</p>
        </section>
        <section className="space-y-3 rounded-lg border p-5">
          <h2>Development preview</h2>
          <p className="text-sm text-secondary">
            {items.length} eligible · {state.items.length - items.length} excluded. Runs use all
            eligible traces.
          </p>
          {item && (
            <>
              <select
                aria-label="Development trace"
                className={control}
                value={item.id}
                disabled={locked}
                onChange={(e) => {
                  setSelected(e.target.value)
                  setPreview('')
                }}
              >
                {choices}
              </select>
              <Button
                variant="outline"
                disabled={locked || !authorized}
                onClick={() =>
                  submit({
                    kind: 'preview',
                    approvals,
                    settings,
                    execution: item.id,
                    revision: item.revision,
                  })
                }
              >
                {settings.rule.check === 'model'
                  ? 'Preview exact request'
                  : 'Preview exact payload'}
              </Button>
              {preview && (
                <section
                  ref={focusPanel}
                  tabIndex={-1}
                  aria-label="Preview result"
                  className="scroll-mt-2 space-y-3"
                >
                  {data.instructions && (
                    <div className="whitespace-pre-wrap">
                      <h3>Rendered instructions · for review only</h3>
                      <p>{data.instructions}</p>
                    </div>
                  )}
                  <div className="rounded-md bg-muted p-3 text-xs">
                    <LongText text={preview} />
                  </div>
                </section>
              )}
            </>
          )}
        </section>
      </aside>
      <History
        data={data}
        project={project}
        state={state}
        disabled={locked || dirty}
        reveal={reveal}
        revealed={revealed}
      />
    </div>
  )
}
