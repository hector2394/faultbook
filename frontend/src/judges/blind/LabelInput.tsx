import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { focusPanel } from '@/components/utils'
import { ExecutionDetail } from '@/local/ItemsPage'
import type { components } from '@/local/openapi'
import { PanelJump } from '@/review/PanelJump'

type Types = components['schemas']
export type Decision = Types['LabelInput']['decision']

const choices: [Decision, string][] = [
  ['Present', 'The failure is there'],
  ['Absent', 'The failure is not there'],
  ['Defer', 'The evidence does not settle it'],
]

export function LabelInput({
  input,
  total,
  criteria,
  busy,
  saved,
  save,
}: {
  input: Types['BlindInput']
  total: number
  criteria: Types['Criteria']
  busy: boolean
  saved: boolean
  save: (decision: Decision) => void
}) {
  const [decision, setDecision] = useState<Decision>()
  const { evidence, position } = input
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <article
        id="evidence"
        ref={focusPanel}
        tabIndex={-1}
        aria-label={`Input ${position} of ${total}`}
        className="min-w-0 scroll-mt-2 space-y-4"
      >
        <PanelJump to="review-panel">Jump to decision</PanelJump>
        {evidence ? (
          <ExecutionDetail item={evidence} blind />
        ) : (
          <p className="text-warning">This evidence is too large to show. Defer the input.</p>
        )}
      </article>
      <aside
        id="review-panel"
        tabIndex={-1}
        aria-label="Review decision"
        className="min-w-0 scroll-mt-2 space-y-4"
      >
        <PanelJump to="evidence">Back to evidence</PanelJump>
        <section className="space-y-3 rounded-lg border bg-muted p-5 whitespace-pre-wrap">
          <h2>Decision rule</h2>
          <p>{criteria.definition}</p>
          <p>{criteria.rule}</p>
          <p>Pass · {criteria.passed}</p>
          <p>Fail · {criteria.failed}</p>
        </section>
        <fieldset disabled={busy} className="space-y-3 rounded-lg border p-5">
          <legend className="font-medium">
            Input {position} of {total}
          </legend>
          {choices.map(([value, about]) => (
            <label key={value} className="block">
              <input
                type="radio"
                name="decision"
                checked={decision === value}
                disabled={!evidence && value !== 'Defer'}
                onChange={() => setDecision(value)}
              />{' '}
              {value} <span className="text-secondary">· {about}</span>
            </label>
          ))}
          <Button
            disabled={!decision}
            className={
              busy ? 'disabled:bg-muted disabled:text-foreground disabled:opacity-100' : undefined
            }
            onClick={() => decision && save(decision)}
          >
            {saved ? 'Label saved' : busy ? 'Saving label…' : 'Save final label'}
          </Button>
        </fieldset>
      </aside>
    </div>
  )
}
