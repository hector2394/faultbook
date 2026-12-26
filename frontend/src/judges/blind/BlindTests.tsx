import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { accessProblem, LocalApiError, type LocalApi } from '@/local/api'
import { modes, type State } from '@/review/local/session'
import { ModeHeader } from '../ModeHeader'
import { CostApproval } from '../paid/CostApproval'
import { dollars } from '../paid/money'
import { BlindReport } from './BlindReport'
import { SharedCases } from './SharedCases'
import { LabelInput } from './LabelInput'
import { describeLeftOut } from './leftOut'
import { StartForm, type BlindCommand } from './StartForm'

type Data = Awaited<ReturnType<LocalApi['updateBlindTest']>>
type WithoutMode<T> = T extends BlindCommand ? Omit<T, 'mode'> : never
type Reading = Extract<WithoutMode<BlindCommand>, { kind: 'start' | 'resume' }>
type Props = {
  api: LocalApi
  state: State
  active: number
  select: (id: number) => void
  busy: boolean
  setBusy: (busy: boolean) => void
  openJudges: () => void
}

function problem(error: unknown) {
  return (
    accessProblem(error) ??
    (error instanceof LocalApiError ? error.problem : undefined) ??
    'The blind test could not be updated. Reload to see what was saved.'
  )
}

// The server refuses an action when the saved test no longer matches this page.
function isOutdated(error: unknown) {
  return error instanceof LocalApiError && error.status === 409 && !accessProblem(error)
}

export function BlindTests(props: Props) {
  const options = modes(props.state)
  const mode = options.find((m) => m.id === props.active) ?? options[0]!
  return (
    <main className="page w-full space-y-6 overflow-y-auto [overflow-wrap:anywhere]">
      <ModeHeader
        title="Blind tests"
        about="Label reserved inputs, then see how often the judge was wrong"
        options={options}
        mode={mode}
        select={props.select}
        disabled={props.busy}
      />
      <Tests key={mode.id} {...props} mode={mode.id} />
    </main>
  )
}

