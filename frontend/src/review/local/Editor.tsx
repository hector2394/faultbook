import { useMemo, useState } from 'react'
import { Button } from '@/components/ui/button'
import { current, modes, type Mode, type Rubric } from './session'
import { control, type Props } from './fields'

const blank: Rubric = {
  name: '',
  definition: '',
  rule: '',
  passed: '',
  failed: '',
  fix: 'None',
  predecessors: [],
}

export function Editor({
  mode,
  state,
  save,
  busy,
  dirty,
  close,
}: Props & { mode?: Mode; close: () => void }) {
  const initial: Rubric = { ...blank }
  if (mode)
    Object.assign(initial, {
      name: mode.name,
      rule: mode.rule,
      definition: mode.definition,
      passed: mode.passed,
      failed: mode.failed,
      fix: mode.fix,
      predecessors: mode.predecessors,
    })
  const [fields, setFields] = useState(initial)
  const [reason, setReason] = useState('')
  const normalize = (value: Rubric) => ({
    ...value,
    name: '',
    definition: value.definition.trim(),
    rule: value.rule.trim(),
    passed: value.passed.trim(),
    failed: value.failed.trim(),
  })
  const changed = !!mode && JSON.stringify(normalize(fields)) !== JSON.stringify(normalize(initial))
  const affected = useMemo(() => (mode ? current(state, mode).size : 0), [state, mode])
  const history = state.modes.filter((item) => item.id === mode?.id)
  async function submit() {
    if (mode && !reason.trim()) return
    if (
      changed &&
      !window.confirm(
        `Start a new rubric revision? ${affected} existing decisions will remain in history and need review.`,
      )
    )
      return
    if (
      await save({
        kind: 'define',
        mode: mode?.id ?? 0,
        fields,
        reason: mode ? reason.trim() : '',
      })
    )
      close()
  }
  return (
    <form
      className="space-y-4 rounded-lg border p-5"
      onChange={() => dirty(true)}
      onSubmit={(event) => {
        event.preventDefault()
        void submit()
      }}
    >
      <h2>{mode ? 'Edit failure mode' : 'Create failure mode'}</h2>
      <fieldset disabled={busy} className="space-y-3">
        {(
          [
            ['name', 'Name'],
            ['definition', 'Definition'],
            ['rule', 'Decision rule'],
            ['passed', 'Pass example'],
            ['failed', 'Fail example'],
          ] as const
        ).map(([field, title]) => (
          <label key={field} className="block font-medium">
            {title}
            <textarea
              autoFocus={field === 'name'}
              required
              rows={field === 'name' ? 1 : 2}
              maxLength={4000}
              className={control}
              value={fields[field]}
              onChange={(event) => setFields({ ...fields, [field]: event.target.value })}
            />
          </label>
        ))}
        <label className="block font-medium">
          Potential direct fix
          <select
            className={control}
            value={fields.fix}
            onChange={(event) => setFields({ ...fields, fix: event.target.value as Rubric['fix'] })}
          >
            <option>None</option>
            <option>Prompt</option>
            <option>Tool</option>
          </select>
        </label>
        {!mode && modes(state).length > 0 && (
          <details>
            <summary>Link earlier modes for a merge or split</summary>
            {modes(state).map((parent) => (
              <label key={parent.id} className="mt-2 block">
                <input
                  type="checkbox"
                  className="mr-2"
                  onChange={(event) =>
                    setFields({
                      ...fields,
                      predecessors: event.target.checked
                        ? [...fields.predecessors, parent.id]
                        : fields.predecessors.filter((id) => id !== parent.id),
                    })
                  }
                />
                {parent.name}
              </label>
            ))}
          </details>
        )}
        {mode && (
          <label className="block font-medium">
            Reason for change
            <textarea
              required
              rows={2}
              maxLength={4000}
              className={control}
              value={reason}
              placeholder="Explain why this mode or rubric changed."
              onChange={(event) => setReason(event.target.value)}
            />
          </label>
        )}
        {changed && (
          <p className="text-sm text-warning">New revision · {affected} decisions to reassess</p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={!!mode && !reason.trim()}>
            Save mode
          </Button>
          <Button type="button" variant="ghost" onClick={close}>
            Discard
          </Button>
        </div>
      </fieldset>
      {mode && (
        <details>
          <summary>Mode history ({history.length})</summary>
          {history.map((item, index) => (
            <div key={index} className="mt-3 space-y-1 border-t pt-2">
              <strong>
                v{item.revision} · {item.name}
              </strong>
              <p>{item.definition}</p>
              <p>{item.rule}</p>
              <p>Pass · {item.passed}</p>
              <p>Fail · {item.failed}</p>
              {item.reason && <p className="text-sm text-secondary">Reason · {item.reason}</p>}
            </div>
          ))}
        </details>
      )}
    </form>
  )
}
