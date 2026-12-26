import { useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import { focusPanel } from '@/components/utils'
import { isReserved, type ImportStart, type LocalApi } from './api'
import { ImportFeedback } from './ImportFeedback'
import { fieldStyle } from './MappingFields'
import { MappingStep } from './MappingStep'
import {
  reservedImportNotice,
  reservedSamplingLabel,
  samplingRoles,
  samplingSelection,
  type SamplingRole,
} from './sampling'
import { useLocalImport } from './useLocalImport'

const maxUploadMiB = 125

function SelectFile({
  locked,
  busy,
  onRecognize,
}: {
  locked: boolean
  busy: boolean
  onRecognize: (file: File, payload: ImportStart) => Promise<void>
}) {
  const [error, setError] = useState<{ attempt: number; message: string }>()
  const [role, setRole] = useState<SamplingRole>('development')

  function reject(message: string) {
    setError((last) => ({ attempt: (last?.attempt ?? 0) + 1, message }))
  }

  function recognize(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const file = form.get('file')
    const source = String(form.get('source') ?? '').trim()
    if (!(file instanceof File) || !file.name || !source) {
      return reject('Choose an execution file and enter its source.')
    }
    if (file.size > maxUploadMiB * 1024 * 1024) {
      return reject(`Choose a file of ${maxUploadMiB} MiB or less. This file was not uploaded.`)
    }
    setError(undefined)
    void onRecognize(file, { source, ...samplingSelection(role) })
  }

  return (
    <form
      className="space-y-4 rounded-lg border bg-panel p-4 sm:p-5"
      onSubmit={recognize}
      onChange={() => setError(undefined)}
    >
      <fieldset className="grid gap-4 disabled:opacity-70" disabled={busy || locked}>
        <label className="grid gap-1">
          Execution file
          <input className={fieldStyle} type="file" name="file" required />
        </label>
        <label className="grid gap-1">
          Source
          <input
            className={fieldStyle}
            name="source"
            maxLength={128}
            required
            aria-describedby="local-source-help"
          />
        </label>
        <p className="-mt-3 text-secondary" id="local-source-help">
          Reuse the same name for exports from the same system.
        </p>
        <label className="grid gap-1">
          Sampling role
          <select
            className={fieldStyle}
            aria-describedby="local-sampling-role-help"
            value={role}
            onChange={(event) => setRole(event.target.value as SamplingRole)}
          >
            {samplingRoles.map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <p className="-mt-3 text-secondary" id="local-sampling-role-help">
          Challenge cases are recorded separately and stay in development. Reserved test and audit
          show counts only.
        </p>
      </fieldset>
      {!locked && <Button disabled={busy}>Check file format</Button>}
      {error && (
        <p
          key={error.attempt}
          ref={focusPanel}
          tabIndex={-1}
          className="scroll-mt-2 text-danger"
          role="alert"
        >
          {error.message}
        </p>
      )}
    </form>
  )
}

export function ImportPage({ api, project }: { api: LocalApi; project: string }) {
  const request = useLocalImport(api, project)
  const { jobId, job, busy, checking, missingReceipt } = request
  const [formKey, setFormKey] = useState(0)
  const page = useRef<HTMLDivElement>(null)
  const previous = useRef(jobId)
  const reserved = !job || isReserved(job.split)
  const readyRole = job?.status === 'ready' ? reservedSamplingLabel(job.split) : undefined
  const chooseAgain = job?.status === 'expired' || job?.status === 'interrupted'
  const showMapping =
    !request.mustRestage &&
    job?.format === 'jsonl' &&
    (job.status === 'needs_mapping' ||
      (job.status === 'ready' && request.canConfirm && !reserved) ||
      job.status === 'validating_mapping')

  // Follow each change of step, leaving fields alone during background status checks.
  useLayoutEffect(() => {
    const panel = page.current
    if (!panel || busy) return
    const returning = previous.current && !jobId
    previous.current = jobId
    if (!returning && !jobId && !request.error) return
    const active = document.activeElement
    if (
      active &&
      !active.matches('body, main') &&
      !(panel.contains(active) && active.matches('button, :disabled'))
    )
      return
    const target = returning
      ? panel.querySelector('h1')
      : (panel.querySelector<HTMLElement>('[role="alert"]') ??
        (readyRole
          ? panel.querySelector('h2')
          : panel.querySelector<HTMLElement>('[role="status"]')) ??
        panel.querySelector('h2'))
    if (target) {
      target.tabIndex = -1
      focusPanel(target)
    }
  }, [busy, jobId, job?.status, readyRole, request.error])

  function resetForm() {
    request.reset()
    setFormKey((key) => key + 1)
  }

  return (
    <div ref={page} className="space-y-5 [&_:focus]:scroll-mt-2">
      <header className="space-y-2">
        <h1>Import executions</h1>
        <p className="text-secondary">
          Choose an OTLP span or log export, or a JSONL file of executions. Each file can be up to{' '}
          {maxUploadMiB} MiB.
        </p>
      </header>
      {!request.restored && (!job || !reserved) && (
        <SelectFile key={formKey} locked={!!jobId} busy={!!busy} onRecognize={request.recognize} />
      )}
      {readyRole && (
        <section
          className="space-y-2 rounded-lg border bg-panel p-4"
          aria-label="Sampling protection"
        >
          <h2>{readyRole}</h2>
          <p className="text-secondary">{reservedImportNotice}</p>
        </section>
      )}
      {job && showMapping && (
        <MappingStep
          key={job.id}
          offer={!reserved && job.status === 'needs_mapping' ? job.savedMapping : null}
          disabled={!!busy || checking || job.status === 'ready'}
          validated={job.status === 'ready'}
          onValidate={(payload) => request.map(job.id, payload)}
        />
      )}
      {job?.status === 'ready' &&
        job.format === 'jsonl' &&
        !request.canConfirm &&
        !request.mustRestage && (
          <p className="text-warning" role="alert">
            The previously validated mapping cannot be verified in this view. Cancel this import and
            validate again before saving.
          </p>
        )}
      {request.error && (
        <p className="text-danger" role="alert">
          {request.error}
        </p>
      )}
      <ImportFeedback job={job} busy={busy} />
      <div className="flex flex-wrap gap-2">
        {job?.status === 'ready' && request.canConfirm && !checking && (
          <Button type="button" disabled={!!busy} onClick={() => void request.confirm(job.id)}>
            Confirm import
          </Button>
        )}
        {jobId && checking && (
          <Button type="button" disabled={!!busy} onClick={() => void request.checkStatus(jobId)}>
            Check import status
          </Button>
        )}
        {job && job.status !== 'complete' && !chooseAgain && !checking && (
          <Button
            type="button"
            variant="outline"
            disabled={!!busy}
            onClick={() => void request.cancel(job.id)}
          >
            Cancel import
          </Button>
        )}
        {job?.status === 'complete' && (
          <Button type="button" variant="outline" onClick={resetForm}>
            Import another file
          </Button>
        )}
        {chooseAgain && (
          <Button type="button" onClick={resetForm}>
            Choose file again
          </Button>
        )}
        {missingReceipt && (
          <>
            {!reserved && (
              <Button asChild variant="outline">
                <a href="#/items">View items</a>
              </Button>
            )}
            <Button type="button" variant="outline" disabled={!!busy} onClick={resetForm}>
              Dismiss unavailable receipt
            </Button>
          </>
        )}
      </div>
    </div>
  )
}
