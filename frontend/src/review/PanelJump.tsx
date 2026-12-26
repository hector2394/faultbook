import { ArrowDown, ArrowUp } from 'lucide-react'
import { focusPanel } from '@/components/utils'

export function PanelJump({ to, children }: { to: 'review-panel' | 'evidence'; children: string }) {
  const Icon = to === 'evidence' ? ArrowUp : ArrowDown
  return (
    <button
      type="button"
      aria-controls={to}
      className="inline-flex min-h-8 items-center gap-1 rounded text-[13px] font-medium text-link hover:underline lg:hidden"
      onClick={() => focusPanel(document.getElementById(to))}
    >
      {children} <Icon className="size-3.5" aria-hidden="true" />
    </button>
  )
}
