import type { components, paths } from './openapi'

type Schemas = components['schemas']

export type Json = string | number | boolean | null | Json[] | { [key: string]: Json }
export type Mapping = Schemas['MappingChoices']
export type ImportStart = Schemas['StartImport']
export type MappingRequest = Schemas['MapImport']
export type MappingSubmission =
  paths['/api/imports/{key}/mapping']['post']['requestBody']['content']['application/json']
export type SavedMapping = Schemas['SavedMapping']
export type Summary = Schemas['Summary']
export type ItemSearch = Schemas['ItemSearch']
export type ItemPage = Schemas['ItemPage']
export type RegressionCommand =
  paths['/api/regressions']['post']['requestBody']['content']['application/json']
export type RegressionState = Schemas['RegressionState']
export type VerdictRequest =
  paths['/api/external-verdicts']['post']['requestBody']['content']['application/json']
export type Verdicts = Schemas['ExternalVerdicts']
export type SavedBatch = Schemas['SavedBatch']
export type Compare = Schemas['Compare']
export type Pair = Schemas['Pair']
export type Execution = Schemas['DevelopmentItem']
export type EvidenceHistory = Schemas['EvidenceHistory']
export type HistoricalEvidence = Schemas['HistoricalEvidence']
export type EvidenceReview = Schemas['EvidenceReview']
export type EvidenceValue = Schemas['EvidenceValue']
export type EvidenceSource = Schemas['EvidenceSource']
export type ReviewSubmission =
  paths['/api/items/{key}/review']['post']['requestBody']['content']['application/json']
export type ImageReview = Schemas['ImageReview']
export type ImageChange =
  paths['/api/images/{batch}']['post']['requestBody']['content']['application/json']

type Receipt = Schemas['Receipt']
export type ImportSplit = Receipt['split']

export function isReserved(split: ImportSplit) {
  return split !== 'development'
}

export type MappingReuseUnavailable = NonNullable<Receipt['mapping_reuse_unavailable']>
type CheckResult = {
  status: 'needs_mapping' | 'ready' | 'rejected'
  rows: number
  errors: Record<string, number>
  issues?: Receipt['issues']
  savedMapping: SavedMapping | null
}

export type ImportStatus = {
  id: string
  format: 'otlp' | 'jsonl' | null
  split: ImportSplit
  rowSummary?: Receipt['row_summary']
} & (
  | { status: Exclude<Receipt['status'], CheckResult['status'] | 'complete'> }
  | CheckResult
  | {
      status: 'complete'
      rows?: number
      summary: Summary
      mappingReuseUnavailable: MappingReuseUnavailable | null
    }
)

function readReceipt(receipt: Receipt): ImportStatus {
  const { id, status, rows, errors, summary } = receipt
  const batch = {
    id,
    format: receipt.format ?? null,
    split: receipt.split,
    rowSummary:
      !isReserved(receipt.split) &&
      !summary?.restricted &&
      receipt.format === 'jsonl' &&
      (status === 'ready' || status === 'complete')
        ? receipt.row_summary
        : null,
  }
  if (status === 'complete') {
    if (!summary) throw new Error('Completed import has no receipt.')
    return {
      ...batch,
      status,
      rows,
      summary,
      mappingReuseUnavailable: isReserved(batch.split)
        ? null
        : (receipt.mapping_reuse_unavailable ?? null),
    }
  }
  if (status === 'ready' || status === 'rejected' || status === 'needs_mapping') {
    return {
      ...batch,
      status,
      rows,
      errors: errors ?? {},
      issues: isReserved(batch.split) ? [] : receipt.issues,
      savedMapping:
        status === 'needs_mapping' && !isReserved(batch.split)
          ? (receipt.saved_mapping ?? null)
          : null,
    }
  }
  return { ...batch, status }
}

const readTimeout = 15_000
const inspectionTimeout = 60_000
const importTimeout = 600_000

const projectChangedNotice = 'This local project changed. Reload the page before continuing.'
export const projectBusyNotice = 'Another save is still running. Wait a moment, then try again.'
export const accessNotice = 'Open the private access link printed when Faultbook starts.'

export class LocalApiError extends Error {
  constructor(
    readonly status: number,
    readonly problem?: string,
  ) {
    super('Local request failed')
  }
}

function importPath(id: string) {
  return '/imports/' + encodeURIComponent(id)
}

