import { useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import { focusPanel } from '@/components/utils'
import type { MappingRequest } from './api'
import { MappingFields } from './MappingFields'
import { readMapping } from './mapping'

export function MappingForm({
  autoFocus,
  disabled,
  validated,
  onValidate,
}: {
  autoFocus: boolean
  disabled: boolean
  validated: boolean
  onValidate: (payload: MappingRequest) => Promise<void>
}) {
  const [confirmed, setConfirmed] = useState(false)
  const [errors, setErrors] = useState(0)

  function validate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const payload = readMapping(new FormData(event.currentTarget))
    if (!payload) {
      setErrors((count) => count + 1)
      return
    }
    setErrors(0)
    void onValidate(payload)
  }

  return (
    <form
      className="space-y-4 rounded-lg border bg-panel p-4 sm:p-5"
      onSubmit={validate}
      onChange={(event) => {
        setErrors(0)
        if (!(event.target instanceof HTMLInputElement && event.target.name === 'confirmed')) {
          setConfirmed(false)
        }
      }}
    >
      <h2 ref={autoFocus ? focusPanel : undefined} tabIndex={-1}>
        {validated ? 'Validated JSONL mapping' : 'Map JSONL fields'}
      </h2>
      <fieldset className="grid gap-4 disabled:opacity-70" disabled={disabled}>
        <MappingFields confirmed={confirmed} onConfirm={setConfirmed} />
      </fieldset>
      {!validated && <Button disabled={disabled}>Validate full file</Button>}
      {errors > 0 && (
        <p
          key={errors}
          ref={focusPanel}
          tabIndex={-1}
          className="scroll-mt-2 text-danger"
          role="alert"
        >
          Enter a valid synthetic JSON object and confirm the actual response.
        </p>
      )}
    </form>
  )
}
