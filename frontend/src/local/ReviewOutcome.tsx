import { Bot, UserRound } from 'lucide-react'
import type { Execution } from './api'
import { LongText } from './evidence/LongText'

type Field = NonNullable<Execution['review']>['question']

function ReviewValue({
  label,
  value,
  original,
}: {
  label: 'Question' | 'Final answer'
  value: Field
  original?: string | null
}) {
  const question = label === 'Question'
  const name = label.toLowerCase()
  const messages = {
    missing: `No ${name} was recorded.`,
    ambiguous: `The evidence does not identify a single ${name}.`,
    conflicting: `Resolve the evidence conflict to check the ${name}.`,
    unavailable: `The ${name} is unavailable.`,
    error: 'The run ended in an error.',
  }
  return (
    <section
      aria-label={question ? 'Input' : 'Actual response'}
      className="space-y-2 p-3 sm:p-4 [&_pre]:max-h-64 [&_pre]:font-sans [&_pre]:text-[15px] [&_pre]:leading-6"
    >
      <h2 className="flex items-center gap-2">
        {question ? (
          <UserRound aria-hidden="true" className="size-4" />
        ) : (
          <Bot aria-hidden="true" className="size-5 text-link" />
        )}
        {label}
      </h2>
      {typeof value === 'string' ? (
        <p className="text-secondary">{messages[value]}</p>
      ) : (
        <>
          {value.kind !== 'string' && <span className="badge capitalize">{value.kind}</span>}
          <LongText text={value.truncated && original ? original : value.text} />
          {value.truncated && (
            <p className="text-sm text-secondary">
              {original
                ? 'Scroll to read the full text.'
                : `Only the start of the ${name} is shown.`}
            </p>
          )}
        </>
      )}
    </section>
  )
}

export function ReviewOutcome({ item }: { item: Execution }) {
  const { review, outcome } = item
  return (
    <div className="divide-y rounded-lg border bg-panel">
      <ReviewValue
        label="Question"
        value={review?.question ?? 'unavailable'}
        original={item.input_kind === 'string' ? item.input : null}
      />
      <ReviewValue
        label="Final answer"
        value={review?.answer ?? 'unavailable'}
        original={outcome.state === 'response' && outcome.kind === 'string' ? outcome.text : null}
      />
      {review?.retry && (
        <p className="px-3 py-2 text-sm text-body sm:px-4">
          <strong className="font-medium text-warning">A tool call failed.</strong> {review.retry}
        </p>
      )}
    </div>
  )
}