function itemPath(id: string) {
  return '/items/' + encodeURIComponent(id)
}

export function accessProblem(failure: unknown) {
  if (!(failure instanceof LocalApiError)) return
  if (failure.status === 401) return accessNotice
  if (failure.problem === 'project_changed') return projectChangedNotice
  if (failure.problem === 'project_busy') return projectBusyNotice
}

type LocalRequest = (path: string, init?: RequestInit) => Promise<Response>

async function requestApi(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch('/api' + path, {
    ...init,
    cache: 'no-store',
    redirect: 'error',
    signal: init?.signal ?? AbortSignal.timeout(readTimeout),
  })
  if (!response.ok) {
    const problem: Schemas['ProblemResponse'] | undefined =
      [409, 413, 503].includes(response.status) &&
      response.headers.get('Content-Type')?.startsWith('application/json')
        ? await response.json()
        : undefined
    throw new LocalApiError(response.status, problem?.detail)
  }
  return response
}

function readOptions(signal?: AbortSignal, timeout = readTimeout) {
  const deadline = AbortSignal.timeout(timeout)
  return { signal: signal ? AbortSignal.any([signal, deadline]) : deadline }
}

function itemReads(request: LocalRequest) {
  async function listItems(signal?: AbortSignal): Promise<Schemas['Items']> {
    return (await request('/items', readOptions(signal))).json()
  }

  async function getItem(id: string, signal?: AbortSignal): Promise<Execution> {
    const response = await request(itemPath(id), readOptions(signal))
    return response.json()
  }

  return { listItems, getItem }
}

export function createReadOnlyApi() {
  const request: LocalRequest = (path, init) => requestApi(path, { ...init, credentials: 'omit' })
  async function getReport(signal?: AbortSignal): Promise<Schemas['BlindTest']> {
    return (await request('/report', readOptions(signal))).json()
  }
  return { ...itemReads(request), getReport }
}

