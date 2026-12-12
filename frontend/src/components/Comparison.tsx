import { Bot, Check, UserRound, X } from 'lucide-react'
import type { Example, Outcome, Report } from '@/model'

export function Verdict({ verdict }: { verdict: Outcome }) {
  const pass = verdict === 'Pass'
  return (
    <span className={pass ? 'badge good' : 'badge bad'}>
      {pass ? <Check /> : <X />}
      {verdict}
    </span>
  )
}

export function Comparison({ example, report }: { example: Example; report: Report }) {
  const { review } = example
  if (!review) return null
  const judge = report.check ?? example.prediction
  return (
    <>
      <div>
        <h3 className="flex items-center gap-2">
          <UserRound className="size-4 text-secondary" />
          {report.check ? 'Human outcome' : 'Human review'} <Verdict verdict={review.verdict} />
        </h3>
        <p className="mt-2 text-body">{review.note}</p>
      </div>
      <div>
        <h3 className="flex items-center gap-2">
          <Bot className="size-[18px] text-secondary" />
          {report.check ? 'Tool check' : 'Judge'} <Verdict verdict={judge.verdict} />
        </h3>
        <p className="mt-2 text-body">{judge.reason}</p>
      </div>
    </>
  )
}
