import type { Sample } from '@/model'
import { development, practice } from './examples'
import { figures, sizes } from './figures'

export const sample: Sample = {
  project: 'Energy analyst',
  population: 'Fictional energy questions',
  ...sizes,
  development,
  practice,
  reports: [
    {
      id: 'evidence',
      name: 'Unsupported answer',
      exampleId: 'dev-042',
      judge: 'Evidence judge v2.1',
      rubric: {
        version: 'v1.3',
        rule: 'Fail if no tool result supports the reported value and unit. A correct number alone is insufficient.',
      },
      ...figures.evidence,
    },
    {
      id: 'unit',
      name: 'Misleading unit',
      exampleId: 'dev-058',
      judge: 'Unit judge v1.4',
      rubric: {
        version: 'v1.1',
        rule: 'Fail if the answer changes the meaning of the returned unit. Accept equivalent units only with a correct conversion.',
      },
      ...figures.unit,
    },
    {
      id: 'tool',
      name: 'Tool error',
      exampleId: 'dev-043',
      check: {
        callId: '1',
        verdict: 'Fail',
        reason: 'The first query failed. The retry succeeded, so the final answer can still pass.',
      },
      judge: 'Tool check v1.0',
      rubric: {
        version: 'v1.0',
        rule: 'Flag any failed tool call, even if a later call succeeds. This check is independent of answer quality.',
      },
      ...figures.tool,
    },
  ],
}
