import { memo, useMemo, useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn, watchOverflow } from '@/components/utils'
import type { ToolCall, ToolResult } from '@/model'

function describeResult(result: ToolResult) {
  switch (result.kind) {
    case 'error':
      return { label: 'Error', text: () => result.message }
    case 'missing':
      return { label: 'No result', text: () => 'No tool response recorded.' }
    case 'text':
      return { label: result.truncated ? 'Truncated' : 'Success', text: () => result.text }
    case 'rows':
      return {
        label: result.rows.length === 1 ? '1 row' : `${result.rows.length} rows`,
        text: () => JSON.stringify(result.rows, null, 2),
      }
  }
}

export function resultLabel(result: ToolResult) {
  return describeResult(result).label
}

export function CodeBlock({ title, text }: { title: string; text: string }) {
  const [copy, setCopy] = useState<'Copy' | 'Copied' | 'Select the text to copy manually'>('Copy')
  // Thirteen lines already fill the box, so deferred layout cannot shift the next call.
  const tall = text.split('\n', 13).length === 13
  async function copyText() {
    try {
      await navigator.clipboard.writeText(text)
      setCopy('Copied')
    } catch {
      setCopy('Select the text to copy manually')
    }
  }
  return (
    <div className="min-w-0">
      <div className="mb-1 flex items-center justify-between gap-1 text-xs font-medium text-secondary">
        {title}
        <Button
          variant="ghost"
          size="icon"
          className="size-7"
          aria-label={`Copy ${title.toLowerCase()}`}
          onClick={copyText}
        >
          {copy === 'Copied' ? <Check /> : <Copy className="size-3.5" />}
        </Button>
      </div>
      <pre
        ref={tall ? undefined : watchOverflow}
        tabIndex={tall ? 0 : undefined}
        role="group"
        aria-label={title}
        className={cn(
          'max-h-64 overflow-auto whitespace-pre-wrap rounded-md border bg-muted px-3 py-2.5 text-[13px] leading-5 [overflow-wrap:anywhere]',
          tall && '[content-visibility:auto] [contain-intrinsic-block-size:auto_16rem]',
        )}
      >
        {text}
      </pre>
      <span role="status" className={copy.startsWith('Select') ? 'text-danger' : 'sr-only'}>
        {copy !== 'Copy' && copy}
      </span>
    </div>
  )
}

export const ToolDetails = memo(function ToolDetails({ call }: { call: ToolCall }) {
  const argsText = useMemo(() => JSON.stringify(call.arguments, null, 2), [call.arguments])
  const resultText = useMemo(() => describeResult(call.result).text(), [call.result])
  return (
    <div className="space-y-2 border-t px-4 pb-4 pt-2">
      <CodeBlock title="Arguments" text={argsText} />
      <CodeBlock title="Tool result" text={resultText} />
    </div>
  )
})
