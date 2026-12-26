// Rebuild with uv run --locked python -m scripts.demo_reports
import type { ModeId, Report } from '@/model'

export const sizes = {"rateSize": 400, "humanSize": 100, "freshSize": 50}
export const figures: Record<ModeId, Pick<Report, 'validation' | 'population'>> = {
  "evidence": {
    "validation": {
      "requested": 100,
      "valid": 96,
      "failed": 4,
      "missing": 0,
      "deferred": 0,
      "exclusions": "Three empty replies and one invalid verdict all came from failed lookups. Only paired verdicts count toward the error rates.",
      "rates": [
        {
          "name": "Misses",
          "count": 4,
          "total": 20,
          "rate": 20.0,
          "limit": 15,
          "conclusion": "Inconclusive"
        },
        {
          "name": "False alarms",
          "count": 3,
          "total": 76,
          "rate": 3.9,
          "limit": 12,
          "conclusion": "Inconclusive"
        }
      ]
    },
    "population": {
      "flagged": 72,
      "raw": 18.0,
      "human": {
        "count": 19,
        "rate": 19.0,
        "lower": 12.5,
        "upper": 27.8,
        "width": 15.3
      },
      "fresh": {
        "count": 9,
        "rate": 18.0
      },
      "withheld": "All four failed verdicts came from failed lookups. Check those omissions before drawing conclusions about either error rate."
    }
  },
  "unit": {
    "validation": {
      "requested": 100,
      "valid": 100,
      "failed": 0,
      "missing": 0,
      "deferred": 0,
      "exclusions": "All 100 inputs have an independent label and a valid verdict.",
      "rates": [
        {
          "name": "Misses",
          "count": 6,
          "total": 10,
          "rate": 60.0,
          "limit": 20,
          "conclusion": "Exceeds limit",
          "lower": 26.2,
          "upper": 87.8
        },
        {
          "name": "False alarms",
          "count": 1,
          "total": 90,
          "rate": 1.1,
          "limit": 10,
          "conclusion": "Meets limit",
          "lower": 0.03,
          "upper": 6.0
        }
      ]
    },
    "population": {
      "flagged": 24,
      "raw": 6.0,
      "human": {
        "count": 12,
        "rate": 12.0,
        "lower": 7.0,
        "upper": 19.8,
        "width": 12.8
      },
      "fresh": {
        "count": 7,
        "rate": 14.0
      },
      "withheld": "The judge missed 6 of 10 unit errors. The whole interval exceeds the limit. Revise the rule and test on new inputs."
    }
  },
  "tool": {
    "validation": {
      "requested": 100,
      "valid": 100,
      "failed": 0,
      "missing": 0,
      "deferred": 0,
      "exclusions": "All 100 inputs have an independent label and a valid verdict.",
      "rates": [
        {
          "name": "Misses",
          "count": 0,
          "total": 32,
          "rate": 0.0,
          "limit": 12,
          "conclusion": "Meets limit",
          "lower": 0,
          "upper": 10.9
        },
        {
          "name": "False alarms",
          "count": 0,
          "total": 68,
          "rate": 0.0,
          "limit": 8,
          "conclusion": "Meets limit",
          "lower": 0,
          "upper": 5.3
        }
      ]
    },
    "population": {
      "flagged": 128,
      "raw": 32.0,
      "human": {
        "count": 32,
        "rate": 32.0,
        "lower": 23.7,
        "upper": 41.7,
        "width": 18.0
      },
      "fresh": {
        "count": 16,
        "rate": 32.0
      },
      "withheld": "Both limits are met. The rate sample uses a different tool version. Validate that version before adjusting the rate."
    }
  }
}
