import { useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import { focusPanel } from '@/components/utils'
import type { MappingSubmission, SavedMapping } from './api'
import { MappingForm } from './MappingForm'
import { mappingFields } from './mapping'

function StructuralDrift({ count }: { count: number }) {
  if (!count) return null
  return (
    <p className="text-secondary">
      New field occurrences: {count}. The underlying fields stay private.
    </p>
  )
}

function SavedMappingForm({
  saved,
  disabled,
  onValidate,
  onManual,
}: {
  saved: SavedMapping
  disabled: boolean
  onValidate: (payload: MappingSubmission) => Promise<void>
  onManual: () => void
}) {
  const [confirmed, setConfirmed] = useState(false)

  function validate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!disabled && confirmed) {
      setConfirmed(false)
      void onValidate({ saved_revision: saved.revision, response_confirmed: true })
    }
  }

  return (
    <form className="space-y-4 rounded-lg border bg-panel p-4 sm:p-5" onSubmit={validate}>
      <h2 ref={focusPanel} tabIndex={-1} className="scroll-mt-2">
        Review saved JSONL mapping
      </h2>
      <p className="text-secondary">Saved mapping, version {saved.version}</p>
      <dl className="grid gap-3 sm:grid-cols-2">
        {mappingFields.map(([key, label]) => {
          const path = saved.paths[key]
          if (!path) return null
          return (
            <div key={key} className="rounded-md border bg-background p-3">
              <dt>{label}</dt>
              <dd className="font-mono [overflow-wrap:anywhere]">{path}</dd>
            </div>
          )
        })}
        {!!saved.metadata?.length && (
          <div className="rounded-md border bg-background p-3">
            <dt>Private metadata</dt>
            {saved.metadata.map((path) => (
              <dd key={path} className="font-mono [overflow-wrap:anywhere]">
                {path}
              </dd>
            ))}
          </div>
        )}
      </dl>
      <StructuralDrift count={saved.new_fields} />
      <p className="text-secondary">
        Using this mapping selects fields for this local import. It does not authorize sharing or
        exporting data.
      </p>
      <fieldset className="space-y-4 disabled:opacity-70" disabled={disabled}>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            required
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
          />
          Confirm actual response
        </label>
        <div className="flex flex-wrap gap-2">
          <Button disabled={!confirmed}>Validate full file</Button>
          <Button type="button" variant="outline" onClick={onManual}>
            Use a new mapping
          </Button>
        </div>
      </fieldset>
    </form>
  )
}

export function MappingStep({
  offer,
  disabled,
  validated,
  onValidate,
}: {
  offer: SavedMapping | null
  disabled: boolean
  validated: boolean
  onValidate: (payload: MappingSubmission) => Promise<void>
}) {
  const [selected, setSelected] = useState<string | null>()

  if (selected && validated) return <p role="status">Mapping validated.</p>
  if (offer && selected === offer.revision) {
    return (
      <SavedMappingForm
        key={offer.revision}
        saved={offer}
        disabled={disabled}
        onValidate={onValidate}
        onManual={() => setSelected(null)}
      />
    )
  }

  return (
    <>
      {offer && !validated && (
        <section
          className="space-y-2 rounded-lg border bg-panel p-4 sm:p-5"
          aria-label="Saved mapping"
        >
          <h2>Saved mapping, version {offer.version}</h2>
          {offer.compatible ? (
            <Button
              type="button"
              variant="outline"
              disabled={disabled}
              onClick={() => setSelected(offer.revision)}
            >
              Use saved mapping
            </Button>
          ) : (
            <p className="text-warning">
              The saved mapping is not compatible with this file. Create a new mapping.
            </p>
          )}
          <StructuralDrift count={offer.new_fields} />
        </section>
      )}
      <MappingForm
        autoFocus={selected === null}
        disabled={disabled}
        validated={validated}
        onValidate={onValidate}
      />
    </>
  )
}
