import { CheckCircle2, CircleAlert, CircleDashed } from 'lucide-react'
import { flexRender, getCoreRowModel, useReactTable, type ColumnDef } from '@tanstack/react-table'
import type { ErrorRate } from '@/model'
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
          style={{ left: `calc(100% * ${tick})` }}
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

export function RateTable({ rates }: { rates: ErrorRate[] }) {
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
