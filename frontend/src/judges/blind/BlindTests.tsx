import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { focusPanel, keepFocusVisible } from '@/components/utils'
import { accessProblem, LocalApiError, type LocalApi } from '@/local/api'
import { modes, type State } from '@/review/local/session'
import { ModeHeader } from '../ModeHeader'
import { judgeProblem, outcomeUnknown, useStatusCheck } from '../useStatusCheck'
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
const progress = {
  list: 'Opening blind tests…',
  quote: 'Checking cost…',
  start: 'Starting blind test…',
  resume: 'Resuming blind test…',
  open: 'Opening input…',
  label: 'Saving label…',
}

type Props = {
  api: LocalApi
  state: State
  active: number
  select: (id: number) => void
  busy: boolean
  setPending: (label: string) => void
  openJudges: () => void
}

// The server refuses an action when the saved test no longer matches this page.
function isOutdated(error: unknown) {
  return error instanceof LocalApiError && error.status === 409 && !accessProblem(error)
}

export function BlindTests(props: Props) {
  const options = modes(props.state)
  const mode = options.find((m) => m.id === props.active) ?? options[0]!
  return (
    <main
      ref={keepFocusVisible}
      className="page w-full space-y-6 overflow-y-auto [overflow-wrap:anywhere]"
    >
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

function Tests({ api, mode, busy, setPending, openJudges }: Props & { mode: number }) {
  const [data, setData] = useState<Data>()
  const [error, setError] = useState('')
  const [waiting, setWaiting] = useState<Reading>()
  const [finished, setFinished] = useState<number>()
  const [labelSaved, setLabelSaved] = useState(false)
  const [stopped, setStopped] = useState(false)
  const [unconfirmedStart, setUnconfirmedStart] = useState(false)
  const open = data?.tests.find((test) => !test.report && !test.stale)
  const reading = open?.status === 'reading'
  const refreshing = !!data && finished !== undefined && !open && !data.locked
  const schedule = useStatusCheck()
  useEffect(() => {
    if (stopped || (data && !reading && !refreshing && !unconfirmedStart)) return
    async function read(signal: AbortSignal) {
      try {
        const next = await api.updateBlindTest({ kind: 'list', mode }, signal)
        if (signal.aborted) return
        setData(next)
        setUnconfirmedStart(false)
      } catch (reason) {
        if (signal.aborted) return
        const message = judgeProblem(
          reason,
          reading
            ? 'Could not check blind test progress. You can retry without starting a new test.'
            : 'Could not load blind tests. Check that the local server is running.',
        )
        setError(refreshing ? 'Label saved. ' + message : message)
        setStopped(true)
      }
    }
    return schedule(
      read,
      open,
      !open?.comparison && open?.judge.snapshot.settings.rule.check !== 'model',
    )
  }, [api, mode, data, open, reading, refreshing, stopped, unconfirmedStart, schedule])
  function dismissCost() {
    setData((now) => now && { ...now, quote: null, comparison_quote: null })
  }
  async function run(action: WithoutMode<BlindCommand>) {
    setPending(progress[action.kind])
    setError('')
    setStopped(false)
    let saved: Data | undefined
    try {
      const next = await api.updateBlindTest({ ...action, mode })
      if (action.kind === 'label') {
        const { test, position } = action
        if (position === open?.total) {
          // The save already returned the report. Refresh unused inputs in the background.
          setData(next)
          setFinished(test)
        } else {
          // Keep the input still while loading. Never offer to save an accepted label again.
          saved = next
          setLabelSaved(true)
          setPending('Label saved. Opening next input…')
          setData(await api.updateBlindTest({ kind: 'open', mode, test, position: position + 1 }))
        }
      } else {
        // A quote changes nothing else, so keep the form and what was typed in it.
        setData((now) =>
          now && action.kind === 'quote'
            ? { ...now, quote: next.quote, comparison_quote: next.comparison_quote }
            : next,
        )
      }
    } catch (reason) {
      if (saved) {
        setData(saved)
        setError('Label saved. ' + judgeProblem(reason, 'Could not open the next input.'))
        if (isOutdated(reason)) await refresh()
        return
      }
      const starting = action.kind === 'start' || action.kind === 'resume'
      if (outcomeUnknown(reason) && (starting || action.kind === 'label')) {
        if (action.kind === 'start') {
          // Keep the plan mounted until we know whether the server received it.
          dismissCost()
          setUnconfirmedStart(true)
        } else {
          setData(undefined)
        }
        setStopped(true)
        setError(
          starting
            ? 'Blind test status unknown. Check progress before trying again.'
            : 'Could not confirm the label. Check progress before continuing.',
        )
        return
      }
      if (starting) dismissCost()
      setError(
        judgeProblem(reason, 'The blind test could not be updated. Reload to see what was saved.'),
      )
      if (isOutdated(reason)) await refresh()
    } finally {
      setLabelSaved(false)
      setPending('')
    }
  }
  async function refresh() {
    try {
      setData(await api.updateBlindTest({ kind: 'list', mode }))
    } catch (reason) {
      setError(judgeProblem(reason, 'Could not refresh blind tests. Reload to see what was saved.'))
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
    <div ref={focusPanel} tabIndex={-1} role="alert" className="scroll-mt-2 text-danger">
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
      setPending={setPending}
      approve={() =>
        run({ ...waiting, approval: quote?.token, comparison_approval: secondary?.token })
      }
      cancel={dismissCost}
    />
  )
  return (
    <div className="space-y-6">
      {warning}
      {!warning && unconfirmedStart && <p role="status">Checking whether the test started…</p>}
      {open && input ? (
        <LabelInput
          key={input.position}
          input={input}
          total={open.total}
          criteria={open.judge.snapshot.criteria}
          busy={busy}
          saved={labelSaved}
          save={(decision) =>
            run({ kind: 'label', test: input.test, position: input.position, decision })
          }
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
        <div hidden={unconfirmedStart}>
          <StartForm
            plan={api.planBlindTest}
            judge={judge}
            locked={locked}
            busy={busy || !!cost || unconfirmedStart}
            alternatives={data.alternatives}
            start={read}
          />
        </div>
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
          ref={finished === test.id ? focusPanel : undefined}
          tabIndex={-1}
          aria-label={`Blind test ${test.id}`}
          className="scroll-mt-2 space-y-3 rounded-lg border p-5"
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
