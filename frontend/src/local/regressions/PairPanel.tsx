import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { fieldStyle } from '../MappingFields'
import type { LocalApi, RegressionState } from '../api'
import { itemHref } from '../itemRoutes'
import { batchName } from '../compare/CompareRuns'
import { RunHelp } from '../RunHelp'
import type { Pair, Send } from './Regressions'
import { RuleForm } from './RuleForm'
import { CheckForm } from './CheckForm'

type Props = { pair: Pair; data: RegressionState; send: Send; api: LocalApi; project: string }

export function PairPanel({ pair, data, send, api, project }: Props) {
  const [editing, setEditing] = useState(false)
  const target = { pair: pair.id, revision: pair.revision }
  const options = data.batches.filter((b) => pair.batches.includes(b.id))
  const [batchId, setBatchId] = useState('')
  const preview =
    data.preview?.pair === pair.id && data.preview.batch === batchId ? data.preview : undefined
  const selected = options.find((b) => b.id === batchId)
  const exported = data.export?.id === pair.id ? data.export : undefined
  return (
    <article className="space-y-3 border-t py-4 wrap-anywhere">
      <h2>{pair.rule.rule}</h2>
      <p className="text-sm text-secondary">
        Pair {pair.id.slice(0, 8)} · Revision {pair.revision} · {pair.failure.source}
      </p>
      {pair.reasons[pair.revision] && (
        <p>
          <strong>Why it changed</strong> · {pair.reasons[pair.revision]}
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {(
          [
            ['Failure', pair.failure, pair.rule.repair],
            ['Passing contrast', pair.contrast, pair.rule.preserve],
          ] as const
        ).map(([label, anchor, expectation]) => (
          <div key={label}>
            {label} ·{' '}
            <a className="text-link underline" href={itemHref(project, anchor.key)}>
              {anchor.input_id} · {anchor.execution}
            </a>
            <p className="font-medium">{expectation}</p>
          </div>
        ))}
      </div>
      {editing ? (
        <RuleForm
          examples={data.examples}
          pair={pair}
          send={send}
          close={() => setEditing(false)}
        />
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
            Revise rule
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void send({ kind: 'export', ...target })}
          >
            Preview export
          </Button>
        </div>
      )}
      {exported && (
        <section className="space-y-2 bg-muted rounded-md p-3">
          <h3>Fields in the file</h3>
          <p>Check for sensitive details you wrote in the rule or expectations before sharing.</p>
          <pre className="whitespace-pre-wrap wrap-anywhere text-sm">
            {JSON.stringify(exported, null, 2)}
          </pre>
          <a
            className="text-link underline"
            download={'regression-' + pair.id + '.json'}
            href={
              'data:application/json;charset=utf-8,' +
              encodeURIComponent(JSON.stringify(exported, null, 2) + '\n')
            }
          >
            Download rule
          </a>
        </section>
      )}
      <RunHelp kind="pair" id={pair.id} />
      {options.length ? (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            void send({ kind: 'preview', ...target, batch: batchId })
          }}
        >
          <label className="grid gap-1 min-w-0 grow">
            Later batch
            <select
              name="batch"
              className={fieldStyle + ' min-w-0'}
              required
              value={batchId}
              onChange={(event) => setBatchId(event.target.value)}
            >
              <option value="">Choose a batch</option>
              {options.map((b) => (
                <option key={b.id} value={b.id}>
                  {batchName(b)}
                </option>
              ))}
            </select>
          </label>
          <Button>Open check</Button>
        </form>
      ) : (
        <p>
          <a className="text-link underline" href="#/import">
            Import a later batch
          </a>{' '}
          from this source with the same input IDs and new execution IDs.
        </p>
      )}
      {preview && selected && !editing && (
        <CheckForm
          key={preview.token}
          api={api}
          project={project}
          preview={preview}
          pair={pair}
          send={send}
          name={batchName(selected)}
        />
      )}
      {pair.checks.length > 0 && (
        <section className="space-y-2">
          <h3>Checks</h3>
          {pair.checks.map((check, index) => (
            <div key={index} className="border-l-2 pl-3">
              <p>
                <strong>{check.result}</strong> · {check.current ? 'Current' : 'Historical'} ·
                Revision {check.revision} ·{' '}
                {options.find((b) => b.id === check.batch)?.filename || check.batch.slice(0, 8)}
              </p>
              <a className="text-link underline" href={itemHref(project, check.failure)}>
                Repair · {check.repair}
              </a>
              {' / '}
              <a className="text-link underline" href={itemHref(project, check.contrast)}>
                Preserve · {check.preserve}
              </a>
            </div>
          ))}
        </section>
      )}
      {!!pair.previous.length && (
        <details>
          <summary className="cursor-pointer">Previous rules</summary>
          {pair.previous.map((v, i) => (
            <div key={i} className="mt-2 border-l-2 pl-3">
              <p>
                Revision {i + 1} · {v.rule} · {v.repair} · {v.preserve}
              </p>
              {pair.reasons[i + 1] && <p>Why it changed · {pair.reasons[i + 1]}</p>}
            </div>
          ))}
        </details>
      )}
    </article>
  )
}
