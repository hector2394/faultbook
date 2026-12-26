import { useCallback, useState } from 'react'
import { Button } from '@/components/ui/button'
import type { Execution, LocalApi, RegressionState } from '../api'
import { fieldStyle } from '../MappingFields'
import { itemHref } from '../itemRoutes'
import { TraceEvidence } from '../TraceEvidence'
import { useLocalRead } from '../useLocalRead'
import type { Pair, Send } from './Regressions'

type Preview = NonNullable<RegressionState['preview']>
type Attempt = Preview['failure'][number]
type Props = {
  api: LocalApi
  project: string
  preview: Preview
  pair: Pair
  send: Send
  name: string
}
type Decision = Pair['checks'][number]['repair']

function AttemptChoice({
  items,
  title,
  choose,
}: {
  items: Attempt[]
  title: string
  choose: (key: string) => void
}) {
  if (!items.length) return <p className="text-warning">No new attempt for the {title}.</p>
  if (items.length === 1) return null
  return (
    <label className="grid gap-1">
      Choose the {title} attempt
      <select
        required
        className={fieldStyle + ' min-w-0'}
        defaultValue=""
        onChange={(event) => choose(event.target.value)}
      >
        <option value="">Choose one</option>
        {items.map((i) => (
          <option key={i.key} value={i.key}>
            {i.execution} · {i.state}
          </option>
        ))}
      </select>
    </label>
  )
}

function DecisionField({
  item,
  project,
  attempt,
  field,
  expected,
}: Pick<Props, 'project'> & {
  item: Execution
  attempt: Attempt
  field: 'repair' | 'preserve'
  expected: string
}) {
  return (
    <fieldset className="min-w-0 space-y-2 border-t pt-2">
      <legend className="font-medium">{expected}</legend>
      <p>
        <a className="text-link underline" href={itemHref(project, item.id)}>
          {attempt.execution}
        </a>{' '}
        · {attempt.state}
      </p>
      <p>{item.input}</p>
      {item.outcome.text != null && (
        <p className="bg-muted whitespace-pre-wrap rounded-md p-3">{item.outcome.text}</p>
      )}
      {item.trace && <TraceEvidence trace={item.trace} />}
      <label className="grid gap-1">
        {field === 'repair' ? 'Repair decision' : 'Preserve decision'}
        <select className={fieldStyle} name={field} required defaultValue="">
          <option value="">Choose a decision</option>
          {attempt.state === 'response' && <option>Pass</option>}
          {(attempt.state === 'response' || attempt.state === 'error') && <option>Fail</option>}
          <option>Defer</option>
        </select>
      </label>
    </fieldset>
  )
}

function Decisions({
  api,
  project,
  pair,
  failure,
  contrast,
}: Pick<Props, 'api' | 'project' | 'pair'> & {
  failure: Attempt
  contrast: Attempt
}) {
  const result = useLocalRead(
    useCallback(
      () => Promise.all([api.getItem(failure.key), api.getItem(contrast.key)]),
      [api, failure.key, contrast.key],
    ),
  )
  if (!result) return <p role="status">Opening evidence…</p>
  if (result.kind !== 'ready')
    return (
      <p role="alert">
        {(result.kind === 'error' && result.message) || 'Evidence unavailable. Reopen this batch.'}
      </p>
    )
  const [first, second] = result.value
  return (
    <>
      <DecisionField
        item={first}
        project={project}
        attempt={failure}
        field="repair"
        expected={pair.rule.repair}
      />
      <DecisionField
        item={second}
        project={project}
        attempt={contrast}
        field="preserve"
        expected={pair.rule.preserve}
      />
      <Button>Save both decisions</Button>
    </>
  )
}

export function CheckForm({ api, project, preview, pair, send, name }: Props) {
  const [a, chooseA] = useState(preview.failure.length === 1 ? preview.failure[0]?.key : '')
  const [b, chooseB] = useState(preview.contrast.length === 1 ? preview.contrast[0]?.key : '')
  const failure = preview.failure.find((i) => i.key === a)
  const contrast = preview.contrast.find((i) => i.key === b)
  return (
    <form
      className="space-y-3 border rounded-lg p-4"
      onSubmit={(event) => {
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        const repair = form.get('repair') as Decision | null
        const preserve = form.get('preserve') as Decision | null
        if (!repair || !preserve || !failure || !contrast) return
        const { pair, revision, batch, token } = preview
        void send({
          kind: 'record',
          pair,
          revision,
          batch,
          token,
          failure: failure.key,
          contrast: contrast.key,
          repair,
          preserve,
        })
      }}
    >
      <h3>
        Check revision {pair.revision} on {name}
      </h3>
      <AttemptChoice items={preview.failure} title="failure" choose={chooseA} />
      <AttemptChoice items={preview.contrast} title="contrast" choose={chooseB} />
      {failure && contrast && (
        <Decisions
          key={failure.key + contrast.key}
          api={api}
          project={project}
          pair={pair}
          failure={failure}
          contrast={contrast}
        />
      )}
    </form>
  )
}
