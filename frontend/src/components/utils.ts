import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

// Keep disclosures and the call picker short. The expanded span shows the full name.
export function spanTitle(name: string | null) {
  const limit = 256
  if (!name || name.length <= limit) return name
  const boundary = new Intl.Segmenter().segment(name).containing(limit)!.index
  return name.slice(0, boundary) + '…'
}

export function focusPanel(panel: HTMLElement | null) {
  panel?.focus({ preventScroll: true })
  panel?.scrollIntoView({ block: 'start' })
}

export function focusIfLost(element: HTMLElement | null) {
  if (document.activeElement?.matches('body, main')) element?.focus()
}

export function keepFocusVisible(pane: HTMLElement | null) {
  if (!pane) return
  const observer = new ResizeObserver(() => {
    const active = document.activeElement
    if (active && pane.contains(active)) active.scrollIntoView({ block: 'nearest' })
  })
  observer.observe(pane)
  // The outer pane can keep shrinking after the list reaches its minimum height.
  if (pane.parentElement) observer.observe(pane.parentElement)
  return () => observer.disconnect()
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
