import { ChevronDown, LockKeyhole } from 'lucide-react'
import type { Report } from '@/model'
import { RateTable } from './RateTable'

function Breakdown({ validation }: { validation: Report['validation'] }) {
  return (
    <details className="group border-t">
      <summary className="flex items-center justify-between gap-2 rounded-b-lg px-5 py-3 text-[13px] font-medium text-secondary hover:bg-muted">
        Verdict breakdown <ChevronDown className="size-4 group-open:rotate-180" />
      </summary>
      <div className="grid gap-5 border-t px-5 py-4 text-[13px] md:grid-cols-2">
        <table className="matrix w-full text-left" aria-label="Confusion matrix">
          <thead>
            <tr>
              <th>Paired verdicts</th>
              <th>Judge fail</th>
              <th>Judge pass</th>
            </tr>
          </thead>
          <tbody>
            {validation.rates.map((rate) => {
              const misses = rate.name === 'Misses'
              return (
                <tr key={rate.name}>
                  <th scope="row">Human {misses ? 'fail' : 'pass'}</th>
                  <td>{misses ? rate.total - rate.count : rate.count}</td>
                  <td>{misses ? rate.count : rate.total - rate.count}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
        <div className="space-y-2 text-body">
          <p>
            {validation.exclusions} Humans deferred {validation.deferred}.
          </p>
          <p>
            A miss is a human failure the judge passed. A false alarm is a human pass it flagged.
          </p>
          <p>
            Each range is an exact two-sided 95% confidence interval. The dashed marker shows the
            limit set before testing.
          </p>
        </div>
      </div>
    </details>
  )
}

export function Validation({ validation }: { validation: Report['validation'] }) {
  return (
    <section>
      <div className="section-title">
        <h2 className="flex items-center gap-2">
          Locked validation <LockKeyhole className="size-4 text-secondary" />
        </h2>
        <p className="flex flex-wrap gap-x-3 text-[13px] text-secondary">
          <span>
            <b className="font-medium text-body">
              {validation.valid} / {validation.requested}
            </b>{' '}
            valid verdicts
          </span>
          <span>{validation.missing} missing</span>
          <span>{validation.failed} failed</span>
        </p>
      </div>
      {validation.valid !== validation.requested || validation.deferred > 0 ? (
        <p className="mb-3 text-[13px] text-secondary">
          Rates use paired verdicts only. Incomplete validation prevents a reliable interval or
          decision.
        </p>
      ) : null}
      <div className="panel">
        <RateTable rates={validation.rates} />
        <Breakdown validation={validation} />
      </div>
    </section>
  )
}
