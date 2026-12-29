import type { components } from '@/local/openapi'
import type { ErrorRate } from '@/model'
import { Validation } from '@/reports/Validation'
import { describeLeftOut } from './leftOut'

type Types = components['schemas']
type Test = Types['BlindTest'] & { report: Types['BlindReport'] }

const conclusions = {
  meets: 'Meets limit',
  exceeds: 'Exceeds limit',
  inconclusive: 'Inconclusive',
} as const

function percent(value: number) {
  return Number((value * 100).toFixed(2))
}

function fraction({ count, total }: Types['Proportion']) {
  return total ? `${count} / ${total}` : 'no examples'
}

function errorRate(
  name: ErrorRate['name'],
  { rate: { count, total }, interval, decision }: Types['Assessment'],
  limit: number,
): ErrorRate[] {
  if (!total) return []
  const row = { name, count, total, limit: percent(limit), rate: percent(count / total) }
  if (!interval) return [{ ...row, conclusion: 'Inconclusive' }]
  return [
    {
      ...row,
      lower: percent(interval.low),
      upper: percent(interval.high),
      conclusion: conclusions[decision],
    },
  ]
}

export function BlindReport({ test }: { test: Test }) {
  const { report, plan, judge } = test
  const { counts, human } = report
  const { criteria, settings } = judge.snapshot
  return (
    <div className="space-y-4">
      {report.limitation && <p className="font-medium text-warning">{report.limitation}</p>}
      <Validation
        validation={{
          requested: counts.requested,
          valid: counts.valid,
          missing: counts.missing,
          failed: counts.errors,
          deferred: counts.deferred,
          rates: [
            ...errorRate('Misses', report.misses, plan.miss_limit),
            ...errorRate('False alarms', report.false_alarms, plan.false_alarm_limit),
          ],
          exclusions: describeLeftOut(test.left_out) || 'No reserved input was left out.',
        }}
      />
      <ul className="list-disc space-y-1 pl-5">
        <li>Misses · {report.miss_guidance}</li>
        <li>False alarms · {report.alarm_guidance}</li>
      </ul>
      <dl className="grid gap-3 sm:grid-cols-2">
        <div>
          <dt className="text-secondary">Judge</dt>
          <dd>
            #{judge.id} · Rubric v{criteria.rubric} · {describeRule(settings.rule)}
          </dd>
        </div>
        <div>
          <dt className="text-secondary">Population</dt>
          <dd>{plan.population}</dd>
        </div>
        <div>
          <dt className="text-secondary">Sampling</dt>
          <dd>{plan.sampling}</dd>
        </div>
        <div>
          <dt className="text-secondary">Failures found by people</dt>
          <dd>
            {human
              ? fraction(human.rate) +
                (human.interval
                  ? ` · 95% interval ${percent(human.interval.low)}% to ${percent(human.interval.high)}%`
                  : ' · These inputs only')
              : 'Unknown, because some inputs were deferred'}
          </dd>
        </div>
      </dl>
      <details>
        <summary className="cursor-pointer font-medium">Compare with constant answers</summary>
        <p className="text-secondary">
          A useful judge beats checks that ignore the evidence on the same inputs.
        </p>
        <ul>
          {report.comparators.map((row) => (
            <li key={row.name}>
              {row.name} · Misses {fraction(row.misses)} · False alarms {fraction(row.false_alarms)}
            </li>
          ))}
        </ul>
      </details>
    </div>
  )
}

export function describeRule(rule: Types['Settings']['rule']) {
  if (rule.check === 'contains') return `Requires “${rule.text}”`
  if (rule.check === 'length') return `At most ${rule.maximum} characters`
  if (rule.check === 'model')
    return rule.target ? `Judged by ${rule.target.name} · ${rule.model}` : `Judged by ${rule.model}`
  if (rule.check === 'numbers') return 'Numbers match the tool results'
  if (rule.check === 'measurement') return 'Measurement matches the tool result'
  if (rule.check === 'reply') return 'Run ends with a reply'
  return `At most ${rule.allowed} tool errors`
}
