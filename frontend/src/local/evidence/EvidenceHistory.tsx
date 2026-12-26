import { useCallback } from 'react'
import type { EvidenceSource, HistoricalEvidence, LocalApi } from '../api'
import { itemHref, versionHref } from '../itemRoutes'
import { ReadError } from '../ReadError'
import { useLocalRead } from '../useLocalRead'
import { EvidenceText } from './EvidenceText'

const versionFields = ['producer', 'model', 'prompt', 'code', 'tools', 'dataset'] as const

function selectionLabel(selection: EvidenceSource['selection']) {
  if (!selection || selection.method === 'unknown') return 'Unknown'
  const method = selection.method === 'challenge' ? 'Challenge cases' : 'Random draw'
  return method + (selection.owner_declared ? ' (owner-declared)' : ' (recorded)')
}

function ProvenanceField({ label, value }: { label: string; value?: string | null }) {
  return (
    <div className="min-w-0">
      <dt className="text-secondary">{label}</dt>
      <dd className="whitespace-pre-wrap [overflow-wrap:anywhere]">{value ?? 'Unknown'}</dd>
    </div>
  )
}

export function VersionSource({ entry }: { entry: EvidenceSource }) {
  return (
    <section aria-label="Source provenance" className="space-y-3 rounded-lg border bg-panel p-4">
      <h2>Source provenance</h2>
      <dl className="grid gap-3 sm:grid-cols-2">
        <ProvenanceField label="Source" value={entry.source} />
        <ProvenanceField label="Original filename" value={entry.filename} />
        <ProvenanceField label="Adapter" value={entry.adapter} />
        <ProvenanceField label="Origin" value={entry.origin} />
        <ProvenanceField label="Sampling method" value={selectionLabel(entry.selection)} />
      </dl>
      <h3>Producer versions</h3>
      <dl className="grid gap-3 sm:grid-cols-2">
        {versionFields.map((field) => (
          <ProvenanceField
            key={field}
            label={field.charAt(0).toUpperCase() + field.slice(1)}
            value={entry.versions?.[field]}
          />
        ))}
      </dl>
    </section>
  )
}

export function EvidenceHistoryPanel({
  api,
  project,
  id,
}: {
  api: LocalApi
  project: string
  id: string
}) {
  const result = useLocalRead(
    useCallback((signal) => api.getEvidenceHistory(id, signal), [api, id]),
  )
  return (
    <section className="space-y-3 rounded-lg border bg-panel p-4" aria-label="Evidence history">
      <h2>Evidence history</h2>
      {!result && <p role="status">Loading source versions…</p>}
      {result?.kind === 'error' && (
        <ReadError {...result}>Could not load evidence history.</ReadError>
      )}
      {(result?.kind === 'missing' || result?.kind === 'over-budget') && (
        <p role="status">Evidence history is unavailable.</p>
      )}
      {result?.kind === 'ready' &&
        (result.value.entries.length ? (
          <ol className="divide-y">
            {result.value.entries.map((entry, index) => (
              <li key={entry.id} className="space-y-1 py-2">
                <a className="text-link underline" href={versionHref(project, id, entry.id)}>
                  Open version {index + 1}
                </a>
                <p className="text-secondary [overflow-wrap:anywhere]">
                  {entry.filename ?? 'Unknown filename'} · {entry.source}
                </p>
              </li>
            ))}
          </ol>
        ) : (
          <p>No source versions to show.</p>
        ))}
      {result?.kind === 'ready' && result.value.truncated && (
        <p className="text-warning" role="status">
          This view omits some source versions.
        </p>
      )}
    </section>
  )
}

export function RecordedIdentifiers({
  input_id,
  execution_id,
}: Pick<HistoricalEvidence, 'input_id' | 'execution_id'>) {
  return (
    <section aria-label="Recorded identifiers" className="space-y-3 rounded-lg border bg-panel p-4">
      <h2>Recorded identifiers</h2>
      <dl className="grid gap-3 sm:grid-cols-2">
        <div>
          <dt className="text-secondary">Producer input ID</dt>
          <dd>{input_id ? <EvidenceText value={input_id} /> : 'Unknown'}</dd>
        </div>
        <div>
          <dt className="text-secondary">Producer execution ID</dt>
          <dd>{execution_id ? <EvidenceText value={execution_id} /> : 'Unknown'}</dd>
        </div>
      </dl>
    </section>
  )
}

export function HistoricalEvidencePage({
  api,
  project,
  item,
  entry,
}: {
  api: LocalApi
  project: string
  item: string
  entry: string
}) {
  const result = useLocalRead(
    useCallback((signal) => api.getHistoricalEvidence(item, entry, signal), [api, entry, item]),
  )
  return (
    <div className="space-y-4">
      <a className="text-link underline" href="#/items">
        Back to items
      </a>
      {!result && <p role="status">Loading evidence version…</p>}
      {result?.kind === 'missing' && <h1>Example unavailable</h1>}
      {result?.kind === 'over-budget' && <h1>Evidence version unavailable</h1>}
      {result?.kind === 'error' && (
        <ReadError {...result} heading="Evidence version">
          Could not load this evidence version.
        </ReadError>
      )}
      {result?.kind === 'ready' && (
        <>
          <h1>Evidence version</h1>
          <a className="text-link underline" href={itemHref(project, item)}>
            Back to execution
          </a>
          <VersionSource entry={result.value.entry} />
          <RecordedIdentifiers
            input_id={result.value.input_id}
            execution_id={result.value.execution_id}
          />
          <section
            aria-label="Observed evidence"
            className="space-y-3 rounded-lg border bg-panel p-4"
          >
            <h2>Observed evidence</h2>
            {result.value.truncated && (
              <p className="text-warning" role="status">
                This view omits some saved evidence from this source version.
              </p>
            )}
            {result.value.facts.length ? (
              <dl className="space-y-3">
                {result.value.facts.map(({ label, step_id, value }, index) => (
                  <div key={index} className="[overflow-wrap:anywhere]">
                    <dt className="font-medium">
                      {label}
                      {step_id && ' · Span ' + step_id}
                    </dt>
                    <dd>
                      <EvidenceText value={value} />
                    </dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p>No evidence fields to show in this version.</p>
            )}
          </section>
        </>
      )}
    </div>
  )
}
