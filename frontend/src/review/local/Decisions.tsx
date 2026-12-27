import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Check, Clock3, Undo2, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { spanTitle } from '@/components/utils'
import { canUseShortcut } from '@/layout/keys'
import { reviewHref } from '@/local/itemRoutes'
import type { Execution } from '@/local/api'
import { ExecutionDetail } from '@/local/ItemsPage'
import { PanelJump } from '../PanelJump'
import type { Label, Mode, Save } from './session'

type Evidence =
  | { trace: Execution; image?: never }
  | {
      trace?: never
      image: {
        id: string
        content: React.ReactNode
        question: string
        guidance: string
        blocked?: string
        locked?: boolean
        panel?: React.ReactNode
      }
    }

type Props = Evidence & {
  project: string
  revision: number
  mode?: Mode
  label?: Label
  history: Label[]
  save: (change: Extract<Parameters<Save>[0], { kind: 'decide' }>) => Promise<boolean>
  move: (delta: number) => void
  advance: () => void
  undo: () => void
  canUndo: boolean
  dirty: (value: boolean) => void
  busy: boolean
  error: string
}

export function Decisions({
  project,
  trace,
  image,
  revision,
  mode,
  label,
  history,
  save,
  move,
  advance,
  undo,
  canUndo,
  dirty,
  busy,
  error,
}: Props) {
  const blocked = image ? !!image.blocked : trace.conflicting !== false
  const evidence = useRef<HTMLDivElement>(null)
  function inspect(id: string) {
    const details = evidence.current?.querySelectorAll<HTMLDetailsElement>('details[data-span]')
    const linked = Array.from(details ?? []).find((d) => d.dataset.span === id)
    if (linked) {
      linked.open = true
      const summary = linked.querySelector('summary')
      summary?.focus({ preventScroll: true })
      summary?.scrollIntoView({ block: 'center' })
    }
  }
  const [writing, setWriting] = useState(false)
  const callOptions = useMemo(() => {
    if (!writing || !trace?.trace) return []
    return trace.trace.spans
      .filter((span) => span.operation === 'tool' && span.id)
      .map((span, i) => (
        <option key={span.id} value={span.id ?? ''}>
          {i + 1} · {spanTitle(span.name)}
        </option>
      ))
  }, [trace, writing])
  const [note, setNote] = useState(label?.note ?? '')
  const [call, setCall] = useState(label?.call ?? '')
  const [reason, setReason] = useState('')
  const input = useRef<HTMLTextAreaElement>(null)
  const reasonInput = useRef<HTMLInputElement>(null)
  const alert = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    if (error) alert.current?.scrollIntoView({ block: 'nearest' })
  }, [error])
  function discard() {
    document.getElementById('review-panel')?.focus({ preventScroll: true })
    setWriting(false)
    setReason('')
    setNote(label?.note ?? '')
    setCall(label?.call ?? '')
    dirty(false)
  }
  function fail() {
    setWriting(true)
    dirty(true)
  }
  useEffect(() => {
    if (writing) input.current?.focus()
  }, [writing])
  async function decide(value: Label['value']) {
    if (busy) return
    if (value === 'Fail' && !note.trim()) {
      fail()
      input.current?.focus()
      return
    }
    if (label && !reason.trim()) {
      reasonInput.current?.focus()
      return
    }
    const ok = await save({
      kind: 'decide',
      execution: image ? image.id : trace.id,
      revision,
      mode: mode?.id ?? 0,
      rubric: mode?.revision ?? 0,
      value,
      note: value === 'Fail' ? note.trim() : '',
      call: value === 'Fail' && call ? call : null,
      reason: label ? reason.trim() : '',
    })
    if (ok) {
      dirty(false)
      setWriting(false)
      setReason('')
      advance()
    }
  }
  // Long traces can paint before passive effects register the first shortcut.
  useLayoutEffect(() => {
    function key(event: KeyboardEvent) {
      if (!canUseShortcut(event) || event.metaKey || event.ctrlKey || busy) return
      const k = event.key.toLowerCase()
      if (k === 'e' && trace) {
        const spans = Array.from(evidence.current?.querySelectorAll('details') ?? [])
        const active = document.activeElement?.closest('details')
        const open = spans.some((span) => !span.open)
        spans.forEach((span) => {
          span.open = open
        })
        if (active && evidence.current?.contains(active)) {
          const summary = active.querySelector('summary')
          summary?.focus({ preventScroll: true })
          summary?.scrollIntoView({ block: 'nearest' })
        }
      } else if (k === 'j' || k === 'arrowright') move(1)
      else if (k === 'k' || k === 'arrowleft') move(-1)
      else if (image?.locked) return
      else if (k === 'u' && canUndo && !writing) undo()
      else if (writing || (blocked && (k === 'p' || k === 'f'))) return
      else if (k === 'p') void decide(mode ? 'Present' : 'Pass')
      else if (k === 'f') {
        if (mode) void decide('Absent')
        else fail()
      } else if (k === 'd') void decide(mode ? 'Unreviewed' : 'Defer')
      else return
      event.preventDefault()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })
  return (
    <div className="review-grid">
      <div
        ref={evidence}
        id="evidence"
        className="min-w-0 space-y-2 overflow-y-auto px-4 py-2 [overflow-wrap:anywhere] sm:px-6 lg:space-y-4 lg:px-8 lg:py-6"
        tabIndex={0}
        role="region"
        aria-label={image ? 'Image evidence' : 'Execution details'}
      >
        <PanelJump to="review-panel">Jump to decision</PanelJump>
        {image ? image.content : <ExecutionDetail item={trace} inQueue />}
      </div>
      <aside
        id="review-panel"
        tabIndex={-1}
        aria-label="Review decision"
        className="min-w-0 space-y-5 overflow-y-auto border-t bg-muted p-[20px] [overflow-wrap:anywhere] lg:border-l lg:border-t-0"
      >
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-x-2 text-xs font-medium text-secondary">
            {image?.locked ? 'Locked decisions' : mode ? 'Failure mode · Revision ' + mode.revision : 'Outcome · First pass'}
            <PanelJump to="evidence">Back to evidence</PanelJump>
          </div>
          <h2>{image?.question ?? mode?.name ?? 'Did the user get a usable answer?'}</h2>
          {image && <p className="text-body">{image.guidance}</p>}
          {mode && (
            <>
              <p>{mode.definition}</p>
              <p className="font-medium">{mode.rule}</p>
              <details>
                <summary className="cursor-pointer text-link">See examples</summary>
                <p className="mt-2">Pass · {mode.passed}</p>
                <p>Fail · {mode.failed}</p>
              </details>
            </>
          )}
        </div>
        {image?.blocked && <p role="status" className="text-warning">{image.blocked}</p>}
        {blocked && trace && (
          <p role="status" className="text-warning">
            {trace.conflicting
              ? 'Resolve the conflicting evidence before recording a verdict.'
              : 'The evidence could not be checked for conflicts.'}{' '}
            <a className="text-link underline" href={reviewHref(project, trace.id)}>
              Review evidence
            </a>
          </p>
        )}
        {label && (
          <div className="space-y-2 rounded-lg border bg-background p-3">
            <div className="font-medium">Saved · {label.value}</div>
            {label.note && <p className="whitespace-pre-wrap">{label.note}</p>}
            {label.reason && <p className="text-sm text-secondary">Reason · {label.reason}</p>}
            {label.call && (
              <Button variant="ghost" size="sm" onClick={() => inspect(label.call!)}>
                Inspect linked call
              </Button>
            )}
          </div>
        )}
        <fieldset disabled={busy || image?.locked} hidden={image?.locked} className="min-w-0 space-y-3">
          {label && (
            <label className="block text-sm font-medium">
              Reason for revision
              <input
                ref={reasonInput}
                value={reason}
                maxLength={4000}
                className="mt-1 block w-full rounded-md border bg-background p-2 font-normal"
                placeholder="Required before replacing the saved label."
                onChange={(event) => {
                  setReason(event.target.value)
                  dirty(event.target.value.trim().length > 0 || writing)
                }}
              />
            </label>
          )}
          {!writing ? (
            <div className="flex flex-wrap gap-2 [&>button]:whitespace-nowrap [&>button]:px-2">
              <Button
                className="flex-1"
                disabled={blocked}
                variant="outline"
                onClick={() => decide(mode ? 'Present' : 'Pass')}
              >
                <Check />
                {mode ? 'Present' : 'Pass'} <kbd>P</kbd>
              </Button>
              <Button
                className="flex-1"
                disabled={blocked}
                variant="outline"
                onClick={() => (mode ? decide('Absent') : fail())}
              >
                <X />
                {mode ? 'Absent' : 'Fail'} <kbd>F</kbd>
              </Button>
              <Button
                className="w-full"
                variant="ghost"
                onClick={() => decide(mode ? 'Unreviewed' : 'Defer')}
              >
                <Clock3 />
                {mode ? 'Unreviewed' : 'Defer'} <kbd>D</kbd>
              </Button>
              {reason.trim() && (
                <Button className="w-full" variant="ghost" onClick={discard}>
                  Discard
                </Button>
              )}
            </div>
          ) : (
            <>
              <label className="block font-medium">
                First problem
                <textarea
                  ref={input}
                  value={note}
                  maxLength={4000}
                  rows={4}
                  className="mt-2 block w-full rounded-md border bg-background p-3 font-normal"
                  placeholder="Explain what went wrong."
                  onChange={(event) => setNote(event.target.value)}
                  onKeyDown={(event) => {
                    if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
                      event.preventDefault()
                      void decide('Fail')
                    }
                    if (event.key === 'Escape') event.currentTarget.blur()
                  }}
                />
              </label>
              {callOptions.length > 0 && (
                <select
                  aria-label="Link a tool call"
                  className="w-full rounded-md border bg-background p-2"
                  value={call}
                  onChange={(event) => setCall(event.target.value)}
                >
                  <option value="">No linked call</option>
                  {callOptions}
                </select>
              )}
              <div className="flex flex-wrap gap-2">
                <Button disabled={!note.trim() || (!!label && !reason.trim())} onClick={() => decide('Fail')}>
                  Save failure
                </Button>
                <Button variant="ghost" onClick={discard}>
                  Discard
                </Button>
              </div>
            </>
          )}
          {error && (
            <p ref={alert} role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <Button variant="ghost" size="sm" disabled={!canUndo || writing} onClick={undo}>
            <Undo2 />
            Undo last label <kbd>U</kbd>
          </Button>
        </fieldset>
        {image?.panel}
        <details className="border-t pt-4">
          <summary className="cursor-pointer font-medium">
            Review history ({history.length})
          </summary>
          {[...history].reverse().map((entry) => (
            <div key={entry.id} className="mt-3 border-l-2 pl-3">
              <p className="font-medium">
                {entry.value}
                {entry.reversed ? ' · Undone' : ''}
                {entry.informed && ' · Informed by judge'}
              </p>
              <p className="text-xs text-secondary">
                Evidence v{entry.revision}
                {entry.mode ? ' · Rubric v' + entry.rubric : ''} · {entry.reviewer} ·{' '}
                {entry.selection}
              </p>
              {entry.note && <p className="mt-1 whitespace-pre-wrap">{entry.note}</p>}
              {entry.reason && (
                <p className="mt-1 text-sm text-secondary">Reason · {entry.reason}</p>
              )}
            </div>
          ))}
        </details>
      </aside>
    </div>
  )
}
