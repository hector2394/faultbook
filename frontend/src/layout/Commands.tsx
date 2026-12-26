import { useState } from 'react'
import type { Report, Sample } from '@/model'
import { DialogClose } from '@/components/ui/dialog'
import { href, itemsPath, importPath, reviewLink } from './navigation'

const shortcuts = [
  ['J / K', 'Next or previous trace'],
  ['Arrow keys', 'Move between traces or scroll the focused pane'],
  ['E', 'Expand or collapse all calls'],
  ['P / F / D', 'Pass, start a failure note or defer'],
  ['⌘ / Ctrl + Enter', 'Save the failure note'],
  ['U', 'Undo the last practice label'],
  ['Esc', 'Leave the note or close a dialog'],
  ['1 – 3', 'Select a failure mode in reports and Development'],
  ['⌘ / Ctrl + K', 'Open commands'],
  ['?', 'Show shortcuts'],
]

export function Shortcuts() {
  return (
    <dl className="mt-4 divide-y text-[13px]">
      {shortcuts.map(([key, label]) => (
        <div key={key} className="flex items-center justify-between gap-4 py-2">
          <dt>{label}</dt>
          <dd>
            <kbd className="whitespace-nowrap">{key}</kbd>
          </dd>
        </div>
      ))}
    </dl>
  )
}

export function Commands({ sample, report }: { sample: Sample; report?: Report }) {
  const [filter, setFilter] = useState('')
  const links = [
    { name: 'Items', target: itemsPath },
    { name: 'Import examples', target: importPath },
    ...(report ? [{ name: 'Overview', target: href('overview', report.id) }] : []),
    ...sample.reports.map((mode) => ({
      name: `Judge report · ${mode.name}`,
      target: href('judges', mode.id),
    })),
    ...(report
      ? [...sample.development, ...sample.practice].map((item) => ({
          name: `${item.trace.id} · ${item.trace.question}`,
          target: reviewLink(item, report),
        }))
      : []),
  ].filter((link) => link.name.toLowerCase().includes(filter.toLowerCase()))
  return (
    <div className="mt-4">
      <input
        aria-label="Filter commands"
        placeholder="Find a report or trace…"
        className="mb-2 w-full rounded-md border p-2"
        value={filter}
        onChange={(event) => setFilter(event.target.value)}
      />
      {links.length ? (
        links.map((link) => (
          <DialogClose asChild key={link.target}>
            <a className="block rounded-md px-2 py-2 text-[13px] hover:bg-muted" href={link.target}>
              {link.name}
            </a>
          </DialogClose>
        ))
      ) : (
        <p className="text-sm">No matches. Try a trace ID.</p>
      )}
    </div>
  )
}
