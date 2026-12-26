import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'

type TraceNavigationProps = {
  id: string
  position: number
  total: number
  onMove: (index: number) => void
  disabled?: boolean
}

export function TraceNavigation({ id, position, total, onMove, disabled }: TraceNavigationProps) {
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      <h1 className="mr-2 break-all font-mono text-sm font-medium tracking-normal">{id}</h1>
      <div className="flex max-w-full items-center gap-2 text-center">
        <Button
          id="previous"
          variant="outline"
          size="icon"
          aria-label="Previous trace"
          disabled={disabled || position === 0}
          onClick={() => onMove(position - 1)}
        >
          <ChevronLeft />
        </Button>
        <span className="font-mono text-xs">
          {position + 1} / {total}
        </span>
        <Button
          id="next"
          variant="outline"
          size="icon"
          aria-label="Next trace"
          disabled={disabled || position === total - 1}
          onClick={() => onMove(position + 1)}
        >
          <ChevronRight />
        </Button>
      </div>
    </div>
  )
}
