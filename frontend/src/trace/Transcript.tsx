import { useCallback, useState, type ReactNode } from 'react'
import {
  Bot,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
  Database,
  UserRound,
} from 'lucide-react'
import type { ToolCall, Trace } from '@/model'
import { Button } from '@/components/ui/button'
import { cn } from '@/components/utils'
import { resultLabel, ToolDetails } from './ToolDetails'

export function useCalls(trace: Trace, initial?: string) {
  const [opened, setOpened] = useState<string[]>(initial ? [initial] : [])
  const expanded = opened.length === trace.calls.length
  function toggleAll() {
    setOpened(expanded ? [] : trace.calls.map((call) => call.id))
  }
  function toggle(id: string) {
    setOpened((ids) => (ids.includes(id) ? ids.filter((item) => item !== id) : [...ids, id]))
  }
  const inspect = useCallback((id: string) => {
    setOpened((ids) => (ids.includes(id) ? ids : [...ids, id]))
    const target = document.getElementById(`call-${id}`)
    target?.focus({ preventScroll: true })
    target?.scrollIntoView({ block: 'start' })
  }, [])
  return { opened, expanded, toggle, toggleAll, inspect }
}

function CallRow({
  call,
  position,
  controls,
  locate,
}: {
  call: ToolCall
  position: number
  controls: ReturnType<typeof useCalls>
  locate?: (id: string) => void
}) {
  const open = controls.opened.includes(call.id)
  const { result } = call
  const warning =
    result.kind === 'missing' ||
    (result.kind === 'rows' && result.rows.length === 0) ||
    (result.kind === 'text' && result.truncated)
  return (
    <li className={cn('rounded-lg border', open && 'border-emphasis shadow-xs')}>
      <button
        id={`call-${call.id}`}
        aria-expanded={open}
        onClick={() => controls.toggle(call.id)}
        className="flex min-h-12 w-full scroll-mt-5 flex-wrap items-center gap-x-2 gap-y-1 rounded-lg px-3 py-2 text-left hover:bg-muted"
      >
        <ChevronRight className={cn('size-4 text-secondary', open && 'rotate-90')} />
        <span className="font-mono text-xs text-secondary">
          {String(position).padStart(2, '0')}
        </span>
        <Database className="size-4 text-secondary" />
        <span className="break-all font-mono text-[13px] font-medium">{call.name}</span>
        <span className={cn('badge', result.kind === 'error' ? 'bad' : warning ? 'warn' : 'good')}>
          {resultLabel(result)}
        </span>
        {result.kind === 'rows' && result.truncated && (
          <span className="badge warn">Truncated</span>
        )}
        {call.repeated && <span className="badge warn">Repeated</span>}
        <span className="ml-auto font-mono text-xs text-secondary">{call.latencyMs} ms</span>
      </button>
      {open && (
        <>
          <ToolDetails call={call} />
          {locate && (
            <Button variant="soft" size="sm" className="mb-4 ml-4" onClick={() => locate(call.id)}>
              Locate span {position}
            </Button>
          )}
        </>
      )}
    </li>
  )
}

export function Transcript({
  trace,
  controls,
  locate,
  answer,
}: {
  answer?: ReactNode
  trace: Trace
  controls: ReturnType<typeof useCalls>
  locate?: (id: string) => void
}) {
  return (
    <section aria-label="Transcript" className="min-w-0 space-y-6 [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-secondary">
        <span className="font-mono">{trace.duration}</span>
        <span className="font-mono">
          {trace.tokens?.toLocaleString('en-US') ?? 'Unknown'} tokens
        </span>
        <span className="font-mono">{trace.cost ?? 'Cost unknown'}</span>
        {trace.signals?.map((signal) => (
          <span className="text-warning" key={signal}>
            {signal}
          </span>
        ))}
      </div>
      <div>
        <h2 className="flex items-center gap-2">
          <UserRound className="size-4" /> Question
        </h2>
        <p className="mt-2 whitespace-pre-wrap">{trace.question}</p>
      </div>
      <div>
        <div className="mb-2 flex flex-wrap items-center justify-between">
          <h2>
            Tool calls{' '}
            <span className="ml-1 font-mono text-sm text-secondary">{trace.calls.length}</span>
          </h2>
          {trace.calls.length > 0 && (
            <Button variant="ghost" size="sm" onClick={controls.toggleAll}>
              {controls.expanded ? <ChevronsDownUp /> : <ChevronsUpDown />}
              {controls.expanded ? 'Collapse all' : 'Expand all'} <kbd>E</kbd>
            </Button>
          )}
        </div>
        <ol className="space-y-2">
          {trace.calls.map((call, index) => (
            <CallRow
              key={call.id}
              call={call}
              controls={controls}
              position={index + 1}
              locate={locate}
            />
          ))}
        </ol>
      </div>
      <div>
        <h2 className="flex items-center gap-2">
          <Bot className="size-5 text-link" /> Final answer
        </h2>
        {answer ?? (
          <p className="mt-2 whitespace-pre-wrap">{trace.answer ?? 'No final answer recorded.'}</p>
        )}
      </div>
    </section>
  )
}
