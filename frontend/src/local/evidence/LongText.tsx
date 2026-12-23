import { useEffect, useRef, useState } from 'react'

export function LongText({ text }: { text: string }) {
  const box = useRef<HTMLPreElement>(null)
  const [scrolls, setScrolls] = useState(false)

  useEffect(() => {
    const element = box.current
    if (!element) return
    const observer = new ResizeObserver(() =>
      setScrolls(element.scrollHeight > element.clientHeight),
    )
    observer.observe(element)
    return () => observer.disconnect()
  }, [text])

  return (
    <pre
      ref={box}
      className="max-h-96 overflow-auto font-mono whitespace-pre-wrap [overflow-wrap:anywhere]"
      // Keyboard users can only scroll a box that takes focus.
      tabIndex={scrolls ? 0 : undefined}
    >
      {text === '' ? 'Empty text' : text}
    </pre>
  )
}
