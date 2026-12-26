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
  second?: Types['Quote']
  judges?: number[]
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

function budgetWarning(budget: Types['BudgetState'] | undefined, maximum: number) {
  if (!maximum) return
  if (!budget) return 'Reading the budget…'
  if (budget.remaining === null) return 'Set a monthly budget to continue.'
  if (budget.remaining >= maximum) return
  return (
    'This could cost more than what is left this month.' +
    (budget.held
      ? ` ${dollars(budget.held)} is on hold for another paid run. If faultbook closed during that run, open its project again to free the money.`
      : '')
  )
}

export function CostApproval({ api, quote, second, judges, busy, approve, cancel }: Props) {
  const [budget, setBudget] = useState<Types['BudgetState']>()
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const panel = useRef<HTMLElement>(null)
  const quotes = second ? [quote, second] : [quote]
  const maximum = quote.maximum + (second?.maximum ?? 0)
  const sending = quotes.filter((item) => item.requests > 0)
  const missingKey = sending.find((item) => item.missing_key)?.missing_key
  const missing = missingKey
    ? `Set ${missingKey} in the terminal and restart faultbook to send these requests.`
    : budgetWarning(budget, maximum)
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
    if (maximum) void update(api.updateBudget({ kind: 'read' }))
    // A new price can follow a budget change made in another tab.
  }, [api, quote, maximum])
  // The panel opens below the button that asked for it, often off screen.
  useEffect(() => panel.current?.focus(), [])
  return (
    <section
      ref={panel}
      tabIndex={-1}
      aria-label="Approve the cost"
      className="space-y-3 rounded-lg border p-5"
    >
      {second && <h2>Both judges · at most {dollars(maximum)} combined</h2>}
      {quotes.map((item, index) => (
        <Price key={item.token} quote={item} judge={judges?.[index]} />
      ))}
      {sending.length > 0 && (
        <>
          {maximum > 0 && budget && (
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
        </>
      )}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy || saving || !!(missing || error)} onClick={approve}>
          {sending.length ? 'Approve and send' : 'Record the results'}
        </Button>
        <Button variant="ghost" disabled={busy} onClick={cancel}>
          Cancel
        </Button>
      </div>
    </section>
  )
}

function Price({ quote, judge }: { quote: Types['Quote']; judge?: number }) {
  const lack = quote.skipped === 1 ? 'trace lacks' : 'traces lack'
  return (
    <div className="space-y-3">
      <h2>
        {judge && `Judge #${judge} · `}
        {quote.requests} {quote.maximum > 0 && 'paid '}
        {quote.requests === 1 ? 'request' : 'requests'} ·{' '}
        {quote.maximum > 0 ? `at most ${dollars(quote.maximum)}` : 'no charge'}
      </h2>
      {quote.requests === 0 ? (
        <p>
          {quote.skipped} {lack} the selected evidence, so nothing will be sent.
        </p>
      ) : (
        <>
          <p>
            {quote.maximum > 0 && `Probably about ${dollars(quote.likely)}. `}
            Nothing has been sent yet. {quote.cost_basis}
          </p>
          <p className="[overflow-wrap:anywhere]">
            <strong>{quote.model}</strong> at <code>{quote.destination}</code>
          </p>
          <p>
            Each request includes the{' '}
            {quote.fields.map((field) => fieldNames[field]).join(' and the ')} from one trace, the
            failure mode&apos;s definition, decision rule and two approved examples, and your
            instructions. {quote.notice}
          </p>
          {quote.skipped > 0 && (
            <p className="text-secondary">
              {quote.skipped} more {lack} the selected evidence and cost nothing.
            </p>
          )}
        </>
      )}
    </div>
  )
}
