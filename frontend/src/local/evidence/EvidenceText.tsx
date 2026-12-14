import type { EvidenceValue } from '../api'

export function EvidenceText({ value }: { value: EvidenceValue }) {
  return (
    <div className="space-y-1">
      <span className="badge capitalize">{value.kind}</span>
      <pre className="font-mono whitespace-pre-wrap [overflow-wrap:anywhere]">
        {value.text === '' ? 'Empty text' : value.text}
      </pre>
      {value.truncated && <p className="text-warning">Some of this value is not shown.</p>}
    </div>
  )
}
