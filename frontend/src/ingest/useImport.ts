import { useEffect, useRef, useState } from 'react'
import { countActivity } from '@/layout/activity'
import type { ImportRequest, IngestAdapter, Selection, Validation, Workspace } from './display'

type Unavailable = { kind: 'unavailable' }
type Success = Extract<Validation, { kind: 'ready' | 'aggregate' }>
type Stage =
  | Validation
  | Unavailable
  | { kind: 'choose' | 'mapping' | 'checking' }
  | { kind: 'complete'; result: Success }

function readPreview(adapter: IngestAdapter, choice: Selection, workspace: Workspace) {
  const example = adapter.examples.find((entry) => entry.id === choice.example)
  if (!example || !adapter.sources.includes(choice.source)) return
  try {
    return { example, preview: adapter.preview(choice, workspace) }
  } catch {
    // Unexpected diagnostics can contain source data. Show a blocking state instead.
    return undefined
  }
}

export async function checkImport(
  adapter: IngestAdapter,
  choice: Selection,
  workspace: Workspace,
  request: ImportRequest,
  signal: AbortSignal,
): Promise<Validation | Unavailable | undefined> {
  try {
    const result = await adapter.validate(choice, workspace, request, signal)
    if (!signal.aborted) return result
  } catch {
    // Adapter exceptions may include private input. Only typed failures are safe to display.
    if (!signal.aborted) return { kind: 'unavailable' }
  }
}

export function useImport(
  adapter: IngestAdapter,
  workspace: Workspace,
  apply: (next: Workspace) => void,
) {
  const [choice, setChoice] = useState<Selection>({
    example: adapter.examples[0]?.id ?? '',
    source: adapter.sources[0] ?? '',
    role: 'development',
  })
  const [request, setRequest] = useState<ImportRequest>({})
  const [stage, setStage] = useState<Stage>({ kind: 'choose' })
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  const plan = readPreview(adapter, choice, workspace)

  async function validate(next: ImportRequest) {
    const job = new AbortController()
    controller.current = job
    setRequest(next)
    setStage({ kind: 'checking' })
    const result = await checkImport(adapter, choice, workspace, next, job.signal)
    if (result) setStage(result)
  }

  function back() {
    if (request.mapping && stage.kind !== 'mapping') {
      setRequest({ ...request, decisions: undefined })
      setStage({ kind: 'mapping' })
    } else {
      setRequest({})
      setStage({ kind: 'choose' })
    }
  }

  function next() {
    if (stage.kind === 'ready' || stage.kind === 'aggregate') {
      let nextWorkspace: Workspace
      try {
        nextWorkspace = adapter.confirm(choice, workspace, stage)
      } catch {
        // Never expose adapter diagnostics or replace the current list on failure.
        setStage({ kind: 'unavailable' })
        return
      }
      apply(nextWorkspace)
      countActivity('demo', 'imports')
      setStage({ kind: 'complete', result: stage })
    } else if (stage.kind === 'choose' && plan?.preview.kind === 'map') {
      setRequest({ mapping: plan.preview.mapping })
      setStage({ kind: 'mapping' })
    } else if (stage.kind === 'failed' && stage.correction) {
      void validate({ ...request, corrected: true })
    } else {
      void validate(request)
    }
  }

  return {
    stage,
    plan,
    choice,
    setChoice,
    request,
    setRequest,
    next,
    back,
    cancel: () => controller.current?.abort(),
  }
}
