import { useState } from 'react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import {
  evidenceVersions,
  selectedVersion,
  type EvidenceChoice,
  type Item,
  type Resolution,
} from '@/ingest/display'

type Option = { value: string; label: string; choice: EvidenceChoice }
type Props = { item: Item; resolve: (id: string, decision: Resolution) => void }

function optionsFor(item: Item): Option[] {
  if (item.batchHistory)
    return item.batchHistory.versions
      .map(({ batch }) => batch)
      .sort()
      .map((batch) => ({ value: batch, label: batch, choice: { kind: 'batch', batch } }))
  return evidenceVersions(item).flatMap(({ projection }) =>
    projection
      ? [
          {
            value: String(projection.version),
            label: projection.batch + ' · v' + projection.version,
            choice: { kind: 'mapping' as const, version: projection.version },
          },
        ]
      : [],
  )
}

function DecisionForm({
  options,
  previous,
  record,
}: {
  options: Option[]
  previous?: { value: string; reason: string }
  record: (decision: Resolution) => void
}) {
  const [value, choose] = useState(previous?.value ?? '')
  const [reason, explain] = useState(previous?.reason ?? '')
  const choice = options.find((option) => option.value === value)?.choice
  const valid = choice && !!reason.trim()

  return (
    <form
      className="mt-5 space-y-4 text-[13px]"
      onSubmit={(event) => {
        event.preventDefault()
        if (valid) record({ choice, reason: reason.trim() })
      }}
    >
      <label className="block font-medium">
        Use evidence from
        <select
          className="ingest-select mt-1.5 w-full"
          value={value}
          onChange={(event) => choose(event.target.value)}
          required
        >
          <option value="">Choose a source…</option>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      <label className="block font-medium">
        Reason
        <textarea
          required
          rows={3}
          className="mt-1.5 block w-full resize-y rounded-md border bg-panel p-2.5 font-normal"
          placeholder="Why does this evidence fit the run?"
          value={reason}
          onChange={(event) => explain(event.target.value)}
        />
      </label>
      <div className="flex flex-wrap justify-end gap-2">
        <DialogClose asChild>
          <Button type="button" variant="ghost" size="sm">
            Cancel
          </Button>
        </DialogClose>
        <Button type="submit" size="sm" disabled={!valid}>
          Record decision
        </Button>
      </div>
    </form>
  )
}

export function ConflictDecision({ item, resolve }: Props) {
  const [open, setOpen] = useState(false)
  const options = optionsFor(item)
  const { resolution } = item
  const choice = resolution?.choice
  const value = choice?.kind === 'mapping' ? String(choice.version) : choice?.batch
  const selected = options.find(
    (option) => option.value === value && option.choice.kind === choice?.kind,
  )
  const resolved = selectedVersion(item)
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-3 text-[13px]">
      {resolution && selected ? (
        <div className="min-w-0 flex-1 basis-48 space-y-1" role="status">
          {resolution.needsReview && (
            <p className="font-medium text-warning">New evidence needs review.</p>
          )}
          <p className="font-medium">
            {resolved ? 'Selected evidence' : 'Previous choice'} · {selected.label}
          </p>
          <p className="whitespace-pre-wrap text-body">{resolution.reason}</p>
        </div>
      ) : (
        <span className="text-secondary">All versions remain available.</span>
      )}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogTrigger asChild>
          <Button size="sm" variant={resolved ? 'outline' : 'soft'}>
            {resolved ? 'Edit decision' : 'Resolve conflict'}
          </Button>
        </DialogTrigger>
        <DialogContent>
          <DialogTitle className="pr-6 text-lg font-semibold">Resolve conflict</DialogTitle>
          <DialogDescription className="mt-2 text-[13px] text-secondary">
            Choose evidence for this execution and give a fictional reason. This simulation keeps
            the decision in this tab until reload.
          </DialogDescription>
          <DecisionForm
            options={options}
            previous={
              resolved && selected && resolution
                ? { value: selected.value, reason: resolution.reason }
                : undefined
            }
            record={(decision) => {
              resolve(item.trace.id, decision)
              setOpen(false)
            }}
          />
        </DialogContent>
      </Dialog>
    </div>
  )
}
