import type { components } from '@/local/openapi'
import { control } from '@/review/local/fields'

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

// These checks always read the same evidence, so there is nothing to select.
const fixedEvidence: {
  [check in Settings['rule']['check']]?: { fields: Settings['fields']; note: string }
} = {
  tool_errors: {
    fields: ['tool_errors'],
    note: 'Every failed attempt counts, even after a successful retry. Unknown outcomes only prevent a verdict if they could change it. Check the answer separately.',
  },
  numbers: {
    fields: ['input', 'answer', 'tool_results'],
    note: 'Input, actual answer and tool results. JSONL rows have no recorded tool results, so they get no verdict.',
  },
  measurement: {
    fields: ['input', 'answer', 'tool_results'],
    note: 'Uses the input to find the requested tool result. Checks the answer’s exact value and unit together. Ambiguous results and JSONL rows get no verdict.',
  },
  reply: {
    fields: ['answer'],
    note: 'Actual answer. If there is none, the trace must show that the run ended normally.',
  },
}

function dropStalePlaceholders(instructions: string, usable: Settings['fields']) {
  const stale = [...instructions.matchAll(/\{(input|answer|tool_errors)\}/g)].some(
    (match) => !usable.includes(match[1] as Settings['fields'][number]),
  )
  return stale ? initial.instructions : instructions
}

export function Configuration({
  value,
  models,
  change,
}: {
  value: Settings
  models: components['schemas']['ModelOption'][]
  change: (next: Settings) => void
}) {
  const { fields, rule } = value
  const model = rule.check === 'model'
  const selected = model
    ? models.findIndex(
        ({ rule: candidate }) =>
          candidate.model === rule.model &&
          candidate.target?.name === rule.target?.name &&
          candidate.target?.protocol === rule.target?.protocol &&
          candidate.target?.destination === rule.target?.destination,
      )
    : -1
  const fixed = fixedEvidence[rule.check]
  const readable = model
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
            const id = event.target.value as Settings['rule']['check']
            const nextFields: Settings['fields'] =
              fixedEvidence[id]?.fields ??
              (fixed || fields.includes('tool_results') ? ['answer'] : fields)
            change({
              ...value,
              fields: nextFields,
              instructions: dropStalePlaceholders(
                value.instructions,
                id === 'model' ? [] : nextFields,
              ),
              rule:
                id === 'model'
                  ? (models.find((option) => !option.missing_key) ?? models[0]!).rule
                  : id === 'tool_errors'
                    ? { check: id, allowed: 0 }
                    : id === 'length'
                      ? { check: id, maximum: 280 }
                      : id === 'numbers' || id === 'measurement' || id === 'reply'
                        ? { check: id }
                        : initial.rule,
            })
          }}
        >
          <option value="contains">Required text in each field</option>
          <option value="length">Total character limit</option>
          <option value="tool_errors">Recorded tool errors</option>
          <option value="numbers">Numbers match the tool results</option>
          <option value="measurement">Measurement matches the tool result</option>
          <option value="reply">Run ends with a reply</option>
          <option value="model" disabled={!models.length}>
            Model judge
          </option>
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
        <div className="space-y-2">
          <label className="block">
            Model
            <select
              className={control}
              value={selected}
              onChange={(event) =>
                change({ ...value, rule: models[Number(event.target.value)]!.rule })
              }
            >
              {selected === -1 && (
                <option value={-1} disabled>
                  Unavailable · {rule.model}
                </option>
              )}
              {models.map((option, index) => (
                <option key={option.label} value={index}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          {models[selected] ? (
            <p className="text-sm text-secondary">
              Destination <code>{models[selected].destination}</code>
            </p>
          ) : (
            <p className="text-sm text-warning">
              This destination changed or was removed. Select a model to save a new revision.
            </p>
          )}
        </div>
      ) : rule.check === 'tool_errors' ? (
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
      ) : null}
      <fieldset className="flex flex-wrap gap-4">
        <legend className="mb-2 font-medium">Evidence fields</legend>
        {fixed ? (
          <p>{fixed.note}</p>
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
                    instructions: dropStalePlaceholders(
                      value.instructions,
                      model ? [] : nextFields,
                    ),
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
        {model ? (
          'The model also gets the failure mode, its decision rule and both approved examples. Evidence is sent separately, so leave out placeholders such as {answer}.'
        ) : (
          <>
            Only the packaged rule decides the verdict. Use each selected placeholder at most once{' '}
            {fields
              .filter((field) => field !== 'tool_results')
              .map((field) => '{' + field + '}')
              .join(' ') || 'require a field.'}
          </>
        )}
      </p>
    </>
  )
}
