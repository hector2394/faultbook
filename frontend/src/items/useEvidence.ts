import { useEffect, useRef } from 'react'
import type { Item, Span } from '@/ingest/display'
import { evidenceLink } from '@/layout/navigation'
import { useCalls } from '@/trace/Transcript'

function focusStep(span: Span) {
  const node = document.getElementById('step-' + span.id)
  node?.focus({ preventScroll: true })
  node?.scrollIntoView({ block: 'nearest' })
}

export function useEvidence(item: Item, step?: Span) {
  const { trace } = item
  const calls = useCalls(trace, step?.callId)
  const { inspect } = calls
  const locating = useRef(false)

  useEffect(() => {
    if (step) {
      if (locating.current || !step.callId) focusStep(step)
      else inspect(step.callId)
    }
    locating.current = false
  }, [step, inspect])

  function locate(callId: string) {
    const span = item.spans.find((entry) => entry.callId === callId)
    if (!span) return
    if (span === step) return focusStep(span)
    locating.current = true
    window.location.hash = evidenceLink(item, span.id)
  }
  function open(span: Span) {
    if (span !== step) window.location.hash = evidenceLink(item, span.id)
    else if (span.callId) inspect(span.callId)
  }

  return { calls, open, locate }
}
