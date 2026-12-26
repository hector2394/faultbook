import { useState } from 'react'
import { Button } from '@/components/ui/button'
import type { LocalApi } from '@/local/api'
import type { components } from '@/local/openapi'
import { control } from '@/review/local/fields'
import { describeRule } from './BlindReport'
import { SampleAdvice, useSamplePlan } from './SampleAdvice'
import { describeLeftOut } from './leftOut'

type Types = components['schemas']
export type BlindCommand = Parameters<LocalApi['updateBlindTest']>[0]
type Start = Omit<Extract<BlindCommand, { kind: 'start' }>, 'mode'>

// Spaces alone are no answer, and the server refuses them.
const text = { required: true, maxLength: 4000, pattern: '.*\\S.*', title: 'Enter some text' }

export function StartForm({
  plan,
  judge,
  alternatives,
  locked,
  busy,
  start,
}: {
  plan: LocalApi['planBlindTest']
  alternatives?: Types['FrozenJudge'][]
  judge: Types['FrozenJudge']
  locked: Types['LockedInputs']
  busy: boolean
  start: (action: Start) => void
}) {
  const advice = useSamplePlan(plan, locked.available)
  const [compare, setCompare] = useState(0)
  const comparison = alternatives?.find((item) => item.id === compare)
  const [drawn, setDrawn] = useState('')
  const leftOut = describeLeftOut(locked.left_out)
  const obstacle = locked.hand_picked
    ? 'Some were imported as challenge cases, so the report covers these inputs only.'
    : locked.left_out.unusable
      ? 'Some reserved inputs cannot be tested, so the report covers these inputs only.'
      : ''
  const { fields, rule } = judge.snapshot.settings
  const sources = locked.sources.filter(
    (source) =>
      fields.includes(source.field) || comparison?.snapshot.settings.fields.includes(source.field),
  )
  // A promise about these inputs does not carry over when the list changes.
  const shown = [
    judge.id,
    comparison?.id,
    locked.digest,
    ...sources.map((source) => source.token),
  ].join()
  const random = drawn === shown && !obstacle
  function submit(form: FormData) {
    start({
      kind: 'start',
      candidate: judge.id,
      ...(comparison && { compare: comparison.id }),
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
        if (!advice.pending) submit(new FormData(event.currentTarget))
      }}
    >
      <fieldset disabled={busy} className="min-w-0 space-y-4 rounded-lg border p-5">
        <h2>
          Test judge #{judge.id} on {locked.available} reserved{' '}
          {locked.available === 1 ? 'input' : 'inputs'}
        </h2>
        {!!alternatives?.length && (
          <label className="block">
            Compare with
            <select
              className={control}
              value={comparison?.id ?? 0}
              onChange={(event) => setCompare(Number(event.target.value))}
            >
              <option value={0}>Judge #{judge.id} only</option>
              {alternatives.map((item) => (
                <option key={item.id} value={item.id}>
                  Judge #{item.id} · {describeRule(item.snapshot.settings.rule)}
                </option>
              ))}
            </select>
          </label>
        )}
        {comparison && (
          <p>
            Judge #{judge.id} · {describeRule(rule)}. Both judges read the same inputs. You label
            each input once and see both reports after the last label.
          </p>
        )}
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
                onChange={(event) => advice.change(name, event.target.value)}
                className={control}
              />
            </label>
          ))}
        </div>
        <SampleAdvice
          available={locked.available}
          pending={advice.pending}
          result={advice.result}
        />
        {sources.length > 0 && (
          <div className="space-y-2">
            {sources.map((source) => (
              <p key={source.token} className="font-mono text-sm">
                {source.source} · {source.field} · {source.path}
              </p>
            ))}
            <label key={shown}>
              <input type="checkbox" required /> {comparison ? 'Both judges' : 'The judge'} may read
              these JSONL fields
            </label>
          </div>
        )}
        <label key={shown} className="block">
          <input type="checkbox" required /> I will label every input. Labels are final and these
          inputs cannot be tested again
        </label>
        <Button type="submit" disabled={advice.pending}>
          {rule.check === 'model' || comparison?.snapshot.settings.rule.check === 'model'
            ? 'See the cost'
            : 'Start blind test'}
        </Button>
      </fieldset>
    </form>
  )
}
