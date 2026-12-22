import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { LocalApiError, type LocalApi } from '@/local/api'
import type { components } from '@/local/openapi'
import { BudgetForm } from './BudgetForm'
import { dollars } from './money'

type Types = components['schemas']
type Props = {
  api: LocalApi
  quote: Types['Quote']
  busy: boolean
  approve: () => void
  cancel: () => void
}

const fieldNames: Record<Types['Quote']['fields'][number], string> = {
  input: 'input',
  answer: 'actual answer',
  tool_errors: 'tool error count',
  tool_results: 'tool calls and results',
}

export function CostApproval({ api, quote, busy, approve, cancel }: Props) {
  const [budget, setBudget] = useState<Types['BudgetState']>()
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const panel = useRef<HTMLElement>(null)
  function update(request: Promise<Types['BudgetState']>) {
    return request
      .then((next) => {
        setBudget(next)
        setError('')
      })
      .catch((reason: unknown) =>
        setError(
          (reason instanceof LocalApiError ? reason.problem : undefined) ??
            'The budget could not be read. Get the cost again.',
        ),
      )
  }
  useEffect(() => {
    void update(api.updateBudget({ kind: 'read' }))
  }, [api])
  // The panel opens below the button that asked for it, often off screen.
  useEffect(() => panel.current?.focus(), [])
  const missing = !budget
    ? 'Reading the budget…'
    : !budget.has_key
      ? 'Set OPENAI_API_KEY in the terminal and restart faultbook to send these requests.'
      : budget.remaining === null
        ? 'Set a monthly budget to continue.'
        : budget.remaining < quote.maximum
          ? 'This could cost more than what is left this month.'
          : undefined
  return (
    <section
      ref={panel}
      tabIndex={-1}
      aria-label="Approve the cost"
      className="space-y-3 rounded-lg border p-5"
    >
      <h2>
        {quote.requests} paid {quote.requests === 1 ? 'request' : 'requests'} · at most{' '}
        {dollars(quote.maximum)}
      </h2>
      <p>
        Probably about {dollars(quote.likely)}. Nothing has been sent yet. The maximum assumes one
        token per byte and the longest possible answer.
      </p>
      <p>
        faultbook will send the {quote.fields.map((field) => fieldNames[field]).join(' and the ')}{' '}
        of each trace to {quote.destination}, with your rule and instructions, for {quote.model} to
        judge. It asks OpenAI not to store them, but OpenAI may keep abuse monitoring logs for up to
        30 days.
      </p>
      {quote.skipped > 0 && (
        <p className="text-secondary">
          {quote.skipped} more {quote.skipped === 1 ? 'trace lacks' : 'traces lack'} the selected
          evidence and cost nothing.
        </p>
      )}
      {budget && (
        <BudgetForm
          key={`${budget.month} ${budget.limit} ${budget.elsewhere}`}
          budget={budget}
          busy={busy || saving}
          save={(limit, elsewhere) => {
            setSaving(true)
            void update(
              api.updateBudget({ kind: 'set', month: budget.month, limit, elsewhere }),
            ).finally(() => setSaving(false))
          }}
        />
      )}
      {error ? (
        <p role="alert" className="text-danger">
          {error}
        </p>
      ) : (
        missing && <p role="status">{missing}</p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy || saving || !!missing || !!error} onClick={approve}>
          Approve and send
        </Button>
        <Button variant="ghost" disabled={busy} onClick={cancel}>
          Cancel
        </Button>
      </div>
    </section>
  )
}
