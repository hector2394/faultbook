export function RunHelp({ kind, id }: { kind: 'item' | 'pair'; id: string }) {
  return (
    <details className="space-y-2 text-sm wrap-anywhere">
      <summary className="cursor-pointer text-link">
        Run {kind === 'pair' ? 'both inputs' : 'this input'} locally
      </summary>
      <p>
        In a terminal, use the same project and workspace as this app. Replace PROJECT and the
        program path. Use only a trusted program. It can read files, send data and incur charges.
      </p>
      <code className="block rounded bg-muted p-2 select-all">
        faultbook run --project PROJECT --{kind} {id} -- /path/to/program
      </code>
      <p>
        Confirm in the terminal. The program receives one input and its stable ID per call. Return
        one JSON object with a response, error or missing result. Refresh to see the new batch.
      </p>
    </details>
  )
}
