import { useEffect } from 'react'
import { canUseShortcut, moveBy } from '@/layout/keys'

const practiceActions: Record<string, string> = { p: 'pass', f: 'fail', d: 'defer', u: 'undo' }

export function useTraceKeys(
  position: number,
  move: (index: number) => boolean,
  toggleAll: () => void,
  practice = false,
) {
  useEffect(() => {
    // More keys can arrive before the browser delivers the hash change.
    let requested = position
    function onKey(event: KeyboardEvent) {
      if (!canUseShortcut(event) || event.ctrlKey || event.metaKey) return
      const step = moveBy(event, true)
      const key = event.key.toLowerCase()
      const action = practice && practiceActions[key]
      if (step) {
        const next = requested + step
        if (move(next)) requested = next
      } else if (key === 'e') toggleAll()
      else if (action) document.getElementById(action)?.click()
      else return
      event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [move, position, toggleAll, practice])
}
