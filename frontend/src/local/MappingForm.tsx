import { useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import type { MappingRequest } from './api'
import { MappingFields } from './MappingFields'
import { readMapping } from './mapping'

export function MappingForm({
  disabled,
  validated,
  onValidate,
}: {
  disabled: boolean
  validated: boolean
  onValidate: (payload: MappingRequest) => Promise<void>
}) {
  const [confirmed, setConfirmed] = useState(false)
  const [error, setError] = useState('')

  function validate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const payload = readMapping(new FormData(event.currentTarget))
    if (!payload) {
      setError('Enter a valid synthetic JSON object and confirm the actual response.')
      return
    }
    setError('')
    void onValidate(payload)
  }

  return (
    <form
      className="space-y-4 rounded-lg border bg-panel p-4 sm:p-5"
      onSubmit={validate}
      onChange={(event) => {
        if (!(event.target instanceof HTMLInputElement && event.target.name === 'confirmed')) {
          setConfirmed(false)
        }
      }}
    >
      <h2>{validated ? 'Validated JSONL mapping' : 'Map JSONL fields'}</h2>
      <fieldset className="grid gap-4 disabled:opacity-70" disabled={disabled}>
        <MappingFields confirmed={confirmed} onConfirm={setConfirmed} />
      </fieldset>
      {!validated && <Button disabled={disabled}>Validate full file</Button>}
      {error && (
        <p className="text-danger" role="alert">
          {error}
        </p>
      )}
    </form>
  )
}
