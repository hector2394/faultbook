import { useEffect } from 'react'
import { ArrowLeft, ArrowRight, BookOpen, CornerDownRight, Layers, ListChecks } from 'lucide-react'
import { Comparison } from '@/components/Comparison'
import { Button } from '@/components/ui/button'
import { canUseShortcut } from '@/layout/keys'
import { href, reviewLink, type ReviewRoute } from '@/layout/navigation'
import type { Example, Report, Sample } from '@/model'
import { TraceNavigation } from '@/trace/TraceNavigation'
import { Transcript, useCalls } from '@/trace/Transcript'
import { LabelPanel } from './LabelPanel'
import type { PracticeControls } from './usePractice'

function QueueLinks({ route, sample }: { route: ReviewRoute; sample: Sample }) {
  const { item, report, practice } = route
  return (
    <div className="flex flex-wrap gap-1">
      {['Development', 'Practice'].map((name) => {
        const isPractice = name === 'Practice'
        const first = isPractice
          ? (sample.practice.find((entry) => entry.mode === report.id) ?? sample.practice[0])
          : sample.development.find((entry) => entry.trace.id === report.exampleId)
        if (!first) return null
        const active = isPractice === practice
        return (
          <Button key={name} size="sm" asChild variant={active ? 'soft' : 'ghost'}>
            <a
              aria-current={active ? 'page' : undefined}
              href={reviewLink(active ? item : first, report)}
            >
              {name}
            </a>
          </Button>
        )
      })}
    </div>
  )
}

function SavedReview({
  item,
  report,
  inspect,
  pair,
}: {
  item: Example
  report: Report
  inspect: (id: string) => void
  pair?: Example
}) {
  if (!item.review) return null
  const callId = report.check?.callId ?? item.review.callId
  return (
    <>
      <div className="space-y-5">
        <Comparison example={item} report={report} />
        <Button variant="outline" size="sm" onClick={() => inspect(callId)}>
          <CornerDownRight /> Inspect call {callId}
        </Button>
      </div>
      {pair && (
        <a
          className="inline-flex items-center gap-1 text-[13px] font-medium text-link hover:underline"
          href={reviewLink(pair, report)}
        >
          Compare other run <ArrowRight className="size-4" />
        </a>
      )}
      <p className="text-xs text-secondary">
        Saved example. Switch to Practice to label fictional traces. Both queues are outside study
        totals.
      </p>
    </>
  )
}

export function ReviewPage({
  sample,
  route,
  practice,
}: {
  sample: Sample
  route: ReviewRoute
  practice: PracticeControls
}) {
  const { queue, item, report } = route
  const { trace } = item
  const position = queue.indexOf(item)
  const calls = useCalls(trace, report.check?.callId ?? item.review?.callId)
  const pair = queue.find((entry) => entry !== item && entry.trace.inputId === trace.inputId)

  function move(index: number) {
    const next = queue[index]
    if (next) window.location.hash = reviewLink(next, report)
  }

  function undo() {
    const id = practice.undoLast()
    if (!id) return
    if (id !== trace.id) move(queue.findIndex((entry) => entry.trace.id === id))
    else document.getElementById('pass')?.focus()
  }

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (!canUseShortcut(event) || event.ctrlKey || event.metaKey) return
      if (event.target instanceof HTMLPreElement && event.key.startsWith('Arrow')) return
      const key = event.key.toLowerCase()
      const actions: Record<string, string> = { p: 'pass', f: 'fail', d: 'defer', u: 'undo' }
      if (key === 'e') calls.toggleAll()
      else if (['j', 'arrowdown', 'arrowright'].includes(key))
        document.getElementById('next')?.click()
      else if (['k', 'arrowup', 'arrowleft'].includes(key))
        document.getElementById('previous')?.click()
      else if (route.practice && actions[key]) document.getElementById(actions[key])?.click()
      else return
      event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  return (
    <div className="review-frame">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-5 py-3 lg:px-7">
        <QueueLinks route={route} sample={sample} />
        <TraceNavigation id={trace.id} position={position} total={queue.length} onMove={move} />
      </div>
      <p className="border-b bg-muted px-5 py-2 text-xs lg:hidden">
        Use a desktop for side-by-side review.
      </p>
      <div className="review-grid">
        <div
          className="min-w-0 overflow-y-auto p-5 lg:px-8"
          tabIndex={0}
          role="region"
          aria-label="Scroll transcript"
        >
          <Transcript trace={trace} controls={calls} />
        </div>
        <section
          className="min-w-0 space-y-5 overflow-y-auto border-t bg-panel p-5 lg:border-l lg:border-t-0 lg:p-6"
          aria-label="Review panel"
        >
          {route.practice && (
            <p className="flex items-center gap-2 text-[13px] font-medium text-secondary">
              <ListChecks className="size-4" /> {practice.completed} of {queue.length} reviewed ·{' '}
              {practice.deferred} deferred
            </p>
          )}
          <div className="border-b pb-5">
            <h2>{report.name}</h2>
            <p className="my-2 flex items-center gap-1.5 text-xs font-medium text-secondary">
              <BookOpen className="size-3.5" />
              Rubric {report.rubric.version}
            </p>
            <p className="text-[13px] text-body">{report.rubric.rule}</p>
          </div>
          {route.practice ? (
            <LabelPanel practice={practice} item={item} undo={undo} />
          ) : (
            <SavedReview item={item} report={report} inspect={calls.inspect} pair={pair} />
          )}
          <div className="flex flex-wrap gap-2 border-t pt-4">
            <Button size="sm" asChild>
              <a href={href('overview', report.id)}>
                <Layers /> Overview
              </a>
            </Button>
            <Button size="sm" variant="ghost" asChild>
              <a href={href('judges', report.id)}>
                <ArrowLeft /> Judge report
              </a>
            </Button>
          </div>
        </section>
      </div>
    </div>
  )
}
