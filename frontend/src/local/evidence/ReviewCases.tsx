import type { EvidenceReview } from '../api'
import { itemHref, versionHref } from '../itemRoutes'
import { EvidenceText } from './EvidenceText'
import { DecisionForm, type CaseProps, type Option } from './ReviewForm'

type EvidenceOption = EvidenceReview['conflicts'][number]['options'][number]

function sourceOptions(
  project: string,
  choices: EvidenceOption[],
  action: 'choose_field' | 'choose_input',
): Option[] {
  return choices.map((choice, index) => ({
    action,
    choice: choice.id,
    label: 'Alternative ' + (index + 1),
    evidence: (
      <>
        <EvidenceText value={choice.value} />
        {choice.sources.length ? (
          <ul className="space-y-1">
            {choice.sources.map((entry) => (
              <li key={entry.id} className="[overflow-wrap:anywhere]">
                <a
                  className="text-link underline"
                  href={versionHref(project, choice.item, entry.id)}
                >
                  Open source version
                </a>
                <span className="text-secondary"> · {entry.filename ?? entry.source}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-secondary">No source version link is available.</p>
        )}
      </>
    ),
  }))
}

type ReviewRun = EvidenceReview['run']

function RunComparison({
  project,
  run,
  label,
}: {
  project: string
  run: ReviewRun
  label: string
}) {
  return (
    <section aria-label={label} className="min-w-0 space-y-3 rounded-md border p-3">
      <h3>{label}</h3>
      <dl className="space-y-2 [overflow-wrap:anywhere]">
        <div>
          <dt className="text-secondary">Source</dt>
          <dd>{run.source}</dd>
        </div>
        <div>
          <dt className="text-secondary">Producer ID</dt>
          <dd>{run.execution_id ?? 'Not recorded'}</dd>
        </div>
        <div>
          <dt className="text-secondary">Input</dt>
          <dd>{run.input ? <EvidenceText value={run.input} /> : 'No input available'}</dd>
        </div>
        <div>
          <dt className="text-secondary">Recorded outcome</dt>
          <dd>{run.outcome ? <EvidenceText value={run.outcome} /> : 'No outcome available'}</dd>
        </div>
      </dl>
      <a className="text-link underline" href={itemHref(project, run.item)}>
        Open execution
      </a>
    </section>
  )
}

export function ReviewCases({
  project,
  review,
  ...controls
}: CaseProps & { project: string; review: EvidenceReview }) {
  return (
    <>
      {review.conflicts.map(({ label, step_id, options }, index) => (
        <DecisionForm
          key={index}
          label={label + ' conflict' + (step_id ? ' · Span ' + step_id : '')}
          options={sourceOptions(project, options, 'choose_field')}
          {...controls}
        />
      ))}
      {review.matches.map(({ id, other }, index) => (
        <DecisionForm
          key={id}
          label={'Possible execution match' + (review.matches.length > 1 ? ' ' + (index + 1) : '')}
          options={[
            { choice: id, action: 'replay', label: 'Same execution (replay)' },
            { choice: id, action: 'separate', label: 'Separate executions' },
          ]}
          {...controls}
        >
          <p className="text-secondary">This decision keeps both original records.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <RunComparison project={project} run={review.run} label="This execution" />
            <RunComparison project={project} run={other} label="Possible match" />
          </div>
        </DecisionForm>
      ))}
      {review.input && (
        <DecisionForm
          label="Changed input under a stable ID"
          options={sourceOptions(project, review.input.options, 'choose_input')}
          {...controls}
        >
          <p className="text-secondary">
            Choose the observed input for this ID. This does not combine the executions.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            {review.input.runs.map((run, index) => (
              <RunComparison
                key={run.item}
                project={project}
                run={run}
                label={'Inspected execution ' + (index + 1)}
              />
            ))}
          </div>
        </DecisionForm>
      )}
    </>
  )
}
