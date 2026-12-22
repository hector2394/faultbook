import type { components } from '@/local/openapi'

type Rule = components['schemas']['Settings']['rule']
export type Model = Extract<Rule, { check: 'model' }>['model']

export const models: Record<Model, string> = {
  'gpt-5.4-mini-2026-03-17': 'GPT-5.4 mini · $0.75 in, $4.50 out per million tokens',
  'gpt-5.4-2026-03-05': 'GPT-5.4 · $2.50 in, $15.00 out per million tokens',
}

const format = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 6,
})

/** Amounts are whole millionths of a dollar, so no fraction is lost in transit. */
export function dollars(amount: number) {
  return format.format(amount / 1_000_000)
}

export function parseDollars(value: FormDataEntryValue | null) {
  return Math.round(Number(value) * 1_000_000)
}
