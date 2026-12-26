import { watchOverflow } from '@/components/utils'

// WebKit can stop painting the tail of a long word. Extra breaks slow Firefox down.
const wordLimit = 2048

function wrapLongWords(text: string) {
  if (text.length <= wordLimit || !globalThis.CSS?.supports('-webkit-hyphens', 'none')) return text
  const parts: React.ReactNode[] = []
  let start = 0
  for (const match of text.matchAll(/[^ \r\n\t]+/g)) {
    const word = match[0]
    if (word.length <= wordLimit) continue
    const graphemes = new Intl.Segmenter().segment(word)
    for (let i = wordLimit; i < word.length; i += wordLimit) {
      const end = match.index + graphemes.containing(i)!.index
      if (end <= start) continue
      parts.push(text.slice(start, end), <wbr key={end} />)
      start = end
    }
  }
  if (!start) return text
  parts.push(text.slice(start))
  return parts
}

export function LongText({ text }: { text: string }) {
  return (
    <pre
      ref={watchOverflow}
      className="max-h-96 overflow-auto font-mono whitespace-pre-wrap [overflow-wrap:anywhere]"
    >
      {text === '' ? 'Empty text' : wrapLongWords(text)}
    </pre>
  )
}
