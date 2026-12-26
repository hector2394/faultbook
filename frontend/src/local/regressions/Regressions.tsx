import { useCallback, useState } from 'react'
import { Button } from '@/components/ui/button'
import {
  accessProblem,
  LocalApiError,
  type LocalApi,
  type RegressionCommand,
  type RegressionState,
} from '../api'
import { useLocalRead } from '../useLocalRead'
import { PairPanel } from './PairPanel'
import { RuleForm } from './RuleForm'

export type Pair = RegressionState['pairs'][number]
export type Send = (command: RegressionCommand) => Promise<boolean>
type Props = { api: LocalApi; project: string }

export function Regressions({ api, project }: Props) {
  const response = useLocalRead(useCallback(() => api.regressions({ kind: 'list' }), [api]))
  if (!response) return <p role="status">Loading regression pairs…</p>
  if (response.kind !== 'ready')
    return (
      <p role="alert">
        {(response.kind === 'error' && response.message) || 'Could not load regression pairs.'}
      </p>
    )
  return <Collection api={api} project={project} initial={response.value} />
}

function Collection({ api, project, initial }: Props & { initial: RegressionState }) {
  const [data, setData] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [creating, setCreating] = useState(false)
  const send: Send = async (command) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const updated = await api.regressions(command)
      setData(updated)
      setCreating(false)
      if (command.kind === 'record') setNotice('Saved both decisions.')
      if (command.kind === 'create') setNotice('Saved the pair. Check it on a later batch.')
      if (command.kind === 'revise') setNotice('Rule revised. Review both outcomes again.')
      return true
    } catch (reason) {
      const detail = reason instanceof LocalApiError && reason.status === 409 && reason.problem
      setError(
        accessProblem(reason) ||
          detail ||
          'Could not update the collection. Reload and check your entries.',
      )
      return false
    } finally {
      setBusy(false)
    }
  }
  const eligible = data.examples.some(
    (a) =>
      a.outcome === 'Fail' &&
      data.examples.some(
        (b) => b.outcome === 'Pass' && a.source === b.source && a.input_id !== b.input_id,
      ),
  )
  return (
    <div className="space-y-4">
      <h1>Regression pairs</h1>
      <p className="text-secondary">
        Pair a reviewed failure with a similar passing input. Check that the next run fixes the
        failure and keeps the passing behavior. These hand-picked cases cannot estimate a failure
        rate.
      </p>
      {error && (
        <p role="alert" className="text-danger">
          {error}{' '}
          <button className="underline" onClick={() => void send({ kind: 'list' })}>
            Reload pairs
          </button>
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      <fieldset disabled={busy} className="min-w-0 space-y-5">
        <legend className="sr-only">Local regression collection</legend>
        {!eligible ? (
          <p>
            In{' '}
            <a href="#/review" className="text-link underline">
              Review
            </a>
            , label a failure and a pass from the same source. Each needs a distinct input ID, an
            execution ID and resolved evidence.
          </p>
        ) : creating ? (
          <RuleForm examples={data.examples} send={send} close={() => setCreating(false)} />
        ) : (
          <Button onClick={() => setCreating(true)}>New pair</Button>
        )}
        {data.pairs.map((pair) => (
          <PairPanel
            key={pair.id + '-' + pair.revision}
            api={api}
            project={project}
            pair={pair}
            data={data}
            send={send}
          />
        ))}
      </fieldset>
    </div>
  )
}
