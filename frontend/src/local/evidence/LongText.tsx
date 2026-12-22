const longText = 1500

export function LongText({ text }: { text: string }) {
  return (
    <pre
      className="max-h-96 overflow-auto font-mono whitespace-pre-wrap [overflow-wrap:anywhere]"
      // Keyboard users can only scroll a box that takes focus.
      tabIndex={text.length > longText ? 0 : undefined}
    >
      {text === '' ? 'Empty text' : text}
    </pre>
  )
}
