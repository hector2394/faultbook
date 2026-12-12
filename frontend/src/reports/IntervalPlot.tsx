import type { Interval, PointOnly } from '@/model'

export function intervalText({ lower, upper }: Interval) {
  return `${lower}%–${upper}%`
}

export function IntervalPlot({
  interval,
  limit,
  max = 100,
}: {
  interval: Interval | PointOnly
  limit?: number
  max?: number
}) {
  const x = (n: number) => `${(n / max) * 100}%`
  const { lower, upper, rate } = interval
  const description =
    lower === undefined
      ? 'interval unavailable'
      : '95% confidence interval ' + intervalText(interval)
  return (
    <svg
      width="100%"
      height="32"
      className="overflow-visible text-link"
      role="img"
      aria-label={`${rate}%, ${description}${limit === undefined ? '' : ', preset limit ' + limit + '%'}`}
    >
      <line x2="100%" y1="16" y2="16" stroke="var(--border)" strokeWidth="2" />
      {limit !== undefined && (
        <line
          x1={x(limit)}
          x2={x(limit)}
          y1="1"
          y2="31"
          stroke="var(--secondary)"
          strokeDasharray="3 2"
          strokeWidth="1.5"
        />
      )}
      {lower !== undefined && (
        <g stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <line x1={x(lower)} x2={x(upper)} y1="16" y2="16" strokeWidth="3" />
          {[lower, upper].map((end) => (
            <line key={end} x1={x(end)} x2={x(end)} y1="11" y2="21" />
          ))}
        </g>
      )}
      <circle
        cx={x(rate)}
        cy="16"
        r="5.5"
        fill="currentColor"
        stroke="var(--background)"
        strokeWidth="1.5"
      />
    </svg>
  )
}
