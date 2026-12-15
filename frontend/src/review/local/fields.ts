import type { State, Save } from './session'

export type Props = {
  state: State
  save: Save
  busy: boolean
  dirty: (value: boolean) => void
}
export const control = 'mt-1 w-full rounded-md border bg-background px-3 py-2 text-sm font-normal'
