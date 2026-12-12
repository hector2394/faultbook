import { CheckCircle2, ChevronDown, CircleAlert, CircleDashed, LockKeyhole } from 'lucide-react'
import { flexRender, getCoreRowModel, useReactTable, type ColumnDef } from '@tanstack/react-table'
import type { ErrorRate, Report } from '@/model'
import { IntervalPlot, intervalText } from './IntervalPlot'

const axisDivisions = 5
const compactMaximum = 50
const fullMaximum = 100
const ticks = Array.from({ length: axisDivisions + 1 }, (_, index) => index / axisDivisions)

function Conclusion({ result }: { result: ErrorRate['conclusion'] }) {
  if (result === 'Meets limit')
    return (
      <span className="badge good">
        <CheckCircle2 />
        {result}
      </span>
    )
  if (result === 'Exceeds limit')
    return (
      <span className="badge bad">
        <CircleAlert />
        {result}
      </span>
    )
  return (
    <span className="badge warn">
      <CircleDashed />
      {result}
    </span>
  )
}

function columns(max: number): ColumnDef<ErrorRate>[] {
  const scale = (
    <div className="relative h-4 font-mono text-[11px] font-normal text-secondary" aria-hidden>
      {ticks.map((tick) => (
        <span
          className="absolute -translate-x-1/2"
          style={{ left: tick * fullMaximum + '%' }}
          key={tick}
        >
          {max * tick}%
        </span>
      ))}
    </div>
  )
  return [
    {
      accessorKey: 'name',
      header: 'Error type',
      cell: ({ row }) => <span className="font-medium">{row.original.name}</span>,
    },
    {
      id: 'count',
      header: 'Count',
      cell: ({ row: { original: rate } }) => (
        <span className="font-mono">
          {rate.count} / {rate.total}
        </span>
      ),
    },
    {
      accessorKey: 'rate',
      header: 'Rate',
      cell: ({ row }) => <strong className="font-mono font-medium">{row.original.rate}%</strong>,
    },
    {
      id: 'plot',
      header: () => scale,
      cell: ({ row }) => (
        <>
          <div className="min-[800px]:hidden">{scale}</div>
          <IntervalPlot interval={row.original} max={max} limit={row.original.limit} />
        </>
      ),
    },
    {
      id: 'interval',
      header: '95% interval',
      cell: ({ row }) => (
        <span className="font-mono">
          {row.original.lower === undefined ? 'Unavailable' : intervalText(row.original)}
        </span>
      ),
    },
    {
      accessorKey: 'limit',
      header: 'Preset limit',
      cell: ({ row }) => <span className="font-mono">{row.original.limit}%</span>,
    },
    {
      accessorKey: 'conclusion',
      header: 'Result',
      cell: ({ row }) => <Conclusion result={row.original.conclusion} />,
    },
  ]
}

function RateTable({ rates }: { rates: ErrorRate[] }) {
  const fitsCompactAxis = rates.every(
    (rate) => (rate.upper ?? rate.rate) <= compactMaximum && rate.limit <= compactMaximum,
  )
  const max = fitsCompactAxis ? compactMaximum : fullMaximum
  const table = useReactTable({
    data: rates,
    columns: columns(max),
    getCoreRowModel: getCoreRowModel(),
  })
  return (
    <table aria-label="Error rates on locked test" className="rates w-full text-left text-[13px]">
      <thead>
        {table.getHeaderGroups().map((group) => (
          <tr key={group.id}>
            {group.headers.map((header) => (
              <th key={header.id} scope="col">
                {header.id === 'plot' && <span className="sr-only">Interval plot</span>}
                {flexRender(header.column.columnDef.header, header.getContext())}
              </th>
            ))}
          </tr>
        ))}
      </thead>
      <tbody>
        {table.getRowModel().rows.map((row) => (
          <tr key={row.id}>
            {row.getVisibleCells().map((cell) => (
              <td
                key={cell.id}
                data-column={
                  typeof cell.column.columnDef.header === 'string'
                    ? cell.column.columnDef.header
                    : undefined
                }
              >
                {flexRender(cell.column.columnDef.cell, cell.getContext())}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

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
