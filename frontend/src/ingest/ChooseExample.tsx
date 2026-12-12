import { FileJson, ListTree, LockKeyhole } from 'lucide-react'
import { cn } from '@/components/utils'
import type { IngestAdapter, Preview, Selection } from './display'

type Props = {
  adapter: IngestAdapter
  choice: Selection
  change: (choice: Selection) => void
  preview: Preview
}

export function ChooseExample({ adapter, choice, change, preview }: Props) {
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[1.65fr_1fr]">
      <fieldset className="min-w-0">
        <legend className="mb-3 text-base font-semibold">Synthetic example</legend>
        <div className="panel divide-y">
          {adapter.examples.map(({ id, name, reader, description }) => {
            const Icon = reader === 'JSONL' ? FileJson : ListTree
            return (
              <label
                key={id}
                className={cn(
                  'flex cursor-pointer items-center gap-3 px-4 py-3 first:rounded-t-[10px] last:rounded-b-[10px] hover:bg-muted',
                  choice.example === id && 'bg-accent',
                )}
              >
                <input
                  type="radio"
                  name="example"
                  value={id}
                  checked={choice.example === id}
                  onChange={() => change({ ...choice, example: id })}
                />
                <Icon className="hidden size-5 shrink-0 text-link sm:block" />
                <span>
                  <span className="flex flex-wrap items-baseline gap-x-3">
                    <span className="font-mono text-[13px] font-medium">{name}</span>
                    <span className="text-xs font-medium text-link">{reader}</span>
                  </span>
                  <span className="mt-1 block text-[13px] text-body">{description}</span>
                </span>
              </label>
            )
          })}
        </div>
      </fieldset>
      <section className="space-y-5">
        <h2>Batch settings</h2>
        <label className="block font-medium">
          Source
          <select
            className="ingest-select mt-1.5 w-full"
            value={choice.source}
            onChange={(event) => change({ ...choice, source: event.target.value })}
          >
            {adapter.sources.map((source) => (
              <option key={source}>{source}</option>
            ))}
          </select>
          <span className="mt-1.5 block text-xs font-normal text-secondary">
            Use the same source for related exports.
          </span>
        </label>
        <label className="block font-medium">
          Sampling role
          <select
            className="ingest-select mt-1.5 w-full"
            value={choice.role}
            onChange={(event) =>
              change({ ...choice, role: event.target.value as Selection['role'] })
            }
          >
            <option value="development">Development</option>
            <option value="challenge">Challenge cases</option>
            <option value="test">Reserved test</option>
            <option value="audit">Reserved audit</option>
          </select>
        </label>
        <div
          role="status"
          className="space-y-2 rounded-lg border bg-panel p-4 text-[13px] text-body"
        >
          {preview.kind === 'aggregate' ? (
            <>
              <h3 className="flex items-center gap-2">
                <LockKeyhole className="size-4" />
                Reserved batch
              </h3>
              <p>Only counts and error categories are available. No previews or browsable items.</p>
            </>
          ) : preview.kind === 'map' ? (
            <>
              <h3>
                {preview.version ? 'Compatible mapping v' + preview.version : 'Map JSONL fields'}
              </h3>
              <p>Identify the actual response in a synthetic row before checking every line.</p>
            </>
          ) : (
            <>
              <h3>OTLP structure recognized</h3>
              <p>Spans and logs go straight to validation, including JSONL exports.</p>
            </>
          )}
          <p className="font-medium">{preview.count.toLocaleString('en-US')} executions</p>
        </div>
      </section>
    </div>
  )
}
