import { useEffect, useState } from 'react'
import { Layers } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { canUseShortcut } from '@/layout/keys'
import { fieldStyle } from '../MappingFields'
import type { ImageReview } from '../api'
import { Viewer } from './Viewer'

type Props = React.ComponentProps<typeof Viewer> & {
  rule: NonNullable<ImageReview['batch']['rule']>
}
type Box = NonNullable<Props['item']['detection']>['references'][number]

const layers = ['Both', 'References', 'Predictions', 'Off'] as const

export function BoxViewer({ rule, ...props }: Props) {
  const { item } = props
  const { references, predictions } = item.detection!
  const [layer, setLayer] = useState(0)
  const [chosen, setChosen] = useState('')
  const [hover, setHover] = useState('')
  const check = item.assessment
  function cycle() {
    setLayer((index) => (index + 1) % layers.length)
    setHover('')
    setChosen('')
  }
  useEffect(() => {
    function key(event: KeyboardEvent) {
      if (
        !canUseShortcut(event) ||
        event.ctrlKey ||
        event.metaKey ||
        event.key.toLowerCase() !== 'o'
      )
        return
      event.preventDefault()
      cycle()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [])

  function describe(box: Box, predicted: boolean) {
    const source = predicted ? 'Prediction' : 'Reference'
    const title = source + ' ' + box.id + ' · ' + (box.name ?? 'Unmapped class ' + box.category_id)
    const details = [title]
    if (predicted)
      details.push(box.score == null ? 'Unknown confidence' : 'Confidence ' + box.score)
    const match = check?.matches?.find((m) => (predicted ? m.prediction : m.reference) === box.id)
    if (box.crowd) details.push('Crowd')
    if (box.disputed) details.push('Disputed')
    if (box.category_id !== rule.category) details.push('Other class')
    else if (predicted && box.score != null && box.score < rule.confidence)
      details.push('Below cutoff')
    else if (match)
      details.push(
        (predicted ? 'Reference ' + match.reference : 'Prediction ' + match.prediction) +
          ' · IoU ' +
          match.iou.toFixed(3),
      )
    else if (predicted && check?.extra?.includes(box.id)) details.push('Extra prediction')
    else if (!predicted && check?.missed?.includes(box.id)) details.push('Missed')
    return { box, predicted, key: source + box.id, text: details.join(' · '), match }
  }
  const rows = [
    ...(layer === 0 || layer === 1 ? references.map((b) => describe(b, false)) : []),
    ...(layer === 0 || layer === 2 ? predictions.map((b) => describe(b, true)) : []),
  ]
  const active = rows.find((row) => row.key === (hover || chosen))
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-body">
        <Button size="sm" variant="outline" onClick={cycle} aria-keyshortcuts="o">
          <Layers />
          Overlay · {layers[layer]} <kbd>O</kbd>
        </Button>
        <span className="flex items-center gap-2">
          <span className="w-6 border-t-[3px] border-blue-600" />
          {references.length} {references.length === 1 ? 'reference' : 'references'}
        </span>
        <span className="flex items-center gap-2">
          <span className="w-6 border-t-[3px] border-dashed border-orange-500" />
          {predictions.length} {predictions.length === 1 ? 'prediction' : 'predictions'}
        </span>
      </div>
      <Viewer {...props}>
        <svg
          aria-hidden="true"
          className="absolute inset-0 size-full"
          viewBox={`0 0 ${item.width} ${item.height}`}
          onPointerLeave={() => setHover('')}
        >
          {rows.map(({ box, predicted, key, match }) => {
            const [x, y, width, height] = box.bbox
            const selected = active?.key === key || (match && active?.match === match)
            const color = predicted ? '#f97316' : '#2563eb'
            return (
              <g
                key={key}
                opacity={active && !selected ? 0.35 : 1}
                onPointerEnter={() => setHover(key)}
                onPointerLeave={() => setHover('')}
              >
                <rect
                  x={x}
                  y={y}
                  width={width}
                  height={height}
                  vectorEffect="non-scaling-stroke"
                  fill="transparent"
                  stroke="#fff"
                  strokeWidth={selected ? 6 : 4}
                  strokeDasharray={predicted ? '8 5' : undefined}
                />
                <rect
                  x={x}
                  y={y}
                  width={width}
                  height={height}
                  vectorEffect="non-scaling-stroke"
                  fill={selected ? color : 'none'}
                  fillOpacity={0.14}
                  stroke={color}
                  strokeWidth={selected ? 4 : 2.5}
                  strokeDasharray={predicted ? '8 5' : undefined}
                />
              </g>
            )
          })}
        </svg>
      </Viewer>
      <label className="flex min-w-0 flex-wrap items-center gap-2 font-medium">
        Inspect a box
        <select
          className={fieldStyle + ' min-w-0 flex-1 text-sm font-normal'}
          disabled={!rows.length}
          value={chosen}
          onChange={(e) => {
            setHover('')
            setChosen(e.target.value)
          }}
        >
          <option value="">
            {rows.length ? 'Select a box or hover over it' : 'No visible boxes'}
          </option>
          {rows.map((entry) => (
            <option key={entry.key} value={entry.key}>
              {entry.text}
            </option>
          ))}
        </select>
      </label>
      <p className="min-h-5 text-sm text-body" aria-live="polite">
        {active && (
          <>
            {active.text} · xywh [{active.box.bbox.join(', ')}]
          </>
        )}
      </p>
    </div>
  )
}
