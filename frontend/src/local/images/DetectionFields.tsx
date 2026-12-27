import { useState, type ChangeEvent } from 'react'
import type { ImageReview } from '../api'
import { fieldStyle } from '../MappingFields'

type Category = { id: number; name: string }

export function DetectionFields({ batches }: { batches: ImageReview['batch'][] }) {
  const [categories, setCategories] = useState<Category[]>([])
  const [error, setError] = useState('')
  const [validation, setValidation] = useState('')
  const options = batches.filter((b) => b.rule && b.compared && b.split === 'development')
  const rule = options.find((b) => b.id === validation)?.rule
  async function readClasses(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget
    const file = input.files?.[0]
    setCategories([])
    setError('')
    if (!file) return
    if (file.size > 8 * 1024 * 1024) return setError('Use a reference file of 8 MiB or less.')
    try {
      const parsed = JSON.parse(await file.text())
      if (input.files?.[0] !== file) return
      const classes = parsed?.categories
      if (
        !Array.isArray(classes) ||
        !classes.length ||
        !classes.every(
          (entry) => Number.isSafeInteger(entry?.id) && typeof entry?.name === 'string',
        )
      )
        return setError('The reference file needs COCO categories with numeric IDs and names.')
      setCategories(classes)
    } catch (reason) {
      if (!(reason instanceof SyntaxError || reason instanceof DOMException)) throw reason
      if (input.files?.[0] === file)
        setError('Could not read the reference file. Choose valid JSON.')
    }
  }

  return (
    <>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="grid min-w-0 gap-1">
          COCO references
          <input
            required
            type="file"
            accept=".json,application/json"
            name="references"
            className={fieldStyle}
            onChange={readClasses}
          />
        </label>
        <label className="grid min-w-0 gap-1">
          COCO predictions
          <input
            required
            type="file"
            accept=".json,application/json"
            name="predictions"
            className={fieldStyle}
          />
        </label>
        <label className="grid min-w-0 gap-1">
          Completion records
          <input
            type="file"
            accept=".json,application/json"
            name="completion"
            className={fieldStyle}
            aria-describedby="completion-help"
          />
        </label>
      </div>
      {error && (
        <p role="alert" className="text-danger">
          {error}
        </p>
      )}
      <div className="-mt-2 space-y-1 text-sm text-secondary">
        <p id="completion-help">
          Only confirmed completions count. Without a completion file, all images are excluded.
          Match image file names to COCO exactly.
        </p>
        <details>
          <summary className="text-link">File format and example</summary>
          <p className="mt-2">
            Use pixel boxes [x, y, width, height]. Upload an empty list [] for zero predictions.
            Give each image a run ID and status of completed, skipped, failed or unknown.
          </p>
          <p className="mt-1">Example completion file</p>
          <code className="break-all">
            {'[{"image_id":1,"run_id":"sample-01","status":"completed"}]'}
          </code>
        </details>
      </div>
      <div className="grid items-start gap-3 sm:grid-cols-3">
        <label className="grid min-w-0 gap-1">
          Check
          <select
            name="frozen_from"
            className={fieldStyle}
            value={validation}
            onChange={(e) => setValidation(e.target.value)}
          >
            <option value="">Development</option>
            {options.map((batch) => (
              <option key={batch.id} value={batch.id}>
                Test · {batch.source} · {batch.run}
              </option>
            ))}
          </select>
        </label>
        {rule ? (
          <div className="sm:col-span-2">
            <h2>Frozen rule</h2>
            <p>
              {rule.name} · Confidence ≥ {rule.confidence} · IoU ≥ {rule.min_iou}
            </p>
            <input type="hidden" name="category" value={rule.category} />
            <input type="hidden" name="confidence" value={rule.confidence} />
          </div>
        ) : (
          <>
            <label className="grid min-w-0 gap-1">
              Object class
              <select
                name="category"
                required
                className={fieldStyle}
                key={JSON.stringify(categories)}
              >
                {!categories.length && <option value="">Choose references first</option>}
                {categories.map((category, index) => (
                  <option key={index} value={category.id}>
                    {category.name} · {category.id}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid min-w-0 gap-1">
              Minimum confidence
              <input
                name="confidence"
                type="number"
                step="any"
                min={0}
                max={1}
                required
                defaultValue="0.5"
                className={fieldStyle}
              />
            </label>
          </>
        )}
      </div>
      <p className="-mt-2 text-sm text-secondary">
        {rule
          ? 'Use new images with the same class map. Test results are shown in aggregate.'
          : 'The check pairs boxes one to one at 50% overlap (IoU) or more. Compare a development batch first to use its rule on new test images.'}
      </p>
    </>
  )
}
