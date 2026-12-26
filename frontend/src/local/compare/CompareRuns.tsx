import { useCallback } from 'react'
import { Button } from '@/components/ui/button'
import type { Compare, LocalApi, Pair, SavedBatch } from '../api'
import { fieldStyle } from '../MappingFields'
import { useLocalRead } from '../useLocalRead'
import { PairRow } from './PairRow'

type Props = {
  api: LocalApi
  project: string
  spec: Compare | undefined
  update: (next: Compare | undefined) => void
}

const changes = {
  regressed: 'Regressed',
  recovered: 'Recovered',
  both_completed: 'Both completed',
  both_failed: 'Both failed',
  incomplete: 'Missing result',
  unpaired: 'Unpaired',
  unresolved: 'Unresolved',
  same_run: 'Same execution',
} satisfies Record<Pair['change'], string>

export function batchName(batch: SavedBatch) {
  return (
    (batch.filename || 'Development batch') + ' · ' + batch.source + ' · ' + batch.id.slice(0, 8)
  )
}

export function CompareRuns({ api, project, spec, update }: Props) {
  const result = useLocalRead(api.listBatches)
  if (!result) return <p role="status">Loading batches…</p>
  if (result.kind !== 'ready') {
    return (
      <p role="alert">
        {(result.kind === 'error' && result.message) || 'Could not load saved batches.'}
      </p>
    )
  }
  const batches = result.value
  const before = batches.find((b) => b.id === spec?.before)
  const options = batches.filter((b) => b.source === before?.source && b.id !== before.id)
  const after = options.find((b) => b.id === spec?.after)
  return (
    <div className="space-y-5">
      <h1>Compare saved runs</h1>
      <p className="text-secondary">
        Match development executions by input ID within one source. A completed response can still
        be wrong. Check the review labels and evidence.
      </p>
      <p>
        Choosing both batches excludes every input in the totals from future blind tests, even
        when a filter or another page hides it.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <BatchMenu
          label="Before"
          batches={batches}
          selected={before}
          choose={(id) => update({ before: id, after: '', page: 1 })}
        />
        <BatchMenu
          label="After"
          batches={options}
          selected={after}
          choose={(id) => before && update({ before: before.id, after: id, page: 1 })}
        />
      </div>
      {(!batches.length || (before && !options.length)) && (
        <p>
          Import two files from the same source with stable input IDs and distinct execution IDs.{' '}
          <a className="text-link underline" href="#/import">
            Import a file
          </a>
        </p>
      )}
      {spec && before && after && (
        <Results
          key={JSON.stringify(spec)}
          api={api}
          project={project}
          spec={spec}
          update={update}
        />
      )}
    </div>
  )
}

function BatchMenu({
  label,
  batches,
  selected,
  choose,
}: {
  label: string
  batches: SavedBatch[]
  selected?: SavedBatch
  choose: (value: string) => void
}) {
  return (
    <div className="min-w-0 space-y-1">
      <label className="grid min-w-0 gap-1 font-medium">
        {label}
        <select
          className={fieldStyle + ' min-w-0 font-normal'}
          disabled={!batches.length}
          value={selected?.id ?? ''}
          onChange={(event) => choose(event.target.value)}
        >
          <option value="">Choose a batch</option>
          {batches.map((b) => (
            <option key={b.id} value={b.id}>
              {batchName(b)}
            </option>
          ))}
        </select>
      </label>
      {selected && (
        <p className="text-sm text-secondary wrap-anywhere">
          {selected.attempts} {selected.attempts === 1 ? 'execution' : 'executions'}
          {Object.entries(selected.versions).map(([field, value]) => (
            <span key={field}>
              {' '}
              · {field} {value}
            </span>
          ))}
        </p>
      )}
    </div>
  )
}

function Results({ api, project, spec, update }: Props & { spec: Compare }) {
  const result = useLocalRead(useCallback(() => api.compare(spec), [api, spec]))
  if (!result) return <p role="status">Comparing saved runs…</p>
  if (result.kind !== 'ready')
    return (
      <div role="alert">
        <p>
          {(result.kind === 'error' && result.message) ||
            'The comparison is unavailable. Recheck the batches and attempts.'}
        </p>
        <Button variant="outline" onClick={() => update(undefined)}>
          Reset comparison
        </Button>
      </div>
    )
  const { comparable, before_completed, after_completed, counts, rows, total, more } = result.value
  function choose(side: 'before' | 'after', attempts: Pair['before'], key: string) {
    const choices = (spec.choices ?? []).filter(
      (c) => c.side !== side || !attempts.some((a) => a.key === c.key),
    )
    if (key) choices.push({ side, key })
    update({ ...spec, choices })
  }
  return (
    <section className="space-y-4" aria-label="Comparison results">
      <div className="border-y py-3 space-y-2">
        <h2>Completed on comparable inputs</h2>
        <p className="grid grid-cols-2 gap-3 font-medium tabular-nums">
          <span>
            Before {before_completed} of {comparable}
          </span>
          <span>
            After {after_completed} of {comparable}
          </span>
        </p>
        <p className="text-sm text-secondary">
          Only distinct executions with a response or an explicit error on each side count. A
          recovery replaces an error with a response. A regression does the reverse.
        </p>
      </div>
      <div
        className="grid gap-2 grid-cols-2 sm:grid-cols-3"
        role="group"
        aria-label="Filter changes"
      >
        <Button
          size="sm"
          variant={!spec.filter ? 'soft' : 'outline'}
          aria-pressed={!spec.filter}
          onClick={() => update({ ...spec, filter: null, page: 1 })}
        >
          All
        </Button>
        {(Object.keys(changes) as Pair['change'][]).map((change) => (
          <Button
            size="sm"
            key={change}
            aria-pressed={spec.filter === change}
            variant={spec.filter === change ? 'soft' : 'outline'}
            onClick={() => update({ ...spec, filter: change, page: 1 })}
          >
            {changes[change]} {counts[change]}
          </Button>
        ))}
      </div>
      {counts.unresolved ? (
        <p className="text-sm text-secondary">
          Choose an attempt where several qualify. Check missing IDs or conflicts in Items. Choices
          last until you change batches or reload.
        </p>
      ) : null}
      <p role="status">
        {total} {total === 1 ? 'row' : 'rows'} · Page {spec.page}
      </p>
      <div className="divide-y border-y">
        {rows.map((row) => (
          <PairRow
            key={row.input_id ?? JSON.stringify([row.before[0]?.key, row.after[0]?.key])}
            api={api}
            spec={spec}
            project={project}
            row={row}
            change={changes[row.change]}
            choose={choose}
          />
        ))}
      </div>
      {(more || spec.page > 1) && (
        <div className="flex gap-2">
          <Button
            variant="outline"
            disabled={spec.page === 1}
            onClick={() => update({ ...spec, page: spec.page - 1 })}
          >
            Previous
          </Button>
          <Button
            variant="outline"
            disabled={!more}
            onClick={() => update({ ...spec, page: spec.page + 1 })}
          >
            Next
          </Button>
        </div>
      )}
    </section>
  )
}
