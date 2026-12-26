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
