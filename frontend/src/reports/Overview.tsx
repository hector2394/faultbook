import { ArrowRight, Check, Circle, LockKeyhole } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/components/utils'
import { href } from '@/layout/navigation'
import type { Report, Sample } from '@/model'
import { IntervalPlot, intervalText } from './IntervalPlot'

function ModeRows({ sample, report }: { sample: Sample; report: Report }) {
  return (
    <section>
      <div className="section-title">
        <h2>Failure modes</h2>
        <span className="text-[13px] text-secondary">
          {sample.rateSize} random inputs, all verdicts valid
        </span>
      </div>
      <div className="panel divide-y">
        <div className="mode-row bg-muted text-xs font-medium text-secondary" aria-hidden>
          <span>Failure mode</span>
          <div className="flex justify-between font-mono text-[11px]">
            {[0, 25, 50, 75, 100].map((value) => (
              <span key={value}>{value}%</span>
            ))}
          </div>
          <span>Raw flags</span>
          <span>Raw rate</span>
        </div>
        {sample.reports.map((mode) => {
          const selected = mode.id === report.id
          const { raw, flagged } = mode.population
          return (
            <a
              key={mode.id}
              href={href('overview', mode.id)}
              aria-current={selected ? 'true' : undefined}
              className={cn(
                'mode-row text-[13px] hover:bg-hover',
                selected && 'bg-accent text-link',
              )}
            >
              <span className="flex items-center gap-2 text-sm font-medium">
                {selected ? (
                  <Check className="size-4" />
                ) : (
                  <Circle className="size-3.5 text-secondary" />
                )}
                {mode.name}
              </span>
              <span className="h-1.5 rounded-full bg-track" aria-hidden>
                <span className="block h-full rounded-full bg-plot" style={{ width: raw + '%' }} />
              </span>
              <span className="font-mono">
                <span className="sr-only">Raw flags </span>
                {flagged} / {sample.rateSize}
              </span>
              <span className="font-mono font-medium">
                <span className="sr-only">Raw rate </span>
                {raw}%
              </span>
            </a>
          )
        })}
      </div>
    </section>
  )
}

function Evidence({ report, sample }: { report: Report; sample: Sample }) {
  const { human, fresh, withheld } = report.population
  const { valid, requested, missing, failed } = report.validation
  return (
    <section>
      <div className="section-title">
        <h2>{report.name}</h2>
        <Button asChild size="sm">
          <a href={href('judges', report.id)}>
            Judge report <ArrowRight />
          </a>
        </Button>
      </div>
      <div className="panel divide-y">
        <div className="flex flex-wrap items-center gap-2 px-5 py-4 text-[13px] text-secondary">
          <LockKeyhole className="size-4" />
          Locked validation · {valid} / {requested} valid · {missing} missing · {failed} failed
        </div>
        <div className="evidence-row">
          <div>
            <h3>Human only</h3>
            <p>Random sample of {sample.humanSize} independent inputs</p>
          </div>
          <div className="grid min-w-0 items-center gap-x-6 sm:grid-cols-[1fr_auto]">
            <IntervalPlot interval={human} />
            <span className="font-mono text-[13px]">
              {human.rate}% ({human.count} / {sample.humanSize})
            </span>
            <p className="sm:col-span-2">
              95% Wilson interval {intervalText(human)}, {human.width} percentage points wide
            </p>
          </div>
        </div>
        <div className="evidence-row">
          <div>
            <h3>Correction withheld</h3>
            <p>
              Adjusted precision cannot be compared at this budget of {sample.humanSize} labels.
            </p>
          </div>
          <p>{withheld}</p>
        </div>
        <div className="evidence-row">
          <div>
            <h3>Fresh batch</h3>
            <p>Separate, fully reviewed batch</p>
          </div>
          <span className="font-mono text-[13px]">
            {fresh.rate}% ({fresh.count} / {sample.freshSize}) observed
          </span>
        </div>
      </div>
    </section>
  )
}

export function Overview({ sample, report }: { sample: Sample; report: Report }) {
  return (
    <div className="page space-y-7">
      <div>
        <h1>Overview</h1>
        <p className="mt-1.5 text-secondary">
          {sample.population}. Development and practice runs are excluded.
        </p>
      </div>
      <ModeRows sample={sample} report={report} />
      <Evidence sample={sample} report={report} />
    </div>
  )
}
