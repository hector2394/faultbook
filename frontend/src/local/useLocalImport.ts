import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { countActivity } from '@/layout/activity'
import {
  LocalApiError,
  accessProblem,
  type ImportStart,
  type ImportStatus,
  type LocalApi,
  type MappingSubmission,
} from './api'
import { readImportSession, rememberImportSession } from './importSession'

const statusUnavailable =
  'The previous import status is unavailable. Check Items before starting a new import.'

function isInFlight(job?: ImportStatus) {
  return (
    job?.status === 'receiving' ||
    job?.status === 'validating_mapping' ||
    job?.status === 'committing'
  )
}

function problem(failure: unknown, fallback: string) {
  return (
    accessProblem(failure) ??
    (failure instanceof LocalApiError && failure.status === 413
      ? 'The file or import settings exceed the local size limit.'
      : fallback)
  )
}

function isMissing(failure: unknown) {
  return failure instanceof LocalApiError && failure.status === 404
}

function isStaleMapping(failure: unknown) {
  return failure instanceof LocalApiError && failure.problem === 'saved_mapping_stale'
}

export function useLocalImport(api: LocalApi, project: string) {
  const [restoreId] = useState(() => readImportSession(project))
  const [jobId, setJobId] = useState(restoreId)
  const [job, setJob] = useState<ImportStatus>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(restoreId ? 'Checking the previous import…' : '')
  const [unknown, setUnknown] = useState(false)
  const [missingReceipt, setMissingReceipt] = useState(false)
  const [mappedJob, setMappedJob] = useState<string>()
  const [mustRestage, setMustRestage] = useState(false)
  const draftGeneration = useRef(0)
  const canConfirm =
    !mustRestage &&
    job?.status === 'ready' &&
    (job.format === 'otlp' || (job.format === 'jsonl' && mappedJob === job.id))
  const checking = unknown || isInFlight(job) || job?.status === 'unconfirmed'

  useLayoutEffect(() => {
    return () => {
      draftGeneration.current += 1
    }
  }, [])

  useEffect(() => {
    if (!restoreId) return
    let current = true
    void api
      .getImport(restoreId)
      .then(
        (receipt) => {
          if (current) setJob(receipt)
        },
        (failure: unknown) => {
          if (!current) return
          setUnknown(true)
          setMissingReceipt(isMissing(failure))
          setError(problem(failure, statusUnavailable))
        },
      )
      .finally(() => {
        if (current) setBusy('')
      })
    return () => {
      current = false
    }
  }, [api, restoreId])

  useEffect(() => {
    if (!job || busy || unknown || mustRestage) return
    const hasDetails =
      (job.status === 'needs_mapping' || job.status === 'rejected') &&
      (job.savedMapping || job.issues?.length)
    if (!isInFlight(job) && !hasDetails && !job.rowSummary?.examples.length) return
    let current = true
    const timer = window.setTimeout(() => {
      void api.getImport(job.id).then(
        (receipt) => {
          if (current) setJob(receipt)
        },
        (failure: unknown) => {
          if (!current) return
          if (hasDetails) setJob({ ...job, savedMapping: null, issues: [] })
          setUnknown(true)
          setMissingReceipt(isMissing(failure))
          setError(problem(failure, statusUnavailable))
        },
      )
    }, 1_500)
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [api, busy, job, mustRestage, unknown])

  async function run(label: string, operation: (isCurrent: () => boolean) => Promise<void>) {
    const generation = draftGeneration.current
    const isCurrent = () => draftGeneration.current === generation
    setBusy(label)
    setError('')
    try {
      await operation(isCurrent)
    } finally {
      if (isCurrent()) setBusy('')
    }
  }

  async function reconcile(id: string, fallback: string, isCurrent?: () => boolean) {
    const active = isCurrent ?? (() => true)
    try {
      const receipt = await api.getImport(id)
      if (!active()) return
      setJob(receipt)
      setUnknown(false)
      setMissingReceipt(false)
      if (receipt.status === 'expired' || receipt.status === 'interrupted') setError('')
    } catch (failure) {
      if (!active()) return
      setUnknown(true)
      setMissingReceipt(isMissing(failure))
      setError(problem(failure, isMissing(failure) ? statusUnavailable : fallback))
    }
  }

  async function recognize(file: File, payload: ImportStart) {
    const ownGeneration = ++draftGeneration.current
    const isCurrent = () => draftGeneration.current === ownGeneration
    setBusy('Checking the file format…')
    setError('')
    let id: string | undefined
    try {
      const staged = await api.startImport(payload)
      if (!isCurrent()) return
      id = staged.id
      rememberImportSession(project, id)
      setJobId(id)
      setJob(staged)
      const uploaded = await api.uploadFile(id, file)
      if (isCurrent()) setJob(uploaded)
    } catch (failure) {
      if (!isCurrent()) return
      setError(problem(failure, 'Could not check the file. Check the file and try again.'))
      if (id)
        await reconcile(
          id,
          'The upload status is unknown. Check import status before retrying.',
          isCurrent,
        )
    } finally {
      if (isCurrent()) setBusy('')
    }
  }

  function requireFreshUpload() {
    setMustRestage(true)
    setMappedJob(undefined)
    setError(
      'The source mapping changed while this import was pending. Cancel this import and choose the file again.',
    )
  }

  async function map(id: string, payload: MappingSubmission) {
    if (mustRestage) return
    setMappedJob(undefined)
    await run('Checking the full file…', async (isCurrent) => {
      try {
        const receipt = await api.validateMapping(id, payload)
        if (!isCurrent()) return
        if (receipt.status === 'ready' && receipt.id === id) setMappedJob(id)
        setJob(receipt)
      } catch (failure) {
        if (!isCurrent()) return
        if (isStaleMapping(failure)) {
          requireFreshUpload()
          return
        }
        setError(
          problem(
            failure,
            'Could not validate this mapping. Check the selected response and field mapping.',
          ),
        )
        await reconcile(
          id,
          'Validation could not be confirmed. Check import status before retrying.',
          isCurrent,
        )
      }
    })
  }

  async function confirm(id: string) {
    if (!canConfirm || checking || busy || job?.id !== id) return
    await run('Saving the import…', async (isCurrent) => {
      try {
        const receipt = await api.confirmImport(id)
        if (receipt.status === 'complete') countActivity('local', 'imports')
        if (!isCurrent()) return
        setJob(receipt)
      } catch (failure) {
        if (!isCurrent()) return
        if (isStaleMapping(failure)) {
          requireFreshUpload()
          return
        }
        await reconcile(
          id,
          'Saving could not be confirmed. Check import status before retrying.',
          isCurrent,
        )
      }
    })
  }

  async function checkStatus(id: string) {
    await run('Checking import status…', (isCurrent) =>
      reconcile(id, statusUnavailable, isCurrent),
    )
  }

  async function cancel(id: string) {
    await run('Cancelling the import…', async (isCurrent) => {
      try {
        await api.cancelImport(id)
        if (!isCurrent()) return
        reset()
      } catch (failure) {
        if (!isCurrent()) return
        setError(
          problem(
            failure,
            'Cancellation could not be confirmed. Check import status before retrying.',
          ),
        )
        setUnknown(true)
      }
    })
  }

  function reset() {
    draftGeneration.current += 1
    rememberImportSession(project)
    setBusy('')
    setJobId(undefined)
    setJob(undefined)
    setUnknown(false)
    setMissingReceipt(false)
    setMappedJob(undefined)
    setMustRestage(false)
    setError('')
  }

  return {
    jobId,
    restored: !!restoreId && restoreId === jobId,
    job: job?.rowSummary && (unknown || mustRestage) ? { ...job, rowSummary: null } : job,
    error,
    busy,
    checking,
    canConfirm,
    mustRestage,
    missingReceipt,
    recognize,
    map,
    confirm,
    checkStatus,
    cancel,
    reset,
  }
}
