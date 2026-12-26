import { X } from 'lucide-react'
import { Dialog as Primitive } from 'radix-ui'
import type { ComponentProps } from 'react'
import { cn } from '@/components/utils'
import { Button } from './button'

export const Dialog = Primitive.Root
export const DialogClose = Primitive.Close
export const DialogTrigger = Primitive.Trigger
export const DialogDescription = Primitive.Description
export const DialogTitle = Primitive.Title

export function DialogContent({
  children,
  className,
  ...props
}: ComponentProps<typeof Primitive.Content>) {
  return (
    <Primitive.Portal>
      <Primitive.Overlay className="fixed inset-0 z-40 bg-slate-950/35" />
      <Primitive.Content
        data-slot="dialog-content"
        className={cn(
          'fixed inset-x-[16px] top-1/2 z-50 mx-auto max-h-[85dvh] max-w-md -translate-y-1/2 overflow-auto rounded-xl border bg-background p-[24px] shadow-xl',
          className,
        )}
        {...props}
      >
        {children}
        <Primitive.Close asChild>
          <Button
            aria-label="Close dialog"
            variant="ghost"
            size="icon"
            className="absolute right-3 top-3"
          >
            <X />
          </Button>
        </Primitive.Close>
      </Primitive.Content>
    </Primitive.Portal>
  )
}
