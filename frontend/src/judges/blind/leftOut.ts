import type { components } from '@/local/openapi'

export function describeLeftOut({ seen, held, unusable }: components['schemas']['LeftOut']) {
  const reasons = [
    seen && `${seen} already seen or used`,
    held && `${held} in another failure mode's open test`,
    unusable && `${unusable} with conflicting evidence or no input ID or full input`,
  ].filter(Boolean)
  return reasons.length ? `Left out: ${reasons.join(', ')}.` : ''
}
