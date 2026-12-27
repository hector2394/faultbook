import { useCallback, useState, type RefObject } from 'react'
import { ArrowRight, ImagePlus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { ImageImport } from './ImageImport'
import { ReadError } from '../ReadError'
import { useLocalRead } from '../useLocalRead'
import type { ImageReview, LocalApi } from '../api'
import { ImageQueue } from './ImageQueue'

type Props = {
  api: LocalApi
  project: string
  batch?: string
  item?: string
  locked: RefObject<boolean>
}

export function Images(props: Props) {
  const { api, batch } = props
  const result = useLocalRead(
    useCallback(
      async (signal) =>
        batch
          ? { review: await api.imageReview(batch, signal) }
          : { batches: await api.imageBatches(signal) },
      [api, batch],
    ),
  )
  if (!result)
    return (
      <p className="p-5" role="status">
        Loading images…
      </p>
    )
  if (result.kind !== 'ready')
    return (
      <div className="space-y-3 p-5">
        <ReadError heading="Image review" {...result}>
          Image batch unavailable.
        </ReadError>
        <a className="text-link underline" href="#/images">
          Back to images
        </a>
      </div>
    )
  if (result.value.review) return <ImageQueue {...props} initial={result.value.review} />
  return <Library {...props} batches={result.value.batches} />
}

function Library({ project, api, batches }: Props & { batches: ImageReview['batch'][] }) {
  const [adding, setAdding] = useState(!batches.length)
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1>Image review</h1>
        {!adding && (
          <Button onClick={() => setAdding(true)}>
            <ImagePlus />
            Import images
          </Button>
        )}
      </div>
      {adding && (
        <ImageImport
          api={api}
          project={project}
          batches={batches}
          cancel={batches.length ? () => setAdding(false) : undefined}
        />
      )}
      {batches.length > 0 && (
        <section className="space-y-2" aria-label="Saved image batches">
          <h2>Saved batches</h2>
          <ul className="divide-y border-y">
            {batches.map((batch) => (
              <li key={batch.id}>
                <a
                  className="flex flex-wrap items-center gap-x-4 gap-y-1 px-2 py-4 hover:bg-hover"
                  href={'#/images/' + project + '/' + batch.id}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium text-link">
                      {batch.source} · {batch.run}
                    </span>
                    <span className="text-secondary">
                      {batch.rule ? 'Missed objects · ' + batch.rule.name : 'Object count'} ·{' '}
                      {batch.split === 'test' ? 'Test' : 'Development'}
                      {batch.compared != null && ' · Results ready'}
                    </span>
                  </span>
                  <span className="text-secondary">
                    {batch.count} {batch.count === 1 ? 'image' : 'images'}
                  </span>
                  <ArrowRight className="size-4 text-link" />
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
