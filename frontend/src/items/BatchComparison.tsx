import { selectedVersion, type Item } from '@/ingest/display'
import { batchLink } from '@/layout/navigation'
import { ConflictDecision } from './ConflictDecision'
import type { ItemsState } from './useItems'

export function BatchComparison({ item, resolve }: { item: Item; resolve: ItemsState['resolve'] }) {
  const { batchHistory } = item
  if (!batchHistory?.conflicting) return null
  const selected = selectedVersion(item)
  const versions = [...batchHistory.versions].sort((a, b) => a.batch.localeCompare(b.batch))
  return (
    <div className="space-y-3 rounded-md border p-3 text-[13px]">
      {selected ? (
        <h3 className="text-success">Conflicting answers · resolved</h3>
      ) : (
        <h3 className="text-warning">Conflicting answers · unresolved</h3>
      )}
      {versions.map(({ batch, trace }) => (
        <div key={batch} className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <p>
            {batch} · {trace.answer ?? 'No response'}
          </p>
          {selected?.batch === batch && <span className="badge good">Selected</span>}
          <a
            className="ml-auto font-medium text-link hover:underline"
            href={batchLink(item.trace.id, batch)}
          >
            Inspect {batch}
          </a>
        </div>
      ))}
      <ConflictDecision item={item} resolve={resolve} />
    </div>
  )
}
