import { memo, useCallback } from 'react'
import type { Execution, ItemReadApi, WorkspaceConnection } from './api'
import { itemHref, reviewHref } from './itemRoutes'
import { EvidenceText } from './evidence/EvidenceText'
import { LongText } from './evidence/LongText'
import { EvidenceHistoryPanel } from './evidence/EvidenceHistory'
import { ReadError } from './ReadError'
import { useLocalRead } from './useLocalRead'
import { TraceEvidence } from './TraceEvidence'
import { ReviewOutcome } from './ReviewOutcome'
import { RunHelp } from './RunHelp'

export function DemoItems({ api, project }: { api: ItemReadApi; project: string }) {
  const result = useLocalRead(api.listItems)
  return (
    <div className="space-y-4">
      <h1>Items</h1>
      {!result && <p role="status">Loading executions…</p>}
      {result && result.kind !== 'ready' && (
        <ReadError {...result}>Could not load Items.</ReadError>
      )}
      {result?.kind === 'ready' &&
        result.value.items.map(({ id }) => (
          <a key={id} className="text-link underline" href={itemHref(project, id)}>
            Open sample execution
          </a>
        ))}
    </div>
  )
}

function EvidenceSection({
  label,
  text,
  kind,
  unavailable,
}: {
  label: string
  text: string | null
  kind: Execution['input_kind']
  unavailable: string
}) {
  return (
    <section aria-label={label} className="space-y-2 rounded-lg border bg-panel p-4">
      <div className="flex items-center gap-2">
        <h2>{label}</h2>
        {kind && <span className="badge capitalize">{kind}</span>}
      </div>
      {text ? (
        <LongText text={text} />
      ) : (
        <p className="text-secondary">{text === '' ? 'Empty text' : unavailable}</p>
      )}
    </section>
  )
}

const missingOutcome = {
  response: 'No response text available',
  error: 'The execution returned an error without details',
  missing: 'No response was recorded',
  unresolved: 'The available evidence does not establish a response',
}

export const ExecutionDetail = memo(function ExecutionDetail({
  item,
  blind,
  inQueue,
}: {
  item: Execution
  blind?: boolean
  inQueue?: boolean
}) {
  const { outcome } = item
  const hasTrace = !!item.trace || item.trace_unavailable
  return (
    <>
      {!inQueue && (
        <h1 className="flex flex-wrap items-center gap-x-3 gap-y-1">
          Execution
          <span className="font-mono text-sm font-medium tracking-normal text-secondary [overflow-wrap:anywhere]">
            {item.id}
          </span>
        </h1>
      )}
      <dl className="grid gap-3 text-[13px] text-secondary sm:grid-cols-[1fr_2fr]">
        <div>
          <dt>Source</dt>
          <dd className="text-foreground [&_pre]:max-h-20">
            <LongText text={item.source} />
          </dd>
        </div>
        <div>
          <dt>Producer ID</dt>
          <dd className="flex flex-wrap items-start gap-x-2 text-foreground [&_pre]:max-h-20">
            <LongText text={item.execution_id ?? 'Not recorded'} />
            {item.execution_id_kind && (
              <span className="badge shrink-0 capitalize">{item.execution_id_kind}</span>
            )}
          </dd>
        </div>
      </dl>
      {item.conflicting === true && (
        <p className="text-warning">Evidence conflicts. This view does not select a version.</p>
      )}
      {item.conflicting === null && (
        <p className="text-warning">Conflict status could not be determined.</p>
      )}
      {item.unresolved && (
        <p className="text-warning">Some execution evidence still needs review.</p>
      )}
      {inQueue && !blind ? (
        <ReviewOutcome item={item} />
      ) : (
        <>
          <EvidenceSection
            label="Input"
            text={item.input}
            kind={item.input_kind}
            unavailable="No input available"
          />
          {hasTrace && outcome.state === 'unresolved' ? (
            !item.trace_unavailable && (
              <p className="text-secondary">No separate final answer is available in this view.</p>
            )
          ) : outcome.state === 'error' ? (
            <EvidenceSection
              label="Execution error"
              text={outcome.text ?? null}
              kind={outcome.kind ?? null}
              unavailable={missingOutcome.error}
            />
          ) : (
            <EvidenceSection
              label="Actual response"
              text={outcome.text ?? null}
              kind={outcome.kind ?? null}
              unavailable={missingOutcome[outcome.state]}
            />
          )}
          {!blind && (!hasTrace || item.reference_kind !== null) && (
            <EvidenceSection
              label="Reference"
              text={item.reference}
              kind={item.reference_kind}
              unavailable="No reference recorded"
            />
          )}
        </>
      )}
      {!!item.evidence?.length && (
        <section aria-label="Ordered evidence" className="space-y-3 rounded-lg border bg-panel p-4">
          <h2>Ordered evidence</h2>
          <dl className="space-y-3">
            {item.evidence.map(({ label, value }) => (
              <div key={label} className="[overflow-wrap:anywhere]">
                <dt className="font-medium">{label}</dt>
                <dd>
                  <EvidenceText value={value} />
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {item.trace && <TraceEvidence trace={item.trace} />}
      {item.trace_unavailable && (
        <p role="status">
          A safe trace summary is unavailable. The original evidence is still retained.
        </p>
      )}
    </>
  )
})

export function ExecutionPage({ api, id, project, mode }: WorkspaceConnection & { id: string }) {
  const result = useLocalRead(useCallback((signal) => api.getItem(id, signal), [api, id]))
  return (
    <div className="space-y-4">
      <a className="inline-block text-link underline" href="#/items">
        Back to items
      </a>
      {!result && <p role="status">Loading execution…</p>}
      {result?.kind === 'error' && (
        <ReadError {...result} heading="Execution">
          Could not load this execution.
        </ReadError>
      )}
      {result?.kind === 'missing' && <h1>Example unavailable</h1>}
      {result?.kind === 'over-budget' && (
        <div className="space-y-2" role="status">
          <h1>Execution evidence unavailable</h1>
          <p>
            The evidence exceeds the limit for this view. The original evidence is still retained.
          </p>
        </div>
      )}
      {result?.kind === 'ready' && (
        <>
          <ExecutionDetail item={result.value} />
          {mode === 'local' && (
            <>
              <a className="text-link underline" href={reviewHref(project, result.value.id)}>
                Review evidence
              </a>
              {result.value.input != null &&
                !result.value.unresolved &&
                result.value.conflicting === false && <RunHelp kind="item" id={result.value.id} />}
              <EvidenceHistoryPanel api={api} project={project} id={result.value.id} />
            </>
          )}
        </>
      )}
    </div>
  )
}
