import { useState } from 'react'
import { Button } from '@/components/ui/button'
import type { LocalApi } from '@/local/api'
import type { components } from '@/local/openapi'
import { control } from '@/review/local/fields'
import { describeLeftOut } from './leftOut'

type Types = components['schemas']
export type BlindCommand = Parameters<LocalApi['updateBlindTest']>[0]
type Start = Omit<Extract<BlindCommand, { kind: 'start' }>, 'mode'>

// Spaces alone are no answer, and the server refuses them.
const text = { required: true, maxLength: 4000, pattern: '.*\\S.*', title: 'Enter some text' }

export function StartForm({
  judge,
  locked,
  busy,
  start,
}: {
  judge: Types['FrozenJudge']
  locked: Types['LockedInputs']
  busy: boolean
  start: (action: Start) => void
}) {
  const [drawn, setDrawn] = useState('')
  const leftOut = describeLeftOut(locked.left_out)
  const obstacle = locked.hand_picked
    ? 'Some were imported as challenge cases, so the report covers these inputs only.'
    : locked.left_out.unusable
      ? 'Some reserved inputs cannot be tested, so the report covers these inputs only.'
      : ''
  const { fields, rule } = judge.snapshot.settings
  const sources = locked.sources.filter((source) => fields.includes(source.field))
  // A promise about these inputs does not carry over when the list changes.
  const shown = [judge.id, locked.digest, ...sources.map((source) => source.token)].join()
  const random = drawn === shown && !obstacle
  function submit(form: FormData) {
    start({
      kind: 'start',
      candidate: judge.id,
      digest: locked.digest,
      approvals: sources.map((source) => source.token),
      confirmed: true,
      plan: {
        population: String(form.get('population')).trim(),
        sampling: String(form.get('sampling')).trim(),
        selection: random ? 'random' : 'batch',
        miss_limit: Number(form.get('misses')) / 100,
        false_alarm_limit: Number(form.get('alarms')) / 100,
      },
    })
  }
  return (
    <form
      aria-label="Start a blind test"
      onSubmit={(event) => {
        event.preventDefault()
        submit(new FormData(event.currentTarget))
      }}
    >
      <fieldset disabled={busy} className="min-w-0 space-y-4 rounded-lg border p-5">
        <h2>
          Test judge #{judge.id} on {locked.available} reserved{' '}
          {locked.available === 1 ? 'input' : 'inputs'}
        </h2>
        {leftOut && <p className="text-secondary">{leftOut}</p>}
        <label className="block">
          Which inputs should the result describe?
          <input {...text} name="population" className={control} />
        </label>
        <label className="block">
          How were these inputs chosen?
          <input {...text} name="sampling" className={control} />
        </label>
        <label className="block">
          <input
            type="checkbox"
            checked={random}
            disabled={!!obstacle}
            onChange={(event) => setDrawn(event.target.checked ? shown : '')}
          />{' '}
          They are a random draw from that population
        </label>
        <p className="text-secondary">
          {obstacle ||
            'Without a random draw the report shows rates but no intervals or conclusion.'}
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          {(
            [
              ['misses', 'Highest acceptable miss rate (%)'],
              ['alarms', 'Highest acceptable false alarm rate (%)'],
            ] as const
          ).map(([name, question]) => (
            <label key={name}>
              {question}
              <input
                required
                type="number"
                min="0"
                max="100"
                step="any"
                name={name}
                className={control}
              />
            </label>
          ))}
        </div>
        <p className="text-secondary">
          Even a perfect judge needs 17 failures to meet a 20% miss limit and 36 to meet 10%. False
          alarms need the same number of passes.
        </p>
        {sources.length > 0 && (
          <div className="space-y-2">
            {sources.map((source) => (
              <p key={source.token} className="font-mono text-sm">
                {source.source} · {source.field} · {source.path}
              </p>
            ))}
            <label key={shown}>
              <input type="checkbox" required /> The judge may read these JSONL fields
            </label>
          </div>
        )}
        <label key={shown} className="block">
          <input type="checkbox" required /> I will label every input. Labels are final and these
          inputs cannot be tested again
        </label>
        <Button type="submit">
          {rule.check === 'model' ? 'See the cost' : 'Start blind test'}
        </Button>
      </fieldset>
    </form>
  )
}
