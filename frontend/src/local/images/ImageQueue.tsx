import { useCallback, useEffect, useState, type RefObject } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Decisions } from '@/review/local/Decisions'
import {
  accessProblem,
  LocalApiError,
  type ImageChange,
  type ImageReview,
  type LocalApi,
} from '../api'
import { useLocalRead } from '../useLocalRead'
import { Viewer } from './Viewer'
import { BoxViewer } from './BoxViewer'
import { DetectionResults } from './DetectionResults'

type Props = {
  api: LocalApi
  project: string
  initial: ImageReview
  item?: string
  locked: RefObject<boolean>
}

export function ImageQueue({ api, project, initial, item, locked }: Props) {
  const [state, setState] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [draft, setDraft] = useState(false)
  const [error, setError] = useState('')
  const { batch, items, history } = state
  const path = '#/images/' + project + '/' + batch.id
  const active = history.filter((entry) => !entry.reversed)
  const labels = new Map(active.map((entry) => [entry.execution, entry]))
  const last = active.at(-1)
  const eligible = items.filter((entry) => !entry.blocked)
  const excluded = items.length - eligible.length
  const untouched = eligible.filter((entry) => !labels.has(entry.id)).length
  const deferred = eligible.filter((entry) => labels.get(entry.id)?.value === 'Defer').length
  const index = item ? items.findIndex((entry) => entry.id === item) : 0
  const current = items[index]
  useEffect(() => {
    if (!busy && !draft) return
    locked.current = true
    function leave(event: BeforeUnloadEvent) {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', leave)
    return () => {
      locked.current = false
      window.removeEventListener('beforeunload', leave)
    }
  }, [busy, draft, locked])

  async function send(change: ImageChange) {
    setBusy(true)
    setError('')
    try {
      setState(await api.labelImage(batch.id, change))
      locked.current = false
      return true
    } catch (reason) {
      const detail = reason instanceof LocalApiError && reason.status === 409 && reason.problem
      setError(
        accessProblem(reason) ||
          detail ||
          'Could not save this decision. Reopen the batch to check it.',
      )
      return false
    } finally {
      setBusy(false)
    }
  }
  function select(id?: string) {
    if (!id) return
    setError('')
    window.location.hash = path + '/' + id
  }
  function advance() {
    const rest = [...items.slice(index + 1), ...items.slice(0, index)]
    select(rest.find((entry) => !entry.blocked && !labels.has(entry.id))?.id)
  }
  if (!current)
    return (
      <p className="p-5" role="alert">
        Image unavailable.{' '}
        <a className="text-link underline" href="#/images">
          Back to images
        </a>
      </p>
    )
  const label = labels.get(current.id)
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3 lg:px-8">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <h1 className="text-base tracking-normal">
            {batch.source} · {batch.run}
          </h1>
          <div className="flex items-center gap-2">
            <Button
              size="icon"
              variant="outline"
              aria-label="Previous image"
              disabled={busy || draft || !index}
              onClick={() => select(items[index - 1]?.id)}
            >
              <ChevronLeft />
            </Button>
            <span className="font-mono text-xs">
              {index + 1} / {items.length}
            </span>
            <Button
              size="icon"
              variant="outline"
              aria-label="Next image"
              disabled={busy || draft || index + 1 === items.length}
              onClick={() => select(items[index + 1]?.id)}
            >
              <ChevronRight />
            </Button>
          </div>
        </div>
        <p role="status" className="text-sm text-secondary">
          {batch.split === 'test' ? 'Test' : 'Development'} ·{' '}
          {eligible.length - untouched - deferred} done · {deferred} deferred · {untouched}{' '}
          untouched
          {excluded > 0 && ' · ' + excluded + ' excluded'}
        </p>
        <a href="#/images" className="font-medium text-link">
          All batches
        </a>
      </div>
      <ImageDecision
        key={current.id}
        api={api}
        item={current}
        state={state}
        panel={
          batch.rule && (
            <DetectionResults
              state={state}
              item={current}
              disabled={draft || busy}
              reveal={() => void send({ kind: 'reveal', version: state.version })}
            />
          )
        }
        decision={{
          project,
          busy,
          error,
          label,
          revision: 1,
          dirty: setDraft,
          advance,
          history: history.filter((entry) => entry.execution === current.id),
          canUndo: !!last && !draft,
          move: (delta) => {
            if (!draft && !busy) select(items[index + delta]?.id)
          },
          undo: async () => {
            if (last && (await send({ kind: 'undo', target: last.id, version: state.version })))
              select(last.execution)
          },
          save: (change) => send({ ...change, version: state.version }),
        }}
      />
    </>
  )
}

function ImageDecision({
  api,
  item,
  state,
  decision,
  panel,
}: {
  api: LocalApi
  panel: React.ReactNode
  item: ImageReview['items'][number]
  state: ImageReview
  decision: Omit<React.ComponentProps<typeof Decisions>, 'image' | 'trace'>
}) {
  const [loaded, setLoaded] = useState<'ready' | 'error'>()
  const { id: batch, rule } = state.batch
  const result = useLocalRead(
    useCallback(
      (signal) =>
        item.available ? api.originalImage(batch, item.id, signal) : Promise.resolve(null),
      [api, batch, item.id, item.available],
    ),
  )
  const missing = !item.available || (result && result.kind !== 'ready') || loaded === 'error'
  const blocked = missing
    ? 'Image unavailable. Reopen the batch or defer this decision.'
    : loaded !== 'ready'
      ? 'Loading the original…'
      : undefined
  return (
    <Decisions
      key={decision.label?.id ?? 0}
      {...decision}
      image={{
        id: item.id,
        question: rule
          ? 'Did the detector find every ' + rule.name + '?'
          : 'Does the object count match the prompt?',
        guidance: rule
          ? 'Fail if a clear reference has no corresponding prediction at the cutoff. Ignore extra predictions. Defer unclear cases.'
          : 'Pass for an exact count. Fail for a clear mismatch and explain what you see. Defer if the request is unclear or objects overlap.',
        blocked: item.blocked ?? blocked,
        locked: !!state.report,
        panel,
        content: (
          <>
            {rule ? (
              <p className="text-sm text-body">
                <strong>{rule.name}</strong> · Confidence ≥ {rule.confidence} · Image{' '}
                {item.detection?.image_id} · Detector {item.detection?.completion}
              </p>
            ) : (
              <div>
                <p className="mb-1 text-xs font-medium text-secondary">
                  Original prompt · {state.group}
                </p>
                <p className="whitespace-pre-wrap text-lg font-medium">{state.prompt}</p>
              </div>
            )}
            {result?.kind === 'ready' &&
              result.value &&
              !missing &&
              (rule ? (
                <BoxViewer item={item} blob={result.value} onLoad={setLoaded} rule={rule} />
              ) : (
                <Viewer item={item} blob={result.value} onLoad={setLoaded} />
              ))}
            {missing && (
              <p role="alert" className="text-danger">
                The original image could not be opened.
              </p>
            )}
          </>
        ),
      }}
    />
  )
}
