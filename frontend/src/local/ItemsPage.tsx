import { useCallback } from 'react'
import type { Execution, ItemReadApi, WorkspaceConnection } from './api'
import { itemHref, reviewHref } from './itemRoutes'
import { EvidenceHistoryPanel } from './evidence/EvidenceHistory'
import { useLocalRead } from './useLocalRead'
import { TraceEvidence } from './TraceEvidence'

export function ItemsPage({
  api,
  project,
  canImport,
}: {
  api: ItemReadApi
  project: string
  canImport: boolean
}) {
  const result = useLocalRead(api.listItems)
  return (
    <div className="space-y-4">
      <h1>Items</h1>
      {!result && <p role="status">Loading executions…</p>}
      {result?.kind === 'error' && <p role="alert">{result.message ?? 'Could not load Items.'}</p>}
      {(result?.kind === 'missing' || result?.kind === 'over-budget') && (
        <p role="alert">Could not load Items.</p>
      )}
      {result?.kind === 'ready' &&
        (result.value.items.length > 0 ? (
          <ul className="divide-y rounded-lg border bg-panel">
            {result.value.items.map(({ id }) => (
              <li key={id} className="p-3">
                <a className="text-link underline" href={itemHref(project, id)}>
                  Execution {id}
                </a>
              </li>
            ))}
          </ul>
        ) : (
          <div className="space-y-2">
            <p>No executions yet</p>
            {canImport && (
              <a className="text-link underline" href="#/import">
                Import an execution file
              </a>
            )}
          </div>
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
        <pre className="font-mono whitespace-pre-wrap [overflow-wrap:anywhere]">{text}</pre>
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

function ExecutionDetail({ item }: { item: Execution }) {
  const { outcome } = item
  const hasTrace = !!item.trace || item.trace_unavailable
  return (
    <>
      <h1>Execution {item.id}</h1>
      <dl className="grid gap-3 text-secondary sm:grid-cols-2">
        <div>
          <dt>Source</dt>
          <dd className="text-foreground [overflow-wrap:anywhere]">{item.source}</dd>
        </div>
        <div>
          <dt>Producer ID</dt>
          <dd className="font-mono text-foreground [overflow-wrap:anywhere]">
            <span>{item.execution_id ?? 'Not recorded'}</span>
            {item.execution_id_kind && (
              <span className="badge ml-2 capitalize">{item.execution_id_kind}</span>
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
      {(!hasTrace || item.reference_kind !== null) && (
        <EvidenceSection
          label="Reference"
          text={item.reference}
          kind={item.reference_kind}
          unavailable="No reference recorded"
        />
      )}
      {item.trace && <TraceEvidence trace={item.trace} />}
      {item.trace_unavailable && (
        <p role="status">
          A safe trace summary is unavailable. The original evidence is still retained.
        </p>
      )}
    </>
  )
}

export function ExecutionPage({ api, id, project, mode }: WorkspaceConnection & { id: string }) {
  const result = useLocalRead(useCallback(() => api.getItem(id), [api, id]))
  return (
    <div className="space-y-4">
      <a className="text-link underline" href="#/items">
        Back to items
      </a>
      {!result && <p role="status">Loading execution…</p>}
      {result?.kind === 'error' && (
        <p role="alert">{result.message ?? 'Could not load this execution.'}</p>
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
              <EvidenceHistoryPanel api={api} project={project} id={result.value.id} />
            </>
          )}
        </>
      )}
    </div>
  )
}
