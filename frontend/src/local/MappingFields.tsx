import { useState } from 'react'
import { mappingFields, previewPointers } from './mapping'

export const fieldStyle = 'w-full rounded-md border bg-background px-3 py-2'

export function MappingFields({
  confirmed,
  onConfirm,
}: {
  confirmed: boolean
  onConfirm: (checked: boolean) => void
}) {
  const [template, setTemplate] = useState('')
  const fields = previewPointers(template)
  return (
    <>
      <label className="grid gap-1">
        Synthetic JSON template
        <textarea
          className={fieldStyle + ' font-mono'}
          rows={4}
          name="template"
          aria-describedby="local-template-help"
          maxLength={65_536}
          required
          placeholder='{"prompt":"Fictional input","answer":"Fictional response"}'
          value={template}
          onChange={(event) => setTemplate(event.target.value)}
        />
      </label>
      <p className="-mt-2 text-secondary" id="local-template-help">
        Use one invented row with the same shape as the file. Do not paste a real row.
      </p>
      <datalist id="local-mapping-paths">
        {fields.map((path) => (
          <option key={path} value={path} />
        ))}
      </datalist>
      <div className="grid gap-3 sm:grid-cols-2">
        {mappingFields.map(([key, label]) => (
          <label key={key} className="grid gap-1">
            {label}
            <input
              className={fieldStyle + ' font-mono'}
              name={key}
              required={key === 'input' || key === 'response'}
              list="local-mapping-paths"
              maxLength={4096}
              placeholder="/field"
            />
          </label>
        ))}
      </div>
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          name="confirmed"
          required
          checked={confirmed}
          onChange={(event) => onConfirm(event.target.checked)}
        />
        Confirm actual response
      </label>
    </>
  )
}
