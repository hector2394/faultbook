import type { Match } from './display'

type Props = {
  matches: Match[]
  decisions?: Record<string, string>
  change: (decisions: Record<string, string>) => void
}

export function MatchReview({ matches, decisions = {}, change }: Props) {
  return (
    <section className="space-y-4">
      <h2>One or both files lack execution IDs</h2>
      <p className="max-w-prose text-body">
        Matching inputs can come from different runs. Count a separate execution or identify a
        replay for each row. Nothing changes until you confirm the import.
      </p>
      <ul className="panel divide-y bg-panel">
        {matches.map(({ id, question, candidates }) => (
          <li key={id} className="grid items-center gap-3 p-4 md:grid-cols-[1fr_minmax(16rem,40%)]">
            <div className="min-w-0 text-[13px] [overflow-wrap:anywhere]">
              <label htmlFor={'match-' + id} className="font-mono font-medium text-link">
                Match for {id}
              </label>
              <p className="mt-1 whitespace-pre-line text-body">{question}</p>
              <div id={'candidates-' + id} className="mt-2 space-y-1 text-xs text-secondary">
                {candidates.map((candidate, index) => (
                  <p key={candidate}>
                    Run {index + 1} · <code className="text-body">{candidate}</code>
                  </p>
                ))}
              </div>
            </div>
            <select
              id={'match-' + id}
              aria-describedby={'candidates-' + id}
              className="ingest-select min-w-0 w-full"
              required
              value={decisions[id] ?? ''}
              onChange={(event) => change({ ...decisions, [id]: event.target.value })}
            >
              <option value="">Choose a run…</option>
              {candidates.map((candidate, index) => (
                <option key={candidate} value={candidate}>
                  Replay of run {index + 1}
                </option>
              ))}
              <option value="separate">Separate execution</option>
            </select>
          </li>
        ))}
      </ul>
    </section>
  )
}
