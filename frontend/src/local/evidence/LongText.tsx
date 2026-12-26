import { watchOverflow } from '@/components/utils'

export function LongText({ text }: { text: string }) {
  return (
    <pre
      ref={watchOverflow}
      className="max-h-96 overflow-auto font-mono whitespace-pre-wrap [overflow-wrap:anywhere]"
    >
      {text === '' ? 'Empty text' : text}
    </pre>
  )
}
