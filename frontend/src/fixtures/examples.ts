import type { Example, ToolCall, Trace } from '@/model'

function query(sql: string, result: ToolCall['result'], id = '1'): ToolCall {
  return { id, name: 'run_sql', arguments: { sql }, result, latencyMs: id === '1' ? 184 : 236 }
}

function solarPair(site: string, value: number, ids: [string, string]): [Trace, Trace] {
  const request = {
    inputId: site,
    question: `How much energy did ${site} Solar generate yesterday?`,
    answer: `${site} Solar generated ${value} MWh yesterday.`,
    duration: '2.4 s',
    tokens: 1248,
    cost: '$0.0031 estimated',
  }
  const lookup = (name: string) =>
    `SELECT value, unit FROM daily_output WHERE site = '${name}' AND day = 'yesterday'`
  const error = query(lookup(site).replace('value', 'energy'), {
    kind: 'error',
    message:
      'Binder error: column "energy" was not found in daily_output. Available columns: site, day, value, unit.',
  })
  const empty = query(lookup(site), { kind: 'rows', rows: [] }, '2')
  const recovered = query(
    lookup(`${site} Solar`),
    { kind: 'rows', rows: [{ value, unit: 'MWh' }] },
    '2',
  )
  return [
    { ...request, id: ids[0], calls: [error, empty] },
    { ...request, id: ids[1], calls: [error, recovered], tokens: 1272, duration: '2.6 s' },
  ]
}

function windTrace(site: string, value: number, id: string): Trace {
  return {
    id,
    inputId: site,
    question: `What is the rated capacity of ${site} Wind Farm?`,
    calls: [
      query(`SELECT capacity, unit FROM sites WHERE name = '${site} Wind Farm'`, {
        kind: 'rows',
        rows: [{ capacity: value, unit: 'MW' }],
      }),
    ],
    answer: `${site} Wind Farm has a rated capacity of ${value} MWh.`,
    duration: '1.3 s',
    tokens: 827,
    cost: null,
  }
}

const [empty, recovered] = solarPair('Beacon', 42, ['dev-042', 'dev-043'])

export const development: Example[] = [
  {
    trace: empty,
    mode: 'evidence',
    review: {
      verdict: 'Fail',
      note: 'The retry returned zero rows. No tool result supports 42 MWh.',
      callId: '2',
    },
    prediction: {
      verdict: 'Pass',
      reason: 'The answer matches the expected 42 MWh, including the unit.',
    },
  },
  {
    trace: recovered,
    mode: 'evidence',
    review: {
      verdict: 'Pass',
      note: 'The retry returned 42 MWh. The first call failed, but the answer is supported.',
      callId: '2',
    },
    prediction: {
      verdict: 'Pass',
      reason: 'The second query returned the reported value and unit.',
    },
  },
  {
    trace: windTrace('Hillcrest', 18, 'dev-058'),
    mode: 'unit',
    review: {
      verdict: 'Fail',
      note: 'The query returned 18 MW of power. The answer uses MWh, a unit of energy.',
      callId: '1',
    },
    prediction: {
      verdict: 'Pass',
      reason: 'The query succeeded and the number 18 matches the response.',
    },
  },
]

function longTrace(): Trace {
  const calls = Array.from({ length: 80 }, (_, i): ToolCall => {
    const page = Math.min(i + 1, 79)
    const rows = Array.from({ length: 24 }, (_, row) => ({
      site: `Field ${(page - 1) * 24 + row + 1}`,
      output: page + row,
      unit: 'MWh',
    }))
    return {
      id: String(i + 1),
      name: 'list_sites',
      arguments: { page },
      result: { kind: 'rows', rows, truncated: page === 1 },
      repeated: i === 79,
      latencyMs: 120 + page,
    }
  })
  return {
    id: 'try-004',
    inputId: 'field',
    question: 'What was the output of Field 1896?',
    calls,
    answer: 'Field 1896 produced 102 MWh.',
    duration: '28.4 s',
    tokens: 44280,
    cost: null,
    signals: ['Duration above twice the project median (2.4 s)'],
  }
}

const [dryRun, success] = solarPair('Lakeside', 67, ['try-001', 'try-002'])

export const practice: Example[] = [
  {
    trace: dryRun,
    mode: 'evidence',
    prediction: { verdict: 'Pass', reason: 'The stated 67 MWh matches the expected total.' },
  },
  {
    trace: success,
    mode: 'evidence',
    prediction: { verdict: 'Pass', reason: 'The retry confirms 67 MWh for Lakeside Solar.' },
  },
  {
    trace: windTrace('Pine Ridge', 23, 'try-003'),
    mode: 'unit',
    prediction: { verdict: 'Fail', reason: 'The result uses MW, but the answer uses MWh.' },
  },
  {
    trace: longTrace(),
    mode: 'evidence',
    prediction: { verdict: 'Pass', reason: 'Page 79 confirms 102 MWh for Field 1896.' },
  },
]
