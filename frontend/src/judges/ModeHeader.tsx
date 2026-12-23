import { control } from '@/review/local/fields'
import type { Mode } from '@/review/local/session'

export function ModeHeader({
  title,
  about,
  options,
  mode,
  select,
  disabled,
}: {
  title: string
  about: string
  options: Mode[]
  mode: Mode
  select: (id: number) => void
  disabled: boolean
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1>{title}</h1>
        <p className="text-secondary">{about}</p>
      </div>
      <label className="min-w-0 font-medium">
        Saved failure mode
        <select
          className={control}
          disabled={disabled}
          value={mode.id}
          onChange={(event) => select(Number(event.target.value))}
        >
          {options.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name} · v{m.revision}
            </option>
          ))}
        </select>
      </label>
    </div>
  )
}