function Tests({ api, mode, busy, setBusy, openJudges }: Props & { mode: number }) {
  const [data, setData] = useState<Data>()
  const [error, setError] = useState('')
  const [waiting, setWaiting] = useState<Reading>()
  const [stopped, setStopped] = useState(false)
  const open = data?.tests.find((test) => !test.report && !test.stale)
  const reading = open?.status === 'reading'
  useEffect(() => {
    if (stopped || (data && !reading)) return
    let live = true
    const timer = window.setTimeout(
      () =>
        api
          .updateBlindTest({ kind: 'list', mode })
          .then((next) => live && setData(next))
          .catch((reason: unknown) => {
            if (!live) return
            setError(problem(reason))
            setStopped(true)
          }),
      reading ? 500 : 0,
    )
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [api, mode, data, reading, stopped])
  async function run(...actions: WithoutMode<BlindCommand>[]) {
    setBusy(true)
    setError('')
    setStopped(false)
    try {
      for (const action of actions) {
        const next = await api.updateBlindTest({ ...action, mode })
        // A quote changes nothing else, so keep the form and what was typed in it.
        setData((now) =>
          now && action.kind === 'quote'
            ? { ...now, quote: next.quote, comparison_quote: next.comparison_quote }
            : next,
        )
      }
    } catch (reason) {
      setError(problem(reason))
      if (isOutdated(reason)) await refresh()
    } finally {
      setBusy(false)
    }
  }
  async function refresh() {
    try {
      setData(await api.updateBlindTest({ kind: 'list', mode }))
    } catch (reason) {
      setError(problem(reason))
    }
  }
  function read(action: Reading) {
    const primary = action.kind === 'resume' ? open?.judge : data?.judge
    const comparison =
      action.kind === 'resume'
        ? open?.comparison
        : data?.alternatives?.find((item) => item.id === action.compare)
    if (![primary, comparison].some((item) => item?.snapshot.settings.rule.check === 'model'))
      return run(action)
    setWaiting(action)
    return run(
      action.kind === 'resume'
        ? { kind: 'quote', test: action.test }
        : {
            kind: 'quote',
            digest: action.digest,
            ...(action.compare && { candidate: action.candidate, compare: action.compare }),
          },
    )
  }
  const warning = error && (
    <div role="alert" className="text-danger">
      <p>{error}</p>
      {stopped && (
        <Button
          onClick={() => {
            setStopped(false)
            setError('')
          }}
        >
          Retry loading blind tests
        </Button>
      )}
    </div>
  )
  if (!data) return warning || <p role="status">Opening blind tests…</p>
  const { judge, locked, tests, input } = data
  const past = tests.filter((test) => test !== open)
  const { quote, comparison_quote: secondary } = data
  const price = quote ?? secondary
  const primaryId = waiting?.kind === 'start' ? waiting.candidate : open?.judge.id
  const comparisonId = waiting?.kind === 'start' ? waiting.compare : open?.comparison?.id
  const cost = price && waiting && (
    <CostApproval
      key={price.token}
      api={api}
      quote={price}
      second={quote && secondary ? secondary : undefined}
      judges={comparisonId ? [quote ? primaryId! : comparisonId, comparisonId] : undefined}
      busy={busy}
      approve={() =>
        run({ ...waiting, approval: quote?.token, comparison_approval: secondary?.token })
      }
      cancel={() => setData({ ...data, quote: null, comparison_quote: null })}
    />
  )
  return (
    <div className="space-y-6">
      {warning}
      {open && input ? (
        <LabelInput
          key={input.position}
          input={input}
          total={open.total}
          criteria={open.judge.snapshot.criteria}
          busy={busy}
          save={(decision) => {
            const { test, position } = input
            const label = { kind: 'label', test, position, decision } as const
            if (position === open.total) void run(label, { kind: 'list' })
            else void run(label, { kind: 'open', test, position: position + 1 })
          }}
        />
      ) : open && open.status !== 'ready' ? (
        <section className="space-y-3 rounded-lg border p-5">
          <h2>
            Blind test #{open.id} ·{' '}
            {open.comparison
              ? `Judge #${open.judge.id} read ${open.read} of ${open.total} inputs`
              : `${open.read} of ${open.total} inputs read by the judge`}
          </h2>
          {open.comparison && (
            <p>
              Judge #{open.comparison.id} read {open.comparison_read} of {open.total} inputs
            </p>
          )}
          {reading ? (
            <p role="status">
              You can start labeling once {open.comparison ? 'both judges have' : 'the judge has'}{' '}
              read every input.
            </p>
          ) : (
            <>
              <p>
                {open.comparison ? 'Reading stopped early.' : 'The judge stopped early.'} The
                results so far are saved and stay hidden.
              </p>
              {open.problem && <p className="text-warning">{open.problem}</p>}
              <Button
                disabled={busy || !!cost}
                onClick={() => read({ kind: 'resume', test: open.id })}
              >
                Continue reading
              </Button>
            </>
          )}
        </section>
      ) : open ? (
        <section className="space-y-3 rounded-lg border p-5">
          <h2>
            Blind test #{open.id} · {open.completed} of {open.total} labeled
          </h2>
          <p>
            {open.comparison ? 'Both judges’' : 'The judge’s'} results are saved and stay hidden
            until the last label. Opening an input records that you have seen it.
          </p>
          <Button
            disabled={busy}
            onClick={() => run({ kind: 'open', test: open.id, position: open.completed + 1 })}
          >
            Open input {open.completed + 1}
          </Button>
        </section>
      ) : !locked ? null : !judge ? (
        <section className="space-y-3 rounded-lg border p-5">
          <h2>Freeze a judge first</h2>
          <p>A blind test needs a frozen judge that matches the current rule and evidence.</p>
          <Button onClick={openJudges}>Open Judges</Button>
        </section>
      ) : locked.available ? (
        <StartForm
          plan={api.planBlindTest}
          judge={judge}
          locked={locked}
          busy={busy || !!cost}
          alternatives={data.alternatives}
          start={read}
        />
      ) : (
        <section className="space-y-3 rounded-lg border p-5">
          <h2>No unseen reserved inputs</h2>
          <p>
            Import new inputs as <strong>Reserved test</strong>. Each needs an input ID or a full
            input that nobody has reviewed.
          </p>
          <p className="text-secondary">{describeLeftOut(locked.left_out)}</p>
          <a className="text-link underline" href="#/import">
            Import inputs
          </a>
        </section>
      )}
      {cost}
      {past.map((test) => (
        <section
          key={test.id}
          aria-label={`Blind test ${test.id}`}
          className="space-y-3 rounded-lg border p-5"
        >
          <h2>Blind test #{test.id}</h2>
          {test.stale && (
            <p className="text-warning">
              {test.report
                ? 'The rule or evidence changed after this test, so the result no longer applies.'
                : `Ended after ${test.completed} of ${test.total} labels, because the rule or evidence changed.`}
            </p>
          )}
          {test.report && (!test.comparison || test.comparison_report) && (
            <>
              {test.comparison && test.shared && (
                <SharedCases
                  first={test.judge.id}
                  second={test.comparison.id}
                  shared={test.shared}
                />
              )}
              {test.comparison && (
                <h3>
                  Judge #{test.judge.id} · Spent {dollars(test.spent ?? 0)}
                </h3>
              )}
              <BlindReport test={{ ...test, report: test.report }} />
              {test.comparison && test.comparison_report && (
                <>
                  <h3>
                    Judge #{test.comparison.id} · Spent {dollars(test.comparison_spent ?? 0)}
                  </h3>
                  <BlindReport
                    test={{ ...test, judge: test.comparison, report: test.comparison_report }}
                  />
                </>
              )}
            </>
          )}
        </section>
      ))}
    </div>
  )
}
