import type { components } from '@/local/openapi'
import { control } from '@/review/local/fields'

export type Settings = components['schemas']['Settings']
export const initial: Settings = {
  fields: ['answer'],
  instructions: 'Apply the rule to the selected evidence.',
  rule: { check: 'contains', text: '', case_sensitive: false },
}

function dropStalePlaceholders(instructions: string, nextFields: Settings['fields']) {
  const stale = [...instructions.matchAll(/\{(input|answer|tool_errors)\}/g)].some(
    (match) => !nextFields.includes(match[1] as Settings['fields'][number]),
  )
  return stale ? initial.instructions : instructions
}

export function Configuration({
  value,
  change,
}: {
  value: Settings
  change: (next: Settings) => void
}) {
  const { fields, rule } = value
  return (
    <>
      <label className="block font-medium">
        Packaged check
        <select
          className={control}
          value={rule.check}
          onChange={(event) => {
            const id = event.target.value
            const nextFields: Settings['fields'] =
              id === 'tool_errors'
                ? ['tool_errors']
                : rule.check === 'tool_errors'
                  ? ['answer']
                  : fields
            change({
              ...value,
              fields: nextFields,
              instructions: dropStalePlaceholders(value.instructions, nextFields),
              rule:
                id === 'tool_errors'
                  ? { check: id, allowed: 0 }
                  : id === 'length'
                    ? { check: id, maximum: 280 }
                    : initial.rule,
            })
          }}
        >
          <option value="contains">Required text in each field</option>
          <option value="length">Total character limit</option>
          <option value="tool_errors">Recorded tool errors</option>
        </select>
      </label>
      {rule.check === 'contains' ? (
        <>
          <label className="block">
            Required text
            <input
              className={control}
              value={rule.text}
              required
              maxLength={4000}
              onChange={(e) => change({ ...value, rule: { ...rule, text: e.target.value } })}
            />
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={rule.case_sensitive}
              onChange={(e) =>
                change({ ...value, rule: { ...rule, case_sensitive: e.target.checked } })
              }
            />
            Match case
          </label>
        </>
      ) : rule.check === 'length' ? (
        <label className="block">
          Maximum characters
          <input
            className={control}
            type="number"
            min={1}
            max={1000000}
            required
            value={rule.maximum || ''}
            onChange={(e) =>
              change({ ...value, rule: { ...rule, maximum: Number(e.target.value) } })
            }
          />
        </label>
      ) : (
        <label className="block">
          Allowed errors
          <input
            className={control}
            type="number"
            min={0}
            max={31}
            required
            value={rule.allowed}
            onChange={(e) =>
              change({ ...value, rule: { ...rule, allowed: Number(e.target.value) } })
            }
          />
        </label>
      )}
      <fieldset className="flex flex-wrap gap-4">
        <legend className="mb-2 font-medium">Evidence fields</legend>
        {rule.check === 'tool_errors' ? (
          <p>Tool error count only. A successful retry still counts the earlier error.</p>
        ) : (
          (['input', 'answer'] as const).map((field) => (
            <label key={field} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={fields.includes(field)}
                onChange={(e) => {
                  const nextFields = e.target.checked
                    ? [...fields, field]
                    : fields.filter((f) => f !== field)
                  change({
                    ...value,
                    fields: nextFields,
                    instructions: dropStalePlaceholders(value.instructions, nextFields),
                  })
                }}
              />
              {field === 'answer' ? 'Actual answer' : 'Input'}
            </label>
          ))
        )}
      </fieldset>
      <label className="block">
        Instructions
        <textarea
          className={control}
          rows={2}
          required
          maxLength={4000}
          value={value.instructions}
          onChange={(e) => change({ ...value, instructions: e.target.value })}
        />
      </label>
      <p className="text-sm text-secondary">
        Only the packaged rule decides the verdict. Use each selected placeholder at most once{' '}
        {fields.map((f) => '{' + f + '}').join(' ') || 'require a field.'}
      </p>
    </>
  )
}
