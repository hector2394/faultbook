import { useEffect, useMemo, useState } from 'react'
import { Button } from '@/components/ui/button'
import { accessProblem, LocalApiError, type LocalApi } from '@/local/api'
import { LongText } from '@/local/evidence/LongText'
import { control } from '@/review/local/fields'
import { modes, type State, type Mode } from '@/review/local/session'
import { ModeHeader } from './ModeHeader'
import { Configuration, initial, type Settings } from './Settings'
import { History, Changes } from './History'
import { CostApproval } from './paid/CostApproval'

type Props = {
  api: LocalApi
  project: string
  state: State
  active: number
  select: (id: number) => void
  busy: boolean
  setBusy: (busy: boolean) => void
  dirty: boolean
  setDirty: (dirty: boolean) => void
}
type Command = Parameters<LocalApi['updateJudge']>[0]
type Data = Awaited<ReturnType<LocalApi['updateJudge']>>
type WithoutMode<T> = T extends Command ? Omit<T, 'mode' | 'rubric'> : never

export function Judges(props: Props) {
  const options = modes(props.state)
  const mode = options.find((m) => m.id === props.active) ?? options[0]!
  return (
    <main className="page w-full space-y-6 overflow-y-auto [overflow-wrap:anywhere]">
      <ModeHeader
        title="Judges"
        about="Development only · Packaged checks run on this computer · Model judges send evidence to OpenAI and cost money"
        options={options}
        mode={mode}
        select={props.select}
        disabled={props.dirty || props.busy}
      />
      <Editor key={mode.id} {...props} mode={mode} />
    </main>
  )
}

function problem(error: unknown) {
  return (
    accessProblem(error) ??
    (error instanceof LocalApiError ? error.problem : undefined) ??
    'Check the parameters, evidence fields and placeholders. Reload if the project changed.'
  )
}

function Editor({
  api,
  project,
  state,
  mode,
  busy,
  setBusy,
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
    const choices = state.items.map((trace, index) =>
      eligible.has(trace.id) ? (
        <option key={trace.id} value={trace.id}>
          Trace #{index + 1} · Evidence v{trace.revision}
        </option>
      ) : null,
    )
    return { items, choices }
  }, [data?.eligible, state.items])
  const item = items.find((t) => t.id === selected) ?? items[0]
  const running = data?.runs.some((run) => run.status === 'running')
  const paid = latest?.snapshot.settings.rule.check === 'model'
  useEffect(() => {
    let live = true
    let timer: number
    async function read() {
      try {
        const next = await api.updateJudge({
          kind: 'inspect',
          mode: mode.id,
          rubric: mode.revision,
        })
        if (!live) return
        setData(next)
        setRunUnknown(false)
      } catch (error) {
        if (live) setError(problem(error))
      }
    }
    if (!error && (!data || running || runUnknown))
      timer = window.setTimeout(read, running ? 500 : 0)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [api, mode.id, mode.revision, data, running, runUnknown, error])
  function discard() {
    setDraft(undefined)
    setApproved(undefined)
    setReason('')
    setDirty(false)
    setError('')
    setPreview('')
  }
  async function submit(action: WithoutMode<Command>) {
    setBusy(true)
    setError('')
    setPreview('')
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
      setData(next)
    } catch (error) {
      // The price may be the reason for the refusal, so it has to be asked for again.
      if (action.kind === 'run' || action.kind === 'quote')
        setData((now) => now && { ...now, quote: null })
      if (action.kind === 'run' && !(error instanceof LocalApiError)) {
        setRunUnknown(true)
        setError('Run status unknown. Refresh to see whether the run started.')
      } else {
        setError(problem(error))
      }
    } finally {
      setBusy(false)
    }
  }
  const warning = error && (
    <div role="alert" className="text-danger">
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
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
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
              Stale revision. Check the rubric and evidence, then save a new draft.
            </p>
          )}
          <fieldset className="min-w-0 space-y-4" disabled={locked}>
            <Configuration
              value={settings}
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
                  disabled={!items.length}
                  onClick={() =>
                    submit({
                      kind: !latest.frozen ? 'freeze' : paid ? 'quote' : 'run',
                      candidate: latest.id,
                      batch: data.batch,
                    })
                  }
                >
                  {latest.frozen
                    ? (paid ? 'See the cost for ' : 'Run on ') +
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
        <History
          data={data}
          project={project}
          state={state}
          disabled={locked || dirty}
          reveal={(run, execution) =>
            submit({ kind: 'reveal', run, execution, review_version: state.version })
          }
        />
      </section>
      <aside className="min-w-0 space-y-5">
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
              {preview && data.instructions && (
                <div className="whitespace-pre-wrap">
                  <h3>Rendered instructions · for review only</h3>
                  <p>{data.instructions}</p>
                </div>
              )}
              {preview && (
                <div className="rounded-md bg-muted p-3 text-xs">
                  <LongText text={preview} />
                </div>
              )}
            </>
          )}
        </section>
      </aside>
    </div>
  )
}
