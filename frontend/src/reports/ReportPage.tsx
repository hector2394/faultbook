import { ArrowRight, BookOpen, Bot, GitFork, Info, Route } from 'lucide-react'
import { Comparison } from '@/components/Comparison'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { href, reviewLink } from '@/layout/navigation'
import type { Example, Report } from '@/model'
import { TracePreview } from './TracePreview'
import { Validation } from './Validation'

function Rubric({ report }: { report: Report }) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm">
          <BookOpen /> Rubric {report.rubric.version}
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogTitle>Rubric {report.rubric.version}</DialogTitle>
        <DialogDescription className="mb-4 mt-1 text-secondary">{report.name}</DialogDescription>
        <p>{report.rubric.rule}</p>
      </DialogContent>
    </Dialog>
  )
}

function Disagreement({ report, example }: { report: Report; example: Example }) {
  const { trace } = example
  return (
    <section>
      <div className="section-title">
        <div className="flex flex-wrap items-center gap-2.5">
          <h2>{report.check ? 'Development example' : 'Development disagreement'}</h2>
          {!report.check && (
            <span className="badge bad">
              <GitFork className="rotate-90" />
              False pass
            </span>
          )}
        </div>
        <span className="flex items-center gap-1.5 font-mono text-xs text-secondary">
          <Route className="size-3.5" />
          {trace.id}
        </span>
      </div>
      <div className="panel">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
          <p className="text-[15px] font-medium">{trace.question}</p>
          <Button asChild>
            <a href={reviewLink(example, report)}>
              Review trace <ArrowRight />
            </a>
          </Button>
        </div>
        <TracePreview trace={trace} />
        <div className="comparison grid divide-y text-sm sm:grid-cols-2 sm:divide-x sm:divide-y-0">
          <Comparison example={example} report={report} />
        </div>
      </div>
    </section>
  )
}

export function ReportPage({ report, example }: { report: Report; example: Example }) {
  return (
    <div className="page space-y-7">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>{report.name}</h1>
          <p className="mt-1.5 flex items-center gap-2 text-[13px] text-secondary">
            <Bot className="size-[17px]" />
            {report.judge}
          </p>
        </div>
        <Rubric report={report} />
      </div>
      <Disagreement report={report} example={example} />
      <Validation validation={report.validation} />
      <section className="flex items-start gap-3">
        <Info className="mt-0.5 size-[18px] shrink-0 text-secondary" />
        <div className="space-y-1">
          <h3>Correction withheld</h3>
          <p className="max-w-[80ch] text-[13px] text-secondary">{report.population.withheld}</p>
          <a
            className="text-link inline-block py-1 text-[13px] font-medium hover:underline"
            href={href('overview', report.id)}
          >
            View rates in Overview
          </a>
        </div>
      </section>
    </div>
  )
}
