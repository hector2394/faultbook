import { BookOpenCheck, Table2, Keyboard, LayoutGrid, Scale, Wind } from 'lucide-react'
import type { Report, Sample } from '@/model'
import { cn } from '@/components/utils'
import mark from '@/mark.svg?inline'
import { href, itemsPath, type getRoute } from './navigation'

type SidebarProps = {
  sample: Sample
  route: ReturnType<typeof getRoute>
  showKeys: () => void
  close: () => void
}

export function Sidebar({ sample, route, showKeys, close }: SidebarProps) {
  const { page } = route
  const report = 'report' in route ? route.report : undefined
  const selected = report ?? sample.reports[0]
  const active = page === 'trace' || page === 'import' ? 'items' : page
  const links = [
    { id: 'overview', name: 'Overview', icon: LayoutGrid },
    { id: 'items', name: 'Items', icon: Table2 },
    { id: 'review', name: 'Review', icon: BookOpenCheck },
    { id: 'judges', name: 'Judges', icon: Scale },
  ] as const
  function selectMode(mode: Report) {
    if (page === 'review') return href(page, mode.id, mode.exampleId)
    return href(page === 'overview' ? page : 'judges', mode.id)
  }
  return (
    <div className="flex h-full flex-col overflow-y-auto bg-muted">
      <div className="flex h-14 shrink-0 items-center gap-2 px-[22px]">
        <img alt="" src={mark} className="size-7" />
        <span className="text-[21px] font-[680] tracking-[-0.8px]">faultbook</span>
      </div>
      <div className="mx-5 mb-4 mt-4 flex items-center gap-2.5 border-b pb-5">
        <span className="flex size-8 items-center justify-center rounded-lg border bg-background shadow-xs">
          <Wind className="size-[18px] text-link" />
        </span>
        <div>
          <div className="text-[13px] font-semibold">{sample.project}</div>
          <div className="text-xs text-secondary">Sample project</div>
        </div>
      </div>
      <nav aria-label="Workspace" className="space-y-1 px-3" onClick={close}>
        {links.map(({ id, name, icon: Icon }) => {
          const target =
            id === 'items'
              ? itemsPath
              : selected && href(id, selected.id, id === 'review' ? selected.exampleId : undefined)
          if (!target) return null
          return (
            <a
              key={id}
              href={target}
              aria-current={active === id ? 'page' : undefined}
              className={cn('nav-link', active === id && 'nav-active')}
            >
              <Icon className="size-[17px]" />
              {name}
            </a>
          )
        })}
      </nav>
      {selected && (
        <nav aria-label="Failure modes" className="mt-7 space-y-0.5 px-3" onClick={close}>
          <div className="mb-2 px-3 text-xs font-medium text-secondary">Failure modes</div>
          {sample.reports.map((mode) => (
            <a
              key={mode.id}
              href={selectMode(mode)}
              aria-current={report?.id === mode.id ? 'true' : undefined}
              className={cn('nav-link mode-link', report?.id === mode.id && 'mode-active')}
            >
              <span aria-hidden className="size-2 rounded-full border-[1.4px] border-current" />
              {mode.name}
            </a>
          ))}
        </nav>
      )}
      <div className="mt-auto space-y-1 px-3 pb-3 pt-10">
        <button onClick={showKeys} className="nav-link w-full text-[13px]">
          <Keyboard className="size-4" />
          Shortcuts <kbd className="ml-auto">?</kbd>
        </button>
        <div className="mx-2 flex items-center gap-2 border-t px-1 py-3 text-xs text-secondary">
          <span className="size-1.5 rounded-full bg-success" /> Demo · edits reset on reload
        </div>
      </div>
    </div>
  )
}