export function createLocalApi(project: string, token: string) {
  function request(path: string, init?: RequestInit) {
    const headers = new Headers(init?.headers)
    headers.set('X-Faultbook-Local', '1')
    headers.set('X-Faultbook-Project', project)
    headers.set('X-Faultbook-Access', token)
    return requestApi(path, { ...init, headers })
  }

  async function postJson<T>(path: string, payload: unknown): Promise<T> {
    const response = await request(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    return response.json()
  }

  async function listBatches(): Promise<SavedBatch[]> {
    return (await request('/batches')).json()
  }

  async function imageBatches(signal?: AbortSignal): Promise<Schemas['ImageBatch'][]> {
    return (await request('/images', readOptions(signal))).json()
  }

  async function importImages(kind: 'generated' | 'detection', body: FormData): Promise<ImageReview> {
    const response = await request('/images/' + kind, {
      method: 'POST',
      body,
      signal: AbortSignal.timeout(importTimeout),
    })
    return response.json()
  }

  async function imageReview(batch: string, signal?: AbortSignal): Promise<ImageReview> {
    return (await request('/images/' + encodeURIComponent(batch), readOptions(signal))).json()
  }

  async function originalImage(batch: string, id: string, signal?: AbortSignal) {
    const path = '/images/' + encodeURIComponent(batch) + '/' + encodeURIComponent(id) + '/file'
    return (await request(path, readOptions(signal, inspectionTimeout))).blob()
  }

  async function searchItems(query: ItemSearch, signal?: AbortSignal): Promise<ItemPage> {
    const response = await request('/items/search', {
      ...readOptions(signal),
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(query),
    })
    return response.json()
  }

  async function startImport(payload: ImportStart): Promise<ImportStatus> {
    const response = await request('/imports', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    return readReceipt(await response.json())
  }

  async function uploadFile(id: string, file: File): Promise<ImportStatus> {
    const response = await request(importPath(id) + '/file', {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/octet-stream',
        'X-Filename': encodeURIComponent(file.name),
      },
      body: file,
      signal: AbortSignal.timeout(importTimeout),
    })
    return readReceipt(await response.json())
  }

  async function validateMapping(id: string, payload: MappingSubmission): Promise<ImportStatus> {
    const response = await request(importPath(id) + '/mapping', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(importTimeout),
    })
    return readReceipt(await response.json())
  }

  async function confirmImport(id: string): Promise<ImportStatus> {
    const response = await request(importPath(id) + '/confirm', {
      method: 'POST',
      signal: AbortSignal.timeout(importTimeout),
    })
    return readReceipt(await response.json())
  }

  async function getImport(id: string): Promise<ImportStatus> {
    const response = await request(importPath(id))
    return readReceipt(await response.json())
  }

  async function cancelImport(id: string): Promise<void> {
    await request(importPath(id), { method: 'DELETE' })
  }

  async function getEvidenceHistory(id: string, signal?: AbortSignal): Promise<EvidenceHistory> {
    return (await request(itemPath(id) + '/history', readOptions(signal))).json()
  }

  async function getHistoricalEvidence(
    id: string,
    entry: string,
    signal?: AbortSignal,
  ): Promise<HistoricalEvidence> {
    const response = await request(
      itemPath(id) + '/history/' + encodeURIComponent(entry),
      readOptions(signal),
    )
    const result: HistoricalEvidence = await response.json()
    if (result.entry.id !== entry) throw new LocalApiError(404)
    return result
  }

  async function getEvidenceReview(id: string, signal?: AbortSignal): Promise<EvidenceReview> {
    const response = await request(itemPath(id) + '/review', readOptions(signal))
    const result: EvidenceReview = await response.json()
    if (result.run.item !== id) throw new LocalApiError(404)
    return result
  }

  async function saveEvidenceReview(id: string, decision: ReviewSubmission): Promise<void> {
    await request(itemPath(id) + '/review', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(decision),
    })
  }

  async function updateReview(
    action: paths['/api/review']['post']['requestBody']['content']['application/json'],
    signal?: AbortSignal,
  ): Promise<Schemas['ReviewState']> {
    const response = await request('/review', {
      ...readOptions(signal),
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(action),
    })
    return response.json()
  }

  async function updateJudge(
    action: paths['/api/judges']['post']['requestBody']['content']['application/json'],
    signal?: AbortSignal,
  ): Promise<Schemas['JudgeState']> {
    const response = await request('/judges', {
      ...readOptions(signal, action.kind === 'inspect' ? inspectionTimeout : readTimeout),
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(action),
    })
    return response.json()
  }

  async function updateBlindTest(
    action: paths['/api/blind-tests']['post']['requestBody']['content']['application/json'],
    signal?: AbortSignal,
  ): Promise<Schemas['BlindTests']> {
    const response = await request('/blind-tests', {
      ...readOptions(signal, action.kind === 'list' ? inspectionTimeout : readTimeout),
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(action),
    })
    return response.json()
  }

  async function updateBudget(
    action: paths['/api/budget']['post']['requestBody']['content']['application/json'],
    signal?: AbortSignal,
  ): Promise<Schemas['BudgetState']> {
    const response = await request('/budget', {
      ...readOptions(signal),
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(action),
    })
    return response.json()
  }

  return {
    imageBatches,
    importImages,
    imageReview,
    originalImage,
    labelImage: (batch: string, change: ImageChange) =>
      postJson<ImageReview>('/images/' + encodeURIComponent(batch), change),
    regressions: (action: RegressionCommand) => postJson<RegressionState>('/regressions', action),
    externalVerdicts: (action: VerdictRequest) => postJson<Verdicts>('/external-verdicts', action),
    listBatches,
    compare: (spec: Compare) => postJson<Schemas['Comparison']>('/compare', spec),
    inspect: (spec: Schemas['InspectPair']) =>
      postJson<Schemas['Difference']>('/compare/evidence', spec),
    updateBudget,
    planBlindTest: (limits: Schemas['PlanningLimits']) =>
      postJson<Schemas['SamplePlan']>('/blind-tests/plan', limits),
    updateBlindTest,
    updateJudge,
    updateReview,
    searchItems,
    startImport,
    uploadFile,
    validateMapping,
    confirmImport,
    getImport,
    cancelImport,
    ...itemReads(request),
    getEvidenceHistory,
    getHistoricalEvidence,
    getEvidenceReview,
    saveEvidenceReview,
  }
}

export type LocalApi = ReturnType<typeof createLocalApi>

export type ItemReadApi = ReturnType<typeof itemReads>
export type DemoApi = ReturnType<typeof createReadOnlyApi>
export type WorkspaceConnection =
  | { mode: 'local'; api: LocalApi; project: string }
  | { mode: 'read-only'; api: DemoApi; project: string }
