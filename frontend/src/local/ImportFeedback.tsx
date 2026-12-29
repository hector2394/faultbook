import { LoaderCircle } from 'lucide-react'
import {
  isReserved,
  type ImportSplit,
  type ImportStatus,
  type MappingReuseUnavailable,
} from './api'
import { reservedImportNotice, reservedSamplingLabel } from './sampling'

const mappingReasons: Record<MappingReuseUnavailable, string> = {
  mapping_too_large: 'it exceeds the size limit for saved mappings',
  template_shape_incomplete: 'the file structure differs from this mapping',
  mapping_not_displayable: 'some field selections cannot be displayed safely',
}

function FileRows({ job }: { job: ImportStatus }) {
  if (job.format !== 'jsonl' || isReserved(job.split) || !job.rowSummary) return null
  if (job.status === 'complete' && job.summary.restricted) return null
  const {
    executions,
    duplicate_rows: duplicates,
    anonymous_rows: anonymous,
    examples,
  } = job.rowSummary
  const [first, ...others] = examples
  return (
    <div className="space-y-1">
      <p>
        {job.status === 'complete' && job.rows && `${job.rows} row${job.rows === 1 ? '' : 's'}, `}
        {executions} {anonymous ? '' : 'unique '}execution{executions === 1 ? '' : 's'} in this
        file.
      </p>
      {duplicates > 0 && (
        <div className="space-y-1 rounded-md border border-warning p-3">
          <p>
            <strong>
              {duplicates} duplicate row{duplicates === 1 ? '' : 's'}.
            </strong>{' '}
            Identical rows with the same execution ID count once.
          </p>
          {first && (
            <p>
              Line {first.repeated_line} repeats line {first.first_line}.
            </p>
          )}
          {others.length > 0 && (
            <details>
              <summary className="cursor-pointer text-link">
                More duplicate lines
                {duplicates > examples.length && ` (first ${examples.length} of ${duplicates})`}
              </summary>
              <ul>
                {others.map(({ first_line, repeated_line }) => (
                  <li key={repeated_line}>
                    Line {repeated_line} repeats line {first_line}.
                  </li>
                ))}
              </ul>
            </details>
          )}
          {job.status === 'ready' && <p>Check the original file before confirming.</p>}
        </div>
      )}
      {anonymous > 0 && (
        <p className="text-secondary">
          Faultbook counts {anonymous} row{anonymous === 1 ? '' : 's'} without a mapped execution ID
          separately and cannot check {anonymous === 1 ? 'it' : 'them'} for duplicates.
        </p>
      )}
    </div>
  )
}

function Receipt({ job }: { job: Extract<ImportStatus, { status: 'complete' }> }) {
  const { summary, mappingReuseUnavailable } = job
  const { replay, ...counts } = summary
  return (
    <div className="space-y-3" role="status">
      <h2>Import complete</h2>
      <FileRows job={job} />
      {replay && <p>This file and mapping were already imported.</p>}
      {mappingReuseUnavailable && (
        <p className="text-secondary">
          Mapping not saved for reuse: {mappingReasons[mappingReuseUnavailable]}.
        </p>
      )}
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {Object.entries(counts).map(([label, count]) => (
          <div key={label} className="rounded-md border bg-background p-3">
            <dt className="capitalize text-secondary">{label}</dt>
            <dd className="font-mono text-lg">{count}</dd>
          </div>
        ))}
      </dl>
      <a className="text-link underline" href="#/items">
        View items
      </a>
    </div>
  )
}

function ReservedReceipt({ count, split }: { count: number; split: ImportSplit }) {
  const role = reservedSamplingLabel(split)
  return (
    <div className="space-y-3" role="status">
      <h2>Import complete</h2>
      {role && <p>{role}</p>}
      <dl className="rounded-md border bg-background p-3">
        <dt className="text-secondary">Restricted executions</dt>
        <dd className="font-mono text-lg">{count}</dd>
      </dl>
      <p className="text-secondary">{reservedImportNotice}</p>
    </div>
  )
}

