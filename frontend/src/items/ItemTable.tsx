import { memo, useEffect, useMemo, useRef } from 'react'
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
  type Row,
} from '@tanstack/react-table'
import { Outcome } from './Outcome'
import { Button } from '@/components/ui/button'
import { cn } from '@/components/utils'
import type { Item } from '@/ingest/display'
import { itemLink } from '@/layout/navigation'
import { canUseShortcut, moveBy } from '@/layout/keys'
import { itemSignals, type ItemsState } from './useItems'
import { inputConflictSignal } from '@/ingest/inputReview'
import type { InputGroups } from './inputs'

const pageSize = 25

function columns(groups: InputGroups): ColumnDef<Item>[] {
  return [
    {
      header: 'Input',
      cell: ({ row: { original: item } }) => {
        const question = groups.questionFor(item)
        const count = groups.forItem(item)?.runs ?? 0
        return (
          <a
            className="block rounded-sm font-medium hover:text-link"
            href={itemLink(item.trace.id)}
          >
            <span className="line-clamp-2">{question}</span>
            <span className="mt-1 flex flex-wrap items-center gap-x-2 text-xs font-normal text-secondary">
              <span className="font-mono text-link">{item.trace.id}</span>
              {count > 1 && <span>{count} runs</span>}
            </span>
          </a>
        )
      },
    },
    { header: 'Batch', cell: ({ row }) => row.original.batches.join(', ') },
    { header: 'Outcome', cell: ({ row }) => <Outcome item={row.original} /> },
    { header: 'Available modes', cell: ({ row }) => row.original.modes.join(' · ') || 'None' },
    {
      header: 'Signals',
      cell: ({ row: { original: item } }) => {
        const signals = itemSignals(item, groups)
        if (!signals.length) return 'None'
        return (
          <div className="flex flex-wrap gap-1">
            {signals.map((signal) => (
              <span
                className={cn(
                  'badge whitespace-normal',
                  signal === 'Resolved conflict'
                    ? 'good'
                    : signal === 'Tool error' ||
                        signal === 'Conflict' ||
                        signal === inputConflictSignal
                      ? 'bad'
                      : 'warn',
                )}
                key={signal}
              >
                {signal}
              </span>
            ))}
          </div>
        )
      },
    },
  ]
}

const ItemRow = memo(function ItemRow({ row, current }: { row: Row<Item>; current: boolean }) {
  return (
    <tr
      data-current={current}
      className="hover:bg-muted focus-within:bg-accent data-[current=true]:bg-accent"
    >
      {row.getVisibleCells().map((cell) => (
        <td key={cell.id} data-title={cell.column.id}>
          {flexRender(cell.column.columnDef.cell, cell.getContext())}
        </td>
      ))}
    </tr>
  )
})

export function ItemTable({ state }: { state: ItemsState }) {
  const { filtered, selected, select } = state
  const selection = filtered.findIndex((item) => item.trace.id === selected)
  const start = Math.floor(Math.max(selection, 0) / pageSize) * pageSize
  const data = useMemo(() => filtered.slice(start, start + pageSize), [filtered, start])
  const definitions = useMemo(() => columns(state.groups), [state.groups])
  const table = useReactTable({
    data,
    columns: definitions,
    manualPagination: true,
    getCoreRowModel: getCoreRowModel(),
    getRowId: (item) => item.trace.id,
  })
  const body = useRef<HTMLTableSectionElement>(null)
  useEffect(() => {
    const link = body.current?.querySelector<HTMLAnchorElement>('tr[data-current=true] a')
    link?.scrollIntoView({ block: 'nearest' })
    link?.focus({ preventScroll: true })
  }, [selected])

  useEffect(() => {
    function navigate(event: KeyboardEvent) {
      if (!canUseShortcut(event) || event.metaKey || event.ctrlKey) return
      const step = moveBy(event)
      if (!step) return
      event.preventDefault()
      const active = document.activeElement?.getAttribute('href')
      const current = data.findIndex((item) => active === itemLink(item.trace.id))
      const next = filtered[current < 0 ? start : start + current + step]
      if (next) {
        if (next.trace.id === selected)
          body.current?.querySelector<HTMLAnchorElement>('tr[data-current=true] a')?.focus()
        else select(next.trace.id)
      }
    }
    window.addEventListener('keydown', navigate)
    return () => window.removeEventListener('keydown', navigate)
  }, [data, filtered, selected, select, start])
  return (
    <>
      <div className="panel">
        <table
          className="items-table w-full table-fixed text-left text-[13px] text-body"
          aria-label="Imported executions"
        >
          <thead className="bg-muted text-xs text-secondary">
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {group.headers.map((header) => (
                  <th key={header.id} scope="col">
                    {header.id}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody ref={body}>
            {table.getRowModel().rows.map((row) => (
              <ItemRow key={row.id} row={row} current={row.id === selected} />
            ))}
          </tbody>
        </table>
      </div>
      {filtered.length > pageSize && (
        <div className="flex flex-wrap items-center justify-end gap-3 text-[13px]">
          {start + 1}–{Math.min(start + pageSize, filtered.length)} of {filtered.length}
          <Button
            size="sm"
            variant="outline"
            disabled={!start}
            onClick={() => select(filtered[start - pageSize]?.trace.id)}
          >
            Previous page
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={start + pageSize >= filtered.length}
            onClick={() => select(filtered[start + pageSize]?.trace.id)}
          >
            Next page
          </Button>
        </div>
      )}
    </>
  )
}
