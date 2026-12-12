import { useEffect, useRef } from 'react'
import { ArrowRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { itemsPath } from '@/layout/navigation'
import { ChooseExample } from './ChooseExample'
import type { IngestAdapter, Workspace } from './display'
import { FieldPicker } from './FieldPicker'
import { ImportStatus } from './ImportStatus'
import { MatchReview } from './MatchReview'
import { useImport } from './useImport'

type Props = {
  adapter: IngestAdapter
  workspace: Workspace
  apply: (next: Workspace) => void
}

const headings = {
  choose: 'Import examples',
  mapping: 'Map fields',
  checking: 'Validating full file',
  failed: 'Validation failed',
  matches: 'Review possible matches',
  ready: 'Validation complete',
  aggregate: 'Validation complete',
  complete: 'Import summary',
  unavailable: 'Import unavailable',
}

function nextLabel({ stage, plan }: ReturnType<typeof useImport>) {
  switch (stage.kind) {
    case 'ready':
      return 'Simulate import'
    case 'aggregate':
      return 'Finish simulation'
    case 'failed':
      return stage.correction ? 'Retry corrected example' : 'Retry validation'
    case 'matches':
      return 'Review import'
    case 'choose':
      if (plan?.preview.kind === 'map') return 'Map fields'
  }
  return 'Validate full file'
}

export function ImportWizard({ adapter, workspace, apply }: Props) {
  const flow = useImport(adapter, workspace, apply)
  const { stage, plan, choice, request, setRequest } = flow
  const heading = useRef<HTMLHeadingElement>(null)
  const title = plan ? headings[stage.kind] : headings.unavailable

  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
  }, [title])

  if (!plan || stage.kind === 'unavailable') {
    return (
      <div className="page space-y-4">
        <h1 tabIndex={-1} ref={heading}>
          {title}
        </h1>
        <p role="alert">The simulation could not continue. No items changed.</p>
        <Button asChild>
          <a href={itemsPath}>Back to items</a>
        </Button>
      </div>
    )
  }
  const { preview, example } = plan
  const needsConfirmation =
    stage.kind === 'mapping' &&
    preview.kind === 'map' &&
    (!request.confirmed || (preview.fields.some((field) => field.added) && !request.reviewed))
  const needsDecision =
    stage.kind === 'matches' && stage.matches.some(({ id }) => !request.decisions?.[id])

  return (
    <div className="page max-w-[1080px] space-y-6">
      <div>
        <div className="flex flex-wrap items-center gap-3">
          <h1 tabIndex={-1} ref={heading} className="outline-none">
            {title}
          </h1>
          <span className="badge bg-accent text-link">Simulation</span>
        </div>
        <p className="mt-2 text-[13px] text-secondary">
          Synthetic data only. Nothing is uploaded or saved. Reloading clears this tab’s imports.
        </p>
      </div>
      {stage.kind !== 'choose' && (
        <p className="flex flex-wrap gap-x-4 gap-y-1 border-y py-3 text-[13px] text-body">
          <strong className="font-medium">{example.name}</strong> <span>{example.reader}</span>
          <span>Source · {choice.source}</span>
          <span className="capitalize">{choice.role}</span>
          <span>{preview.count} executions</span>
        </p>
      )}
      {stage.kind === 'choose' && (
        <ChooseExample
          adapter={adapter}
          choice={choice}
          change={flow.setChoice}
          preview={preview}
        />
      )}
      {stage.kind === 'mapping' && preview.kind === 'map' && (
        <FieldPicker preview={preview} request={request} update={setRequest} />
      )}
      {stage.kind === 'matches' && (
        <MatchReview
          matches={stage.matches}
          decisions={request.decisions}
          change={(decisions) => setRequest({ ...request, decisions })}
        />
      )}
      {stage.kind === 'checking' && <ImportStatus />}
      {(stage.kind === 'ready' || stage.kind === 'aggregate' || stage.kind === 'failed') && (
        <ImportStatus result={stage} />
      )}
      {stage.kind === 'complete' && <ImportStatus result={stage.result} complete />}
      <div className="flex flex-wrap items-center justify-end gap-3 border-t pt-4">
        {stage.kind === 'complete' ? (
          <Button asChild>
            <a href={itemsPath}>
              View items <ArrowRight />
            </a>
          </Button>
        ) : (
          <>
            <Button asChild variant="ghost" className="mr-auto">
              <a href={itemsPath} onClick={flow.cancel}>
                Cancel
              </a>
            </Button>
            {stage.kind !== 'checking' && (
              <>
                {stage.kind !== 'choose' && (
                  <Button variant="outline" onClick={flow.back}>
                    {stage.kind === 'failed' && request.mapping ? 'Edit mapping' : 'Back'}
                  </Button>
                )}
                <Button onClick={flow.next} disabled={needsConfirmation || needsDecision}>
                  {nextLabel(flow)} <ArrowRight />
                </Button>
              </>
            )}
          </>
        )}
      </div>
    </div>
  )
}
