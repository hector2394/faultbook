import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Maximize, Minus, Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { canUseShortcut } from '@/layout/keys'
import type { ImageReview } from '../api'

type Props = {
  item: ImageReview['items'][number]
  blob: Blob
  onLoad: (state: 'ready' | 'error') => void
  children?: ReactNode
}

export function Viewer({ item, blob, onLoad, children }: Props) {
  const stage = useRef<HTMLDivElement>(null)
  const original = useRef<HTMLImageElement>(null)
  const drag = useRef<{ x: number; y: number } | null>(null)
  const anchor = useRef<{ x: number; y: number; left: number; top: number } | null>(null)
  const [fit, setFit] = useState(1)
  const [zoom, setZoom] = useState<number>()
  const scale = zoom ?? fit
  const minimum = Math.min(fit, 0.1)
  const maximum = Math.max(fit, 8)

  useLayoutEffect(() => {
    const node = original.current!
    const url = URL.createObjectURL(blob)
    node.src = url
    return () => URL.revokeObjectURL(url)
  }, [blob])

  useLayoutEffect(() => {
    const pane = stage.current!
    function measure() {
      setFit(Math.min(pane.clientWidth / item.width, pane.clientHeight / item.height))
    }
    const observer = new ResizeObserver(measure)
    observer.observe(pane)
    measure()
    return () => observer.disconnect()
  }, [item])

  const change = useCallback(
    (value?: number, x?: number, y?: number) => {
      const next = value === undefined ? undefined : Math.max(minimum, Math.min(value, maximum))
      if (zoom === next) return
      const pane = stage.current!
      const bounds = pane.getBoundingClientRect()
      const frame = original.current!.getBoundingClientRect()
      const left = x ?? bounds.left + pane.clientWidth / 2
      const top = y ?? bounds.top + pane.clientHeight / 2
      anchor.current = {
        x: (left - frame.left) / scale,
        y: (top - frame.top) / scale,
        left: left - bounds.left,
        top: top - bounds.top,
      }
      setZoom(next)
    },
    [minimum, maximum, zoom, scale],
  )

  useLayoutEffect(() => {
    const point = anchor.current
    if (!point) return
    stage.current!.scrollTo(point.x * scale - point.left, point.y * scale - point.top)
    anchor.current = null
  }, [scale, zoom])

  useLayoutEffect(() => {
    const pane = stage.current!
    function wheel(event: WheelEvent) {
      if (event.ctrlKey || event.metaKey || !event.deltaY) return
      event.preventDefault()
      change(scale * (event.deltaY < 0 ? 1.2 : 1 / 1.2), event.clientX, event.clientY)
    }
    function key(event: KeyboardEvent) {
      if (!canUseShortcut(event) || event.ctrlKey || event.metaKey) return
      if (event.key.toLowerCase() !== 'z') return
      event.preventDefault()
      change(zoom === 1 ? undefined : 1)
    }
    pane.addEventListener('wheel', wheel, { passive: false })
    window.addEventListener('keydown', key)
    return () => {
      pane.removeEventListener('wheel', wheel)
      window.removeEventListener('keydown', key)
    }
  }, [change, scale, zoom])

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 text-sm text-secondary">
          {item.name} · {item.width} × {item.height}
        </p>
        <div className="flex flex-wrap items-center gap-1">
          <Button
            size="sm"
            variant={zoom === undefined ? 'soft' : 'ghost'}
            aria-pressed={zoom === undefined}
            onClick={() => change()}
          >
            <Maximize />
            Fit
          </Button>
          <Button
            size="sm"
            variant={zoom === 1 ? 'soft' : 'ghost'}
            aria-pressed={zoom === 1}
            onClick={() => change(1)}
          >
            1:1 <kbd>Z</kbd>
          </Button>
          <Button
            size="icon"
            variant="outline"
            aria-label="Zoom out"
            disabled={scale <= minimum}
            onClick={() => change(scale / 1.25)}
          >
            <Minus />
          </Button>
          <span className="w-14 text-center font-mono text-xs">{Math.round(scale * 100)}%</span>
          <Button
            size="icon"
            variant="outline"
            aria-label="Zoom in"
            disabled={scale >= maximum}
            onClick={() => change(scale * 1.25)}
          >
            <Plus />
          </Button>
        </div>
      </div>
      <div
        ref={stage}
        role="region"
        aria-label="Image viewer"
        tabIndex={0}
        style={{ aspectRatio: item.width + ' / ' + item.height }}
        className="flex w-full min-h-56 max-h-[55dvh] cursor-grab overflow-auto rounded-md bg-muted select-none active:cursor-grabbing sm:h-[clamp(16rem,55dvh,48rem)]"
        onKeyDown={(event) => {
          if (event.key.startsWith('Arrow')) event.stopPropagation()
        }}
        onPointerDown={(event) => {
          if (event.button !== 0 || event.pointerType === 'touch') return
          const pane = event.currentTarget
          pane.setPointerCapture(event.pointerId)
          drag.current = { x: pane.scrollLeft + event.clientX, y: pane.scrollTop + event.clientY }
        }}
        onLostPointerCapture={() => {
          drag.current = null
        }}
        onPointerMove={(event) => {
          const start = drag.current
          if (start) event.currentTarget.scrollTo(start.x - event.clientX, start.y - event.clientY)
        }}
      >
        <div
          className="relative m-auto shrink-0"
          style={{ width: item.width * scale, height: item.height * scale }}
        >
          <img
            ref={original}
            className="block size-full max-w-none"
            alt={'Review image · ' + item.name}
            draggable={false}
            onLoad={(event) => {
              const { naturalWidth, naturalHeight } = event.currentTarget
              onLoad(
                naturalWidth === item.width && naturalHeight === item.height ? 'ready' : 'error',
              )
            }}
            onError={() => onLoad('error')}
          />
          {children}
        </div>
      </div>
      <p className="text-xs text-secondary">
        Scroll to zoom. Drag or use arrow keys to pan. <kbd>Z</kbd> toggles fit and actual size.
      </p>
    </div>
  )
}
