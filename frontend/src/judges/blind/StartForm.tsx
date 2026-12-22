import { useState } from 'react'
import { Button } from '@/components/ui/button'
import type { LocalApi } from '@/local/api'
import type { components } from '@/local/openapi'
import { control } from '@/review/local/fields'

type Types = components['schemas']
export type BlindCommand = Parameters<LocalApi['updateBlindTest']>[0]
type Start = Omit<Extract<BlindCommand, { kind: 'start' }>, 'mode'>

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
  const [random, setRandom] = useState(false)
  const { fields } = judge.snapshot.settings
  const sources = locked.sources.filter((source) => fields.includes(source.field))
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
        {locked.excluded > 0 && (
          <p className="text-secondary">
            {locked.excluded} more left out: already seen, conflicting or without an input ID.
          </p>
        )}
        <label className="block">
          Which inputs should the result describe?
          <input required maxLength={4000} name="population" className={control} />
        </label>
        <label className="block">
          How were these inputs chosen?
          <input required maxLength={4000} name="sampling" className={control} />
        </label>
        <label className="block">
          <input
            type="checkbox"
            checked={random}
            disabled={locked.hand_picked}
            onChange={(event) => setRandom(event.target.checked)}
          />{' '}
          They are a random draw from that population
        </label>
        <p className="text-secondary">
          {locked.hand_picked
            ? 'Some were imported as challenge cases, so the report covers these inputs only.'
            : 'Without a random draw the report shows rates but no intervals or conclusion.'}
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          {(
            [
              ['misses', 'Highest acceptable miss rate (%)'],
              ['alarms', 'Highest acceptable false alarm rate (%)'],
            ] as const
          ).map(([name, text]) => (
            <label key={name}>
              {text}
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
            <label>
              <input type="checkbox" required /> The judge may read these JSONL fields
            </label>
          </div>
        )}
        <label className="block">
          <input type="checkbox" required /> I will label every input. Labels are final and these
          inputs cannot be tested again
        </label>
        <Button type="submit">Start blind test</Button>
      </fieldset>
    </form>
  )
}
