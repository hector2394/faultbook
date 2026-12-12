import { Bot, Database, RotateCw, type LucideIcon } from 'lucide-react'
import type { Trace } from '@/model'
import { resultLabel } from '@/trace/ToolDetails'
import { cn } from '@/components/utils'

function Step({
  icon: Icon,
  label,
  value,
  tone,
}: {
  icon: LucideIcon
  label: string
  value: string
  tone: string
}) {
  return (
    <li className="flex min-w-0 items-center gap-3">
      <span className={cn('flex size-9 shrink-0 items-center justify-center rounded-lg', tone)}>
        <Icon className="size-[18px]" />
      </span>
      <div className="leading-5">
        <div className="text-xs text-secondary">{label}</div>
        <span className="text-[13px] font-medium">{value}</span>
      </div>
    </li>
  )
}

export function TracePreview({ trace }: { trace: Trace }) {
  return (
    <ol aria-label="Trace summary" className="trace-preview">
      {trace.calls.map(({ id, result }, index) => {
        const error = result.kind === 'error'
        const empty = result.kind === 'rows' && !result.rows.length
        return (
          <Step
            key={id}
            icon={index ? RotateCw : Database}
            label={index ? 'Retry' : 'SQL query'}
            tone={error ? 'bad' : empty ? 'warn' : 'good'}
            value={
              error ? 'Tool error' : empty ? '0 rows returned' : resultLabel(result) + ' returned'
            }
          />
        )
      })}
      <Step
        icon={Bot}
        label="Final answer"
        value={trace.answer ?? 'No answer'}
        tone="bg-accent text-link"
      />
    </ol>
  )
}
