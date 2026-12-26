import { useRef, type KeyboardEvent } from 'react'
import { Bot, Check, Clock3, Eye, EyeOff, RotateCcw, Undo2, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Verdict } from '@/components/Comparison'
import { countActivity } from '@/layout/activity'
import { Feedback } from '@/layout/Help'
import type { Example } from '@/model'
import type { PracticeControls } from './usePractice'

function Prediction({ practice, item }: { practice: PracticeControls; item: Example }) {
  const { inputId } = item.trace
  const remaining = practice.remaining(inputId)
  const exposed = practice.state.revealed.includes(inputId)
  if (remaining > 0)
    return (
      <div className="flex items-start gap-2 text-[13px] text-secondary">
        <EyeOff className="mt-0.5 size-4 shrink-0" />
        <p>
          {exposed ? 'Previously viewed. ' : ''}Judge hidden until you label {remaining} more{' '}
          {remaining === 1 ? 'run' : 'runs'} for this input.
        </p>
      </div>
    )
  if (!exposed)
    return (
      <Button
        variant="outline"
        onClick={() => {
          practice.reveal(inputId)
          countActivity('demo', 'reveals')
        }}
      >
        <Eye /> Reveal judge
      </Button>
    )
  return (
    <div>
      <h3 className="flex items-center gap-2">
        <Bot className="size-4" /> Judge <Verdict verdict={item.prediction.verdict} />
      </h3>
      <p className="mt-2">{item.prediction.reason}</p>
      <p className="mt-2 text-xs text-secondary">Further edits are informed by this verdict.</p>
      <div className="mt-2 text-xs">
        <Feedback />
      </div>
    </div>
  )
}

function Reset({ onReset }: { onReset: () => void }) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="ghost" size="sm">
          <RotateCcw />
          Reset practice
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogTitle>Reset practice?</DialogTitle>
        <DialogDescription className="my-4 text-secondary">
          Clear all practice labels, notes and undo history in this tab. The reports stay unchanged.
        </DialogDescription>
        <div className="flex flex-wrap justify-end gap-2">
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <DialogClose asChild>
            <Button variant="destructive" onClick={onReset}>
              Clear practice
            </Button>
          </DialogClose>
        </div>
      </DialogContent>
    </Dialog>
  )
}

export function LabelPanel({
  practice,
  item,
  undo,
}: {
  practice: PracticeControls
  item: Example
  undo: () => void
}) {
  const { id } = item.trace
  const current = practice.state.current[id]
  const decision = current?.decision
  const note = practice.drafts[id]
  const noteRef = useRef<HTMLTextAreaElement>(null)
  function editFailure() {
    practice.draft(id, note ?? (decision?.outcome === 'Fail' ? decision.note : ''))
    requestAnimationFrame(() => noteRef.current?.focus())
  }
  function saveNote() {
    if (!note?.trim()) return
    practice.record(item, { outcome: 'Fail', note: note.trim() })
    document.getElementById('fail')?.focus()
  }
  function onKey(event: KeyboardEvent) {
    if (
      (event.metaKey || event.ctrlKey) &&
      event.key === 'Enter' &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault()
      saveNote()
    }
    if (event.key === 'Escape') document.getElementById('fail')?.focus()
  }
  return (
    <div className="space-y-4">
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2>Your review</h2>
          {decision?.outcome === 'Defer' ? (
            <span className="badge warn">Deferred</span>
          ) : decision ? (
            <Verdict verdict={decision.outcome} />
          ) : (
            <span className="text-xs text-secondary">Unlabeled</span>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            id="pass"
            variant="outline"
            size="sm"
            onClick={() => practice.record(item, { outcome: 'Pass' })}
          >
            <Check className="text-success" /> Pass <kbd>P</kbd>
          </Button>
          <Button id="fail" variant="outline" size="sm" onClick={editFailure}>
            <X className="text-danger" /> Fail <kbd>F</kbd>
          </Button>
          <Button
            id="defer"
            variant="outline"
            size="sm"
            onClick={() => practice.record(item, { outcome: 'Defer' })}
          >
            <Clock3 className="text-secondary" /> Defer <kbd>D</kbd>
          </Button>
        </div>
      </div>
      {note !== undefined ? (
        <div>
          <label htmlFor="note" className="text-[13px] font-medium">
            Failure note (required)
          </label>
          <textarea
            id="note"
            ref={noteRef}
            rows={3}
            value={note}
            required
            onKeyDown={onKey}
            className="mt-2 block w-full resize-y rounded-md border bg-background p-2.5"
            onChange={(event) => practice.draft(id, event.target.value)}
          />
          <div className="mt-2 flex justify-end gap-1">
            <Button size="sm" variant="ghost" onClick={() => practice.draft(id, undefined)}>
              Cancel
            </Button>
            <Button size="sm" disabled={!note.trim()} onClick={saveNote}>
              Save fail <span aria-hidden>⌘↵</span>
            </Button>
          </div>
        </div>
      ) : (
        decision?.outcome === 'Fail' && (
          <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{decision.note}</p>
        )
      )}
      {current?.informed && <p className="text-xs text-secondary">Edited after reveal</p>}
      <Prediction item={item} practice={practice} />
      <div className="border-t pt-3">
        <div className="flex flex-wrap justify-between">
          <Button id="undo" size="sm" variant="ghost" disabled={!practice.canUndo} onClick={undo}>
            <Undo2 />
            Undo <kbd>U</kbd>
          </Button>
          <Reset onReset={practice.reset} />
        </div>
        <p className="mt-2 text-xs text-secondary">
          Local edits last until reload or reset. Excluded from study totals.
        </p>
        <p role="status" className="mt-2 text-xs text-link">
          {practice.message}
        </p>
      </div>
    </div>
  )
}
