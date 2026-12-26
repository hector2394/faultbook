export function canUseShortcut(event: KeyboardEvent) {
  const target = event.target
  if (event.defaultPrevented || event.isComposing || event.altKey || event.repeat) return false
  if (
    target instanceof HTMLElement &&
    (target.isContentEditable ||
      target.closest('input, textarea, select, [role="textbox"], [role="combobox"]'))
  )
    return false
  return !document.querySelector('[role="dialog"], [role="menu"]')
}

export function moveBy(event: KeyboardEvent, horizontal = false) {
  const key = event.key.toLowerCase()
  if (key === 'j') return 1
  if (key === 'k') return -1
  if (
    event.target instanceof HTMLElement &&
    event.target.matches('pre, [role="region"][tabindex="0"]')
  )
    return 0
  if (key === 'arrowdown' || (horizontal && key === 'arrowright')) return 1
  if (key === 'arrowup' || (horizontal && key === 'arrowleft')) return -1
  return 0
}
