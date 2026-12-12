import type { Item } from '@/ingest/display'
import { cn } from '@/components/utils'

export function Outcome({ item }: { item: Item }) {
  return (
    <span
      className={cn(
        'badge',
        item.outcome === 'Response' ? 'good' : item.outcome === 'Error' ? 'bad' : 'warn',
      )}
    >
      {item.outcome}
    </span>
  )
}
