import type { Ref } from 'react'
import { Button } from '@/components/ui/button'
import { focusIfLost } from '@/components/utils'

export function ReadError({
  ref,
  heading,
  message,
  retry,
  focusRetry,
  children,
}: {
  ref?: Ref<HTMLParagraphElement>
  heading?: string
  message?: string
  retry?: () => void
  focusRetry?: boolean
  children: string
}) {
  const focusButton = retry && (heading || focusRetry)
  return (
    <>
      {heading && <h1>{heading}</h1>}
      <p role="alert" ref={focusButton ? undefined : ref} tabIndex={-1}>
        {message ?? children}
      </p>
      {retry && (
        <Button ref={focusButton ? focusIfLost : undefined} onClick={retry}>
          Try again
        </Button>
      )}
    </>
  )
}
