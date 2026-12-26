import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { fieldStyle } from '../MappingFields'
import type { RegressionState } from '../api'
import type { Pair, Send } from './Regressions'

type Examples = RegressionState['examples']
type Props = { examples: Examples; pair?: Pair; send: Send; close: () => void }

function Anchor({
  label,
  name,
  items,
  choose,
}: {
  label: string
  name: string
  items: Examples
  choose?: (id: number) => void
}) {
  return (
    <label className="grid gap-1">
      {label}
      <select
        required
        name={name}
        defaultValue=""
        className={fieldStyle + ' min-w-0'}
        onChange={(event) => choose?.(Number(event.target.value))}
      >
        <option value="">Choose a reviewed execution</option>
        {items.map((item) => (
          <option key={item.label} value={item.label}>
            {item.input_id} · {item.execution} · {item.source}
          </option>
        ))}
      </select>
    </label>
  )
}

export function RuleForm({ examples, pair, send, close }: Props) {
  const [failure, setFailure] = useState<number>()
  const first = examples.find((e) => e.label === failure)
  const options = examples.filter(
    (e) => e.outcome === 'Pass' && e.source === first?.source && e.input_id !== first.input_id,
  )
  return (
    <form
      className="space-y-3 rounded-lg border p-4"
      onSubmit={(event) => {
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        const rule = {
          rule: String(form.get('rule')),
          repair: String(form.get('repair')),
          preserve: String(form.get('preserve')),
        }
        if (pair)
          void send({
            kind: 'revise',
            pair: pair.id,
            revision: pair.revision,
            rule,
            reason: String(form.get('reason')),
          })
        else
          void send({
            kind: 'create',
            failure: Number(form.get('failure')),
            contrast: Number(form.get('contrast')),
            rule,
          })
      }}
    >
      {pair ? (
        <p>
          A new revision needs fresh decisions on both inputs. Previous checks stay in the history.
        </p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <Anchor
            label="Reviewed failure"
            name="failure"
            items={examples.filter((e) => e.outcome === 'Fail')}
            choose={setFailure}
          />
          <Anchor key={failure} label="Passing contrast" name="contrast" items={options} />
        </div>
      )}
      <label className="grid gap-1">
        Decision rule
        <textarea
          required
          maxLength={4000}
          className={fieldStyle}
          name="rule"
          defaultValue={pair?.rule.rule}
        />
      </label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="grid gap-1">
          What must improve?
          <textarea
            required
            maxLength={4000}
            className={fieldStyle}
            name="repair"
            defaultValue={pair?.rule.repair}
          />
        </label>
        <label className="grid gap-1">
          What must keep working?
          <textarea
            required
            maxLength={4000}
            className={fieldStyle}
            name="preserve"
            defaultValue={pair?.rule.preserve}
          />
        </label>
      </div>
      {pair && (
        <label className="grid gap-1">
          Reason for this revision
          <input
            required
            maxLength={4000}
            pattern=".*\S.*"
            title="Explain why the rule changed."
            name="reason"
            className={fieldStyle + ' min-w-0'}
          />
          <span className="text-sm text-secondary">
            Saved in this project. The rule export leaves it out.
          </span>
        </label>
      )}
      <div className="flex flex-wrap gap-2">
        <Button>{pair ? 'Save revision' : 'Save pair'}</Button>
        <Button variant="outline" type="button" onClick={close}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
