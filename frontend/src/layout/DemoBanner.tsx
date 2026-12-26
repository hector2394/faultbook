import { href } from './navigation'
import { Help } from './Help'

declare const __VERSION__: string

const repository = 'https://github.com/hector2394/faultbook'
const wheel = `${repository}/releases/download/v${__VERSION__}/faultbook-${__VERSION__}-py3-none-any.whl`

export function DemoBanner({ practicing }: { practicing: boolean }) {
  return (
    <aside
      aria-label="About this demo"
      className="border-b bg-panel px-4 py-2.5 text-[13px] text-secondary sm:px-6"
    >
      <p>
        <strong className="font-medium text-foreground">
          Can you trust the judge that grades your AI agent?
        </strong>{' '}
        <a className="text-link underline font-medium" href={href('review', 'evidence', 'try-001')}>
          Try two runs yourself
        </a>
        .{' '}
        <a className="text-link underline" href={href('review', 'evidence', 'dev-042')}>
          See an answer the judge passed without evidence.
        </a>
      </p>
      <p className="mt-1 text-xs">
        All data here is fictional. On GitHub Pages, GitHub records visitors&apos; IP addresses.{' '}
        <Help area="demo" practicing={practicing} />
      </p>
      <details className="mt-1">
        <summary className="cursor-pointer text-link">Install or read the code</summary>
        <pre className="mt-2 whitespace-pre-wrap break-all rounded-md bg-muted p-3 text-xs text-foreground">
          {`uv tool install ${wheel}\nfaultbook ui`}
        </pre>
        <p className="mt-2">
          You need Python 3.12 or newer and uv.{' '}
          <a className="text-link underline" href={`${repository}#run-locally`}>
            Follow the example
          </a>{' '}
          or{' '}
          <a className="text-link underline" href={repository}>
            see the code on GitHub
          </a>
          .
        </p>
      </details>
    </aside>
  )
}
