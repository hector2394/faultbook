export function canUseShortcut(event: KeyboardEvent) {
  const target = event.target
  if (event.defaultPrevented || event.isComposing || event.altKey || event.repeat) return false
  if (document.querySelector('[role="dialog"], [role="menu"]')) return false
  return !(
    target instanceof HTMLElement &&
    (target.isContentEditable ||
      target.closest('input, textarea, select, [role="textbox"], [role="combobox"]'))
  )
}
