import { Button } from '@/components/ui/button'
import type { ImageReview } from '../api'

type Props = {
  state: ImageReview
  item: ImageReview['items'][number]
  disabled: boolean
  reveal: () => void
}

export function DetectionResults({ state, item, disabled, reveal }: Props) {
  const { report, batch } = state
  const rule = batch.rule!
  const check = item.assessment
  return (
    <section className="grid gap-3 border-t pt-4" aria-label="Missed-object check">
      <h2>{report ? 'Batch results' : 'Compare with the check'}</h2>
      <p className="text-sm text-secondary">
        {rule.name} · Confidence ≥ {rule.confidence} · IoU ≥ {rule.min_iou}
        <br />
        {rule.version}
      </p>
      {!report ? (
        <>
          <p>Decide or defer each eligible image. Revealing the result locks these decisions.</p>
          <Button disabled={!state.ready || disabled} onClick={reveal}>
            Lock labels and reveal
          </Button>
        </>
      ) : (
        <>
          {check && (
            <p className="rounded-md border bg-background p-3">
              <strong>
                {check.status === 'pass'
                  ? 'No missed objects'
                  : check.status === 'fail'
                    ? 'Missed object'
                    : 'Excluded'}
              </strong>
              {' · '}
              {check.reason}
              {!!check.extra?.length && <> Extra predictions · {check.extra.length}</>}
            </p>
          )}
          <dl className="space-y-3">
            <Rate label="Images with a missed object" rate={report.missed_images} />
            <Rate label="Your failures the check missed" rate={report.misses} />
            <Rate label="Your passes the check flagged" rate={report.false_alarms} />
          </dl>
          <p className="text-sm text-body">
            Excluded · {report.missing} missing evidence, {report.no_reference} without references,{' '}
            {report.unsupported} unclear or unsupported, {report.deferred} deferred.
          </p>
          <p className="text-sm text-body">
            Extra predictions · {report.extra_boxes}. These do not count as misses.
          </p>
          <p className="text-sm text-secondary">
            Counts describe this batch only.{' '}
            {batch.split === 'test' && 'Test results are aggregate only.'}
          </p>
        </>
      )}
    </section>
  )
}

function Rate({ label, rate }: { label: string; rate: { count: number; total: number } }) {
  return (
    <div className="flex justify-between gap-3">
      <dt>{label}</dt>
      <dd className="shrink-0 font-medium tabular-nums">
        {rate.total ? rate.count + ' of ' + rate.total : 'No cases'}
      </dd>
    </div>
  )
}
