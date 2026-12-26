import { useCallback, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { focusIfLost } from '@/components/utils'
import { LocalApiError, accessProblem, type EvidenceReview, type LocalApi } from '../api'
import { itemHref } from '../itemRoutes'
import { ReadError } from '../ReadError'
import { useLocalRead } from '../useLocalRead'
import { EvidenceText } from './EvidenceText'
import { ReviewCases } from './ReviewCases'
import type { ReviewChoice } from './ReviewForm'

function DecisionHistory({ decisions }: { decisions: EvidenceReview['decisions'] }) {
  return (
    <section aria-label="Review decisions" className="space-y-3 rounded-lg border bg-panel p-4">
      <h2>Review decisions</h2>
      {decisions.length ? (
        <ol className="divide-y">
          {decisions.map((decision, index) => (
            <li key={index} className="space-y-1 py-2 [overflow-wrap:anywhere]">
              <p className="font-medium">
                <span>{decision.current ? 'Current decision' : 'Superseded decision'}</span>
                {' · ' + decision.label}
                {decision.step_id && ' · Span ' + decision.step_id}
              </p>
              {decision.value && <EvidenceText value={decision.value} />}
              {decision.decision && (
                <p>
                  {decision.decision === 'replay'
                    ? 'Same execution (replay)'
                    : 'Separate executions'}
                </p>
              )}
              <p className="whitespace-pre-wrap">{decision.reason}</p>
            </li>
          ))}
        </ol>
      ) : (
        <p>No decisions recorded.</p>
      )}
    </section>
  )
}

function ReviewRead({
  api,
  item,
  project,
  saved,
  reload,
}: {
  api: LocalApi
  item: string
  project: string
  saved: boolean
  reload: (saved: boolean) => void
}) {
  const result = useLocalRead(
    useCallback((signal) => api.getEvidenceReview(item, signal), [api, item]),
  )
  if (result?.kind === 'ready') {
    return (
      <ReviewView api={api} project={project} data={result.value} saved={saved} reload={reload} />
    )
  }
  return (
    <>
      {saved && <p role="status">Decision saved.</p>}
      {!result && <p role="status">Loading evidence review…</p>}
      {result?.kind === 'missing' && <h1>Example unavailable</h1>}
      {result?.kind === 'over-budget' && <h1>Evidence review unavailable</h1>}
      {result?.kind === 'error' && (
        <ReadError {...result} heading="Review evidence">
          Could not load evidence review.
        </ReadError>
      )}
    </>
  )
}

type SaveState =
  'idle' | 'saving' | 'busy' | 'stale' | 'unconfirmed' | 'missing' | { access: string }

function reviewFailure(error: unknown): SaveState {
  if (error instanceof LocalApiError && error.problem === 'project_busy') return 'busy'
  const access = accessProblem(error)
  if (access) return { access }
  if (error instanceof LocalApiError) {
    if (error.status === 404) return 'missing'
    if (error.problem === 'evidence_review_stale') return 'stale'
  }
  return 'unconfirmed'
}

function ReviewView({
  api,
  project,
  data,
  saved,
  reload,
}: {
  api: LocalApi
  project: string
  data: EvidenceReview
  saved: boolean
  reload: (saved: boolean) => void
}) {
  const [state, setState] = useState<SaveState>('idle')
  const [submitted, setSubmitted] = useState<string>()
  const locked = useRef(false)
  const canSave = !!data.snapshot
  const hasCases = !!(data.conflicts.length || data.matches.length || data.input)

  async function save(choice: ReviewChoice) {
    if (!data.snapshot || !canSave || locked.current) return
    locked.current = true
    setSubmitted(choice.choice)
    setState('saving')
    try {
      await api.saveEvidenceReview(data.run.item, { ...choice, snapshot: data.snapshot })
      reload(true)
    } catch (error) {
      const failure = reviewFailure(error)
      // A busy project saved nothing, so the same decision can be sent again.
      locked.current = failure !== 'busy'
      setState(failure)
    }
  }

  if (state === 'missing') return <h1>Example unavailable</h1>
  if (typeof state === 'object') return <p role="alert">{state.access}</p>

  const mustReload = state === 'stale' || state === 'unconfirmed'
  return (
    <>
      <h1>Review evidence</h1>
      <a className="text-link underline" href={itemHref(project, data.run.item)}>
        Back to execution
      </a>
      {mustReload ? (
        <div className="space-y-2 rounded-lg border bg-panel p-4">
          <p className="text-warning" role="alert">
            {state === 'stale'
              ? 'This review is out of date. Reload the evidence before making a decision.'
              : 'Saving this decision could not be confirmed. Reload the evidence before trying again.'}
          </p>
          <Button type="button" ref={focusIfLost} onClick={() => reload(false)}>
            Reload evidence
          </Button>
        </div>
      ) : (
        <>
          {saved && state === 'idle' && (
            <p role="status" tabIndex={-1} ref={focusIfLost}>
              Decision saved.
            </p>
          )}
          <p className="text-secondary">
            Decisions keep the original evidence. They do not establish eligibility for independent
            validation.
          </p>
          {data.truncated && canSave ? (
            <p className="text-warning" role="status">
              Some fields are read-only. You can still resolve the choices shown here.
            </p>
          ) : data.truncated || (hasCases && !canSave) ? (
            <p className="text-warning" role="status">
              This view is incomplete. You cannot save a decision from it.
            </p>
          ) : !hasCases ? (
            <p>No decisions are needed for the evidence shown.</p>
          ) : null}
          <ReviewCases
            project={project}
            review={data}
            submitted={submitted}
            disabled={state === 'saving'}
            onSave={canSave ? (choice) => void save(choice) : undefined}
          />
          <DecisionHistory decisions={data.decisions} />
        </>
      )}
    </>
  )
}

export function EvidenceReviewPage({
  api,
  project,
  item,
}: {
  api: LocalApi
  project: string
  item: string
}) {
  const [load, setLoad] = useState({ generation: 0, saved: false })
  return (
    <div className="space-y-4">
      <a className="text-link underline" href="#/items">
        Back to items
      </a>
      <ReviewRead
        key={load.generation}
        api={api}
        project={project}
        item={item}
        saved={load.saved}
        reload={(saved) => setLoad((current) => ({ generation: current.generation + 1, saved }))}
      />
    </div>
  )
}
