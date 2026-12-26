import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import type { LocalApi } from '@/local/api'
import type { components } from '@/local/openapi'
import { judgeProblem, outcomeUnknown } from '../useStatusCheck'
import { BudgetForm } from './BudgetForm'
import { dollars } from './money'

type Types = components['schemas']
type Props = {
  api: LocalApi
  quote: Types['Quote']
  second?: Types['Quote']
  judges?: number[]
  busy: boolean
  setPending: (label: string) => void
  approve: () => void
  cancel: () => void
}

const fieldNames: Record<Types['Quote']['fields'][number], string> = {
  input: 'input',
  answer: 'actual answer',
  tool_errors: 'tool error count',
  tool_results: 'tool calls and results',
}

export function CostApproval({
  api,
  quote,
  second,
  judges,
  busy,
  setPending,
  approve,
  cancel,
}: Props) {
  const [budget, setBudget] = useState<Types['BudgetState']>()
  const [error, setError] = useState('')
  const [edited, setEdited] = useState(false)
  const panel = useRef<HTMLElement>(null)
  const quotes = second ? [quote, second] : [quote]
  const maximum = quote.maximum + (second?.maximum ?? 0)
  const free = quotes.every((item) => item.requests === 0)
  function update(request: Promise<Types['BudgetState']>, signal?: AbortSignal) {
    return request
      .then((next) => {
        if (signal?.aborted) return
        setBudget(next)
        setEdited(false)
        setError('')
      })
      .catch((reason: unknown) => {
        if (signal?.aborted) return
        if (!signal && outcomeUnknown(reason)) setBudget(undefined)
        setError(
          judgeProblem(
            reason,
            signal
              ? 'The budget could not be read. Choose Cancel, then See the cost.'
              : 'Could not confirm the budget change. Choose Cancel, then See the cost to check the saved limit.',
          ),
        )
      })
  }
  useEffect(() => {
    if (free) return
    const controller = new AbortController()
    const { signal } = controller
    void update(api.updateBudget({ kind: 'read' }, signal), signal)
    return () => controller.abort()
  }, [api, quote, free])
  // The panel opens below the button that asked for it, often off screen.
  useEffect(() => panel.current?.focus(), [])
  const missing = !budget
    ? 'Reading the budget…'
    : !budget.has_key
      ? 'Set OPENAI_API_KEY in the terminal and restart faultbook to send these requests.'
      : budget.remaining === null
        ? 'Set a monthly budget to continue.'
        : budget.remaining < maximum
          ? 'This could cost more than what is left this month.' +
            (budget.held
              ? ` ${dollars(budget.held)} is on hold for another paid run. If faultbook closed during that run, open its project again to free the money.`
              : '')
          : undefined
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
      {!free && (
        <>
          {budget && (
            <BudgetForm
              key={`${budget.month} ${budget.limit} ${budget.elsewhere}`}
              budget={budget}
              busy={busy}
              changed={setEdited}
              save={(limit, elsewhere) => {
                setPending('Saving budget…')
                void update(
                  api.updateBudget({ kind: 'set', month: budget.month, limit, elsewhere }),
                ).finally(() => setPending(''))
              }}
            />
          )}
          {error ? (
            <p role="alert" className="text-danger">
              {error}
            </p>
          ) : edited ? (
            <p role="status">Save your budget changes before approving.</p>
          ) : (
            missing && <p role="status">{missing}</p>
          )}
        </>
      )}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy || (!free && !!(edited || missing || error))} onClick={approve}>
          {free ? 'Record the results' : 'Approve and send'}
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
        {quote.requests} paid {quote.requests === 1 ? 'request' : 'requests'} · at most{' '}
        {dollars(quote.maximum)}
      </h2>
      {quote.requests === 0 ? (
        <p>
          {quote.skipped} {lack} the selected evidence, so nothing will be sent.
        </p>
      ) : (
        <>
          <p>
            Probably about {dollars(quote.likely)}. Nothing has been sent yet. The maximum assumes
            one token per byte and the longest possible answer.
          </p>
          <p>
            faultbook will send the{' '}
            {quote.fields.map((field) => fieldNames[field]).join(' and the ')} of each trace to{' '}
            {quote.destination} for {quote.model} to judge. Each request also carries the failure
            mode&apos;s definition, decision rule and two approved examples, and your instructions.
            It asks OpenAI not to store them, but OpenAI may keep abuse monitoring logs for up to 30
            days.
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
