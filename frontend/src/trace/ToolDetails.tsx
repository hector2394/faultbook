import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import type { ToolCall, ToolResult } from '@/model'

export function resultLabel(result: ToolResult) {
  switch (result.kind) {
    case 'error':
      return 'Error'
    case 'missing':
      return 'No result'
    case 'text':
      return result.truncated ? 'Truncated' : 'Success'
    case 'rows':
      return result.rows.length === 1 ? '1 row' : `${result.rows.length} rows`
  }
}

function renderResult(result: ToolResult) {
  switch (result.kind) {
    case 'error':
      return result.message
    case 'missing':
      return 'No tool response recorded.'
    case 'text':
      return result.text
    case 'rows':
      return JSON.stringify(result.rows, null, 2)
  }
}

export function CodeBlock({ title, text }: { title: string; text: string }) {
  const [copy, setCopy] = useState<'Copy' | 'Copied' | 'Select the text to copy manually'>('Copy')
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
        tabIndex={0}
        role="group"
        aria-label={title}
        className="max-h-64 overflow-auto whitespace-pre-wrap rounded-md border bg-muted px-3 py-2.5 text-[13px] leading-5 [overflow-wrap:anywhere]"
      >
        {text}
      </pre>
      <span role="status" className={copy.startsWith('Select') ? 'text-danger' : 'sr-only'}>
        {copy !== 'Copy' && copy}
      </span>
    </div>
  )
}

export function ToolDetails({ call }: { call: ToolCall }) {
  return (
    <div className="space-y-2 border-t px-4 pb-4 pt-2">
      <CodeBlock title="Arguments" text={JSON.stringify(call.arguments, null, 2)} />
      <CodeBlock title="Tool result" text={renderResult(call.result)} />
    </div>
  )
}
