import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { readActivity, setCounting, type Area } from './activity'

declare const __VERSION__: string

type Props = { area: Area; practicing?: boolean }

export function Feedback() {
  return (
    <p className="text-secondary">
      <a
        className="text-link underline"
        href="https://github.com/hector2394/faultbook/issues/new?template=review.yml"
        target="_blank"
        rel="noopener noreferrer"
      >
        Give feedback on GitHub
      </a>
      . Issues are public. Use fictional examples only.
    </p>
  )
}

function Counts({ area, practicing = false }: Props) {
  const [counts, setCounts] = useState(() => readActivity(area))
  useEffect(() => {
    const refresh = () => setCounts(readActivity(area))
    window.addEventListener('storage', refresh)
    return () => window.removeEventListener('storage', refresh)
  }, [area])
  const demo = area === 'demo'
  return (
    <section className="space-y-3 border-t pt-4">
      <h3>Activity in this browser</h3>
      <p className="text-secondary">
        {demo
          ? 'Count page loads, visits to Practice, judge reveals and simulated imports.'
          : 'Count page loads and confirmed imports across projects at this local address.'}{' '}
        Only totals are saved. They stay here until you erase them or clear site data. No names,
        IDs, notes or timestamps are recorded.
      </p>
      {counts === 'unavailable' && (
        <p role="alert">Activity counts unavailable. Check your browser storage settings.</p>
      )}
      {typeof counts === 'object' && (
        <div className="rounded-lg bg-muted p-3 select-all">
          <p>Page loads · {counts.loads}</p>
          {demo && <p>Practice visits · {counts.practice}</p>}
          {demo && <p>Judge reveals · {counts.reveals}</p>}
          <p>
            {demo ? 'Simulated imports' : 'Confirmed imports'} · {counts.imports}
          </p>
        </div>
      )}
      <Button
        size="sm"
        variant="outline"
        onClick={() => setCounts(setCounting(area, counts === 'off', practicing))}
      >
        {counts === 'off' ? 'Count activity here' : 'Turn off and erase counts'}
      </Button>
    </section>
  )
}

export function Help(props: Props) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <button type="button" className="cursor-pointer text-link underline">
          Help &amp; activity
        </button>
      </DialogTrigger>
      <DialogContent className="space-y-4 text-sm">
        <DialogTitle>Help &amp; activity</DialogTitle>
        <DialogDescription className="text-secondary">
          {props.area === 'demo'
            ? 'Use Practice to judge two runs of the same question. Label both to reveal the judge.'
            : 'Use the same source name and input IDs when importing runs you want to compare.'}
        </DialogDescription>
        <div className="space-y-1">
          <p>Version {__VERSION__}</p>
          <Feedback />
        </div>
        <Counts {...props} />
      </DialogContent>
    </Dialog>
  )
}
