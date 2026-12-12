import { CornerDownRight } from 'lucide-react'
import { cn } from '@/components/utils'
import { fields, type Field, type ImportRequest, type Preview } from './display'

type Props = {
  preview: Extract<Preview, { kind: 'map' }>
  request: ImportRequest
  update: (request: ImportRequest) => void
}

export function FieldPicker({ preview, request, update }: Props) {
  const { mapping = preview.mapping, confirmed = false, reviewed = false } = request
  const additions = preview.fields.filter((field) => field.added)
  const warning =
    preview.fields.find((field) => field.pointer === mapping.response)?.responseWarning ??
    (mapping.response && mapping.response === mapping.reference
      ? 'Choose different paths for the actual response and the reference.'
      : undefined)
  const missing = preview.required.filter((field) => !mapping[field] && field !== 'response')

  return (
    <>
      <div className="grid items-start gap-6 lg:grid-cols-[1.25fr_1fr]">
        <section className="min-w-0">
          <div className="section-title">
            <h2>Synthetic preview</h2>
            <span className="text-xs text-secondary">Choose a value or use the path menus</span>
          </div>
          <ul className="panel bg-panel py-2 font-mono text-xs leading-5">
            {preview.fields.map(({ pointer, value, choices, added }) => {
              const parts = pointer.split('/').slice(1)
              const label = parts.at(-1)?.replaceAll('~1', '/').replaceAll('~0', '~')
              const selected = mapping.response === pointer
              const field = choices[0]
              const assigned = choices.find((choice) => mapping[choice] === pointer)
              const content = (
                <>
                  <span className="inline-flex items-center gap-1">
                    {parts.length > 1 && <CornerDownRight className="size-3 text-secondary" />}
                    {label}
                  </span>
                  <span className={cn('text-body', selected && 'text-link')}>{value}</span>
                  {added && <span className="badge warn ml-auto font-sans">New · private</span>}
                  {assigned && (
                    <span
                      className={cn('ml-auto font-sans text-secondary', selected && 'text-link')}
                    >
                      {fields[assigned]}
                    </span>
                  )}
                </>
              )
              const className = cn(
                'flex min-h-6 w-full flex-wrap items-baseline gap-x-2 py-0.5 pr-3 text-left [overflow-wrap:anywhere]',
                field && 'hover:bg-hover',
                selected && 'bg-accent font-medium text-link',
              )
              const style = { paddingLeft: 16 * parts.length }
              return (
                <li key={pointer}>
                  {field ? (
                    <button
                      className={className}
                      style={style}
                      aria-pressed={mapping[field] === pointer}
                      onClick={() => update({ mapping: { ...mapping, [field]: pointer } })}
                    >
                      {content}
                      <span className="sr-only">
                        Use {pointer} as {fields[field]}
                      </span>
                    </button>
                  ) : (
                    <div className={className} style={style}>
                      {content}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
        <section className="min-w-0">
          <div className="section-title">
            <h2>Field mapping</h2>
            {preview.version && <span className="badge good">Reused v{preview.version}</span>}
          </div>
          <p className="mb-3 text-[13px] text-secondary">
            Choose JSON Pointers. Fields marked * are required. This file includes failed and
            missing responses.
          </p>
          <div className="space-y-2">
            {(Object.keys(fields) as Field[]).map((field) => (
              <label
                key={field}
                className="grid items-center gap-1 text-[13px] font-medium min-[400px]:grid-cols-[126px_minmax(0,1fr)]"
              >
                <span>
                  {fields[field]}
                  {preview.required.includes(field) && <span aria-hidden="true"> *</span>}
                </span>
                <select
                  className="ingest-select font-mono"
                  required={preview.required.includes(field)}
                  value={mapping[field]}
                  onChange={(event) =>
                    update({ mapping: { ...mapping, [field]: event.target.value } })
                  }
                >
                  {field !== 'input' && (
                    <option value="">{field === 'response' ? 'Choose a path…' : 'Unmapped'}</option>
                  )}
                  {preview.fields
                    .filter(({ choices }) => choices.includes(field))
                    .map(({ pointer }) => (
                      <option key={pointer}>{pointer}</option>
                    ))}
                </select>
              </label>
            ))}
          </div>
          {missing.length > 0 && (
            <p role="alert" className="mt-3 text-[13px] text-danger">
              Choose a path for {missing.map((field) => fields[field]).join(' and ')}.
            </p>
          )}
          {warning && (
            <p role="alert" className="mt-3 text-[13px] text-danger">
              {warning}
            </p>
          )}
        </section>
      </div>
      <div className="space-y-3 text-[13px]">
        {additions.length > 0 && (
          <label className="flex items-start gap-2 rounded-md bg-muted p-3">
            <input
              type="checkbox"
              className="mt-1"
              checked={reviewed}
              onChange={(event) => update({ ...request, reviewed: event.target.checked })}
            />
            <span>
              I reviewed the new fields{' '}
              <code>{additions.map((field) => field.pointer).join(' and ')}</code>. Keep them
              private and excluded from judge inputs and exports.
            </span>
          </label>
        )}
        <label className="flex items-start gap-2">
          <input
            type="checkbox"
            className="mt-1"
            disabled={!mapping.response || !!warning || missing.length > 0}
            checked={confirmed}
            onChange={(event) => update({ ...request, confirmed: event.target.checked })}
          />
          <span>
            I confirm <code>{mapping.response || 'the selected path'}</code> is the actual response.
            A reference never fills a missing answer.
          </span>
        </label>
      </div>
    </>
  )
}
