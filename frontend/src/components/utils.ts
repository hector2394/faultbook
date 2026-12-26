import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

let overflow: ResizeObserver | undefined

// Keep the shared callback outside the ref so it can't retain the first trace.
function updateTabStops(entries: ResizeObserverEntry[]) {
  for (const { target } of entries) {
    if (target.scrollHeight > target.clientHeight || target.scrollWidth > target.clientWidth)
      target.setAttribute('tabindex', '0')
    else target.removeAttribute('tabindex')
  }
}

export function watchOverflow(box: HTMLPreElement | null) {
  if (!box) return
  overflow ??= new ResizeObserver(updateTabStops)
  overflow.observe(box)
  return () => overflow?.unobserve(box)
}
