import { Button } from '@/components/ui/button'
import type { components } from '@/local/openapi'
import { control } from '@/review/local/fields'
import { dollars, parseDollars } from './money'

type Budget = components['schemas']['BudgetState']

export function BudgetForm({
  budget,
  busy,
  changed,
  save,
}: {
  budget: Budget
  busy: boolean
  changed: (edited: boolean) => void
  save: (limit: number, elsewhere: number) => void
}) {
  const fields = [
    ['limit', 'Monthly limit (USD)', budget.limit],
    ['elsewhere', 'Already spent outside faultbook this month (USD)', budget.elsewhere],
  ] as const
  return (
    <details open={budget.limit === null} className="rounded-md border p-3">
      <summary className="cursor-pointer font-medium">
        Budget for {budget.month} ·{' '}
        {budget.remaining === null ? 'Not set' : `${dollars(budget.remaining)} left`}
      </summary>
      <form
        aria-label="Monthly budget"
        className="mt-3 space-y-3"
        onChange={(event) => {
          const form = event.currentTarget
          const values = new FormData(form)
          changed(
            form.matches(':invalid') ||
              fields.some(([name, , amount]) => parseDollars(values.get(name)) !== amount),
          )
        }}
        onSubmit={(event) => {
          event.preventDefault()
          const form = new FormData(event.currentTarget)
          save(parseDollars(form.get('limit')), parseDollars(form.get('elsewhere')))
        }}
      >
        <p className="text-secondary">
          Paid judges in this workspace share this budget. {dollars(budget.spent)} spent
          {budget.held > 0 && `, ${dollars(budget.held)} on hold for a run in progress`}. Requests
          with an unknown outcome count at their maximum. faultbook cannot see or limit what you
          spend elsewhere.
        </p>
        {fields.map(([name, text, amount]) => (
          <label key={name} className="block">
            {text}
            <input
              required
              disabled={busy}
              type="number"
              min="0"
              max="1000000"
              step="0.01"
              name={name}
              defaultValue={amount === null ? '' : amount / 1_000_000}
              className={control}
            />
          </label>
        ))}
        <Button type="submit" variant="outline" disabled={busy}>
          Save budget
        </Button>
      </form>
    </details>
  )
}
