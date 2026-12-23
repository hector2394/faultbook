import type { EvidenceValue } from '../api'
import { LongText } from './LongText'

export function EvidenceText({ value }: { value: EvidenceValue }) {
  return (
    <div className="space-y-1">
      <span className="badge capitalize">{value.kind}</span>
      <LongText text={value.text} />
      {value.truncated && <p className="text-warning">Some of this value is not shown.</p>}
    </div>
  )
}
