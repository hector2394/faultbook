import type { Sample } from '@/model'
import { development, practice } from './examples'

const fullValidation = {
  requested: 100,
  valid: 100,
  missing: 0,
  failed: 0,
  deferred: 0,
  exclusions: 'All 100 independent inputs have a human label and a valid verdict.',
}

export const sample: Sample = {
  project: 'Energy analyst',
  population: 'Fictional energy questions',
  rateSize: 400,
  humanSize: 100,
  freshSize: 50,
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
      validation: {
        requested: 100,
        valid: 96,
        missing: 3,
        failed: 1,
        deferred: 0,
        exclusions:
          'Three empty replies and one invalid verdict all came from failed lookups. Only paired verdicts count toward the error rates.',
        rates: [
          {
            name: 'Misses',
            count: 4,
            total: 20,
            rate: 20,
            lower: 5.7,
            upper: 43.7,
            limit: 15,
            conclusion: 'Inconclusive',
          },
          {
            name: 'False alarms',
            count: 3,
            total: 76,
            rate: 3.9,
            lower: 0.8,
            upper: 11.1,
            limit: 12,
            conclusion: 'Meets limit',
          },
        ],
      },
      population: {
        flagged: 72,
        raw: 18,
        human: { count: 19, rate: 19, lower: 12.5, upper: 27.8, width: 15.3 },
        fresh: { count: 9, rate: 18 },
        withheld:
          'The miss interval crosses the 15% limit. All four unavailable verdicts came from failed lookups. An independent sample with more labeled failures would help.',
      },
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
      validation: {
        ...fullValidation,
        rates: [
          {
            name: 'Misses',
            count: 6,
            total: 10,
            rate: 60,
            lower: 26.2,
            upper: 87.8,
            limit: 20,
            conclusion: 'Exceeds limit',
          },
          {
            name: 'False alarms',
            count: 1,
            total: 90,
            rate: 1.1,
            lower: 0.03,
            upper: 6,
            limit: 10,
            conclusion: 'Meets limit',
          },
        ],
      },
      population: {
        flagged: 24,
        raw: 6,
        human: { count: 12, rate: 12, lower: 7, upper: 19.8, width: 12.8 },
        fresh: { count: 7, rate: 14 },
        withheld:
          'The judge missed six of ten unit errors. Its miss interval is entirely above the preset limit. Revise the unit rule and validate on independent inputs.',
      },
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
      validation: {
        ...fullValidation,
        rates: [
          {
            name: 'Misses',
            count: 0,
            total: 32,
            rate: 0,
            lower: 0,
            upper: 10.9,
            limit: 12,
            conclusion: 'Meets limit',
          },
          {
            name: 'False alarms',
            count: 0,
            total: 68,
            rate: 0,
            lower: 0,
            upper: 5.3,
            limit: 8,
            conclusion: 'Meets limit',
          },
        ],
      },
      population: {
        flagged: 128,
        raw: 32,
        human: { count: 32, rate: 32, lower: 23.7, upper: 41.7, width: 18 },
        fresh: { count: 16, rate: 32 },
        withheld:
          'Both limits are met. The rate sample uses a different tool version. Validate that version before adjusting the rate.',
      },
    },
  ],
}
