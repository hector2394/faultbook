import type { components } from '@/local/openapi'
import { control } from '@/review/local/fields'
import { models, type Model } from './paid/money'

export type Settings = components['schemas']['Settings']
export const initial: Settings = {
  fields: ['answer'],
  instructions: 'Apply the rule to the selected evidence.',
  rule: { check: 'contains', text: '', case_sensitive: false },
}

const fieldNames = {
  input: 'Input',
  answer: 'Actual answer',
  tool_results: 'Tool calls and results',
}

function dropStalePlaceholders(instructions: string, usable: Settings['fields']) {
  const stale = [...instructions.matchAll(/\{(input|answer|tool_errors)\}/g)].some(
    (match) => !usable.includes(match[1] as Settings['fields'][number]),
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
  const paid = rule.check === 'model'
  const readable = paid
    ? (['input', 'answer', 'tool_results'] as const)
    : (['input', 'answer'] as const)
  return (
    <>
      <label className="block font-medium">
        Check
        <select
          className={control}
          value={rule.check}
          onChange={(event) => {
            const id = event.target.value
            const nextFields: Settings['fields'] =
              id === 'tool_errors'
                ? ['tool_errors']
                : rule.check === 'tool_errors' || fields.includes('tool_results')
                  ? ['answer']
                  : fields
            change({
              ...value,
              fields: nextFields,
              instructions: dropStalePlaceholders(
                value.instructions,
                id === 'model' ? [] : nextFields,
              ),
              rule:
                id === 'model'
                  ? { check: id, model: 'gpt-5.4-mini-2026-03-17' }
                  : id === 'tool_errors'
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
          <option value="model">OpenAI model (paid)</option>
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
      ) : rule.check === 'model' ? (
        <label className="block">
          Model
          <select
            className={control}
            value={rule.model}
            onChange={(e) =>
              change({ ...value, rule: { ...rule, model: e.target.value as Model } })
            }
          >
            {Object.entries(models).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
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
          readable.map((field) => (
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
                    instructions: dropStalePlaceholders(value.instructions, paid ? [] : nextFields),
                  })
                }}
              />
              {fieldNames[field]}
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
        {paid ? (
          'The model also gets the failure mode, its decision rule and both approved examples. Evidence is sent separately, so leave out placeholders such as {answer}.'
        ) : (
          <>
            Only the packaged rule decides the verdict. Use each selected placeholder at most once{' '}
            {fields.map((f) => '{' + f + '}').join(' ') || 'require a field.'}
          </>
        )}
      </p>
    </>
  )
}