function ValidationErrors({
  errors,
  issues,
  message,
  countsOnly,
}: {
  errors: Record<string, number>
  issues: Extract<ImportStatus, { errors: unknown }>['issues']
  message: string
  countsOnly: boolean
}) {
  if (countsOnly) {
    const count = Object.values(errors).reduce((total, current) => total + current, 0)
    return (
      <div className="space-y-2" role="alert">
        <p>{message}</p>
        <p>Validation issues: {count}.</p>
      </div>
    )
  }
  return (
    <div className="space-y-2" role="alert">
      <p>{message}</p>
      <dl>
        {Object.entries(errors).map(([code, count]) => (
          <div key={code} className="flex gap-2">
            <dt>{code.replaceAll('_', ' ')}</dt>
            <dd>{count}</dd>
          </div>
        ))}
      </dl>
      {!!issues?.length && (
        <ul className="space-y-1">
          {issues.map(({ line, kind, path }) => (
            <li key={line} className="[overflow-wrap:anywhere]">
              Line {line} · {kind.replaceAll('_', ' ')} {path && <code>{path}</code>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function CheckedFile({ job }: { job: Extract<ImportStatus, { rows: number }> }) {
  const { format, rows } = job
  const unit = format === 'otlp' ? 'observation' : 'row'
  return (
    <div role="status" className="space-y-2">
      {format === 'otlp' && <p>OTLP file recognized.</p>}
      <p>
        Full file checked: {rows} {unit}
        {rows === 1 ? '' : 's'}. Nothing has been saved yet.
      </p>
      <FileRows job={job} />
    </div>
  )
}

function showProgress(message: HTMLParagraphElement | null) {
  message?.scrollIntoView({ block: 'nearest' })
}

export function ImportFeedback({ job, busy }: { job?: ImportStatus; busy: string }) {
  if (busy) {
    return (
      <p
        role="status"
        ref={showProgress}
        className="flex scroll-my-2 items-center gap-2 font-medium"
      >
        <LoaderCircle
          aria-hidden="true"
          className="size-4 shrink-0 text-link motion-safe:animate-spin"
        />
        {busy}
      </p>
    )
  }
  if (!job) return null
  const reserved = isReserved(job.split)
  switch (job.status) {
    case 'complete':
      return reserved ? (
        <ReservedReceipt count={job.summary.restricted} split={job.split} />
      ) : (
        <Receipt job={job} />
      )
    case 'ready':
      return <CheckedFile job={job} />
    case 'awaiting_file':
      return <p role="status">No file was validated. Cancel this import before trying again.</p>
    case 'receiving':
    case 'validating_mapping':
      return <p role="status">Validation is still in progress.</p>
    case 'committing':
      return <p role="status">Saving is still in progress.</p>
    case 'needs_mapping':
      return Object.keys(job.errors).length > 0 ? (
        <ValidationErrors
          errors={job.errors}
          issues={job.issues}
          countsOnly={reserved}
          message="The mapping could not be validated. No items changed. Correct the mapping and try again."
        />
      ) : null
    case 'interrupted':
    case 'expired':
      return (
        <div role="status" className="space-y-2">
          <h2>{job.status === 'interrupted' ? 'Import interrupted' : 'Import expired'}</h2>
          <p>The draft was not saved. Choose the file again to restart the import.</p>
        </div>
      )
    case 'unconfirmed':
      return (
        <div role="alert" className="space-y-2">
          <p>
            Saving could not be confirmed.{' '}
            {reserved ? 'Check import status before retrying.' : 'Check Items before retrying.'}
          </p>
          {!reserved && (
            <a className="text-link underline" href="#/items">
              View items
            </a>
          )}
        </div>
      )
    case 'rejected':
      return (
        <ValidationErrors
          errors={job.errors}
          issues={job.issues}
          countsOnly={reserved}
          message="The file could not be imported. No items changed. Cancel this import to try again."
        />
      )
  }
}
