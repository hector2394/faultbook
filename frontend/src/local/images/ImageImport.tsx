import { useState, type FormEvent } from 'react'
import { Image, ScanLine } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { fieldStyle } from '../MappingFields'
import { accessProblem, LocalApiError, type ImageReview, type LocalApi } from '../api'
import { DetectionFields } from './DetectionFields'

type Props = {
  api: LocalApi
  project: string
  batches: ImageReview['batch'][]
  cancel?: () => void
}

export function ImageImport({ api, project, batches, cancel }: Props) {
  const [kind, setKind] = useState<'generated' | 'detection'>('generated')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const files = new FormData(event.currentTarget)
    const completion = files.get('completion')
    if (completion instanceof File && !completion.name) files.delete('completion')
    if (!files.get('frozen_from')) files.delete('frozen_from')
    setBusy(true)
    setError('')
    try {
      const review = await api.importImages(kind, files)
      window.location.hash = '#/images/' + project + '/' + review.batch.id
    } catch (reason) {
      const detail =
        reason instanceof LocalApiError &&
        (reason.status === 413
          ? 'Select fewer files. The whole upload must fit within 125 MiB.'
          : reason.status === 409 && reason.problem)
      setError(
        accessProblem(reason) ||
          detail ||
          'Could not import these images. Check the fields and files.',
      )
    } finally {
      setBusy(false)
    }
  }
  return (
    <form onSubmit={submit}>
      <fieldset className="grid gap-5" disabled={busy}>
        <div role="group" aria-label="Review task" className="flex flex-wrap gap-2">
          {(['generated', 'detection'] as const).map((value) => (
            <Button
              key={value}
              type="button"
              aria-pressed={kind === value}
              variant={kind === value ? 'soft' : 'outline'}
              onClick={() => {
                setError('')
                setKind(value)
              }}
            >
              {value === 'generated' ? (
                <>
                  <Image />
                  Generated images
                </>
              ) : (
                <>
                  <ScanLine />
                  Object detection
                </>
              )}
            </Button>
          ))}
        </div>
        <p className="text-body">
          {kind === 'generated'
            ? 'Compare the number of objects in each image with the original prompt.'
            : 'Review one class at a time. Compare your labels with a missed-object check after you finish.'}{' '}
          Files and decisions stay in this project.
        </p>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="grid gap-1">
            Source
            <input
              name="source"
              required
              maxLength={256}
              placeholder="e.g. Studio"
              className={fieldStyle}
            />
          </label>
          <label className="grid gap-1">
            Run ID
            <input
              name="run"
              required
              maxLength={256}
              placeholder="e.g. sample-01"
              className={fieldStyle}
            />
          </label>
        </div>
        {kind === 'generated' ? <PromptFields /> : <DetectionFields batches={batches} />}
        <label className="grid gap-2">
          Image files
          <input
            type="file"
            name="images"
            required
            multiple
            accept="image/png,image/jpeg,image/webp"
            className={
              fieldStyle + ' file:mr-3 file:cursor-pointer file:font-medium file:text-link'
            }
            aria-describedby="file-help"
          />
          <span id="file-help" className="text-sm text-secondary">
            Up to 100 still PNG, JPEG or WebP files. Each can be up to 32 megapixels. The entire
            upload must fit within 125 MiB.
          </span>
        </label>
        {error && (
          <p className="text-danger" role="alert">
            {error}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button type="submit">{busy ? 'Importing…' : 'Import and review'}</Button>
          {cancel && (
            <Button type="button" variant="ghost" onClick={cancel}>
              Cancel
            </Button>
          )}
        </div>
      </fieldset>
    </form>
  )
}

function PromptFields() {
  return (
    <>
      <label className="grid gap-1">
        Original prompt
        <textarea
          name="prompt"
          required
          rows={3}
          maxLength={16000}
          className={fieldStyle}
          placeholder="Draw exactly two red boats on a lake."
        />
      </label>
      <div className="grid items-start gap-4 sm:grid-cols-2">
        <label className="grid gap-1">
          Prompt group
          <input
            name="group"
            required
            maxLength={256}
            aria-describedby="group-help"
            placeholder="e.g. boats"
            className={fieldStyle}
          />
          <span className="text-sm text-secondary" id="group-help">
            Reuse this ID for variants and reruns.
          </span>
        </label>
        <label className="grid gap-1">
          Split
          <select name="split" className={fieldStyle}>
            <option value="development">Development</option>
            <option value="test">Test · fixed counting rule</option>
          </select>
        </label>
      </div>
    </>
  )
}
