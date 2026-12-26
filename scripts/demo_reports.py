"""Rebuild the fictional report figures with the same scorer as blind tests."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from faultbook.stats.intervals import Assessment, Proportion
from faultbook.stats.reporting import report
from faultbook.stats.scoring import Label, Observation, Sample

RATE_SIZE = 400
HUMAN_SIZE = 100
FRESH_SIZE = 50
OUTPUT = Path(__file__).resolve().parents[1] / "frontend/src/fixtures/figures.ts"


@dataclass(frozen=True)
class Scenario:
    caught: int
    misses: int
    alarms: int
    cleared: int
    limits: tuple[int, int]
    flagged: int
    human: int
    fresh: int
    incomplete: bool = False
    changed_tool: bool = False

    def validation(self) -> Sample:
        groups: tuple[tuple[Label, Label, int], ...] = (
            ("fail", "fail", self.caught),
            ("fail", "pass", self.misses),
            ("pass", "fail", self.alarms),
            ("pass", "pass", self.cleared),
        )
        rows = [
            Observation(f"test-{human}-{judge}-{i}", human, judge)
            for human, judge, count in groups
            for i in range(count)
        ]
        if self.incomplete:
            rows.extend(Observation(f"empty-{i}", None, "empty") for i in range(3))
            rows.append(Observation("invalid", None, "invalid"))
        return Sample(tuple(rows), "random", independent_labels=True)


def percent(value: float) -> float:
    return round(100 * value, 2 if 0 < value < 0.001 else 1)


def rate(value: Proportion) -> float:
    if value.value is None:
        raise ValueError("Empty demo sample")
    return percent(value.value)


def error(name: str, score: Assessment, limit: int) -> dict[str, object]:
    decisions = {"meets": "Meets limit", "exceeds": "Exceeds limit", "inconclusive": "Inconclusive"}
    item: dict[str, object] = {
        "name": name,
        "count": score.rate.count,
        "total": score.rate.total,
        "rate": rate(score.rate),
        "limit": limit,
        "conclusion": decisions[score.decision],
    }
    if score.interval:
        item.update(lower=percent(score.interval.low), upper=percent(score.interval.high))
    return item


def figures(case: Scenario) -> dict[str, object]:
    test = case.validation()
    counts = test.counts
    miss, alarm = case.limits
    misses, alarms = test.errors(miss / 100, alarm / 100)
    target = Sample(
        tuple(
            Observation(f"target-{i}", None, "fail" if i < case.flagged else "pass")
            for i in range(RATE_SIZE)
        ),
        "random",
    )
    result = report(test, target, current=True, transferable=not case.changed_tool)
    baseline = Sample(
        tuple(
            Observation(f"human-{i}", "fail" if i < case.human else "pass", None)
            for i in range(HUMAN_SIZE)
        ),
        "random",
    ).human_estimate()
    if not baseline or not baseline.interval:
        raise ValueError("Missing human baseline")
    bounds = baseline.interval
    return {
        "validation": {
            "requested": counts.requested,
            "valid": counts.valid,
            "failed": counts.failed,
            "missing": counts.missing,
            "deferred": counts.deferred,
            "exclusions": (
                "Three empty replies and one invalid verdict all came from failed lookups. "
                "Only paired verdicts count toward the error rates."
                if counts.failed
                else f"All {counts.valid} inputs have an independent label and a valid verdict."
            ),
            "rates": [error("Misses", misses, miss), error("False alarms", alarms, alarm)],
        },
        "population": {
            "flagged": result.raw.count,
            "raw": rate(result.raw),
            "human": {
                "count": baseline.rate.count,
                "rate": rate(baseline.rate),
                "lower": percent(bounds.low),
                "upper": percent(bounds.high),
                "width": percent(bounds.width),
            },
            "fresh": {"count": case.fresh, "rate": rate(Proportion(case.fresh, FRESH_SIZE))},
            "withheld": withheld(result.reason, misses, alarms),
        },
    }


def withheld(reason: str | None, misses: Assessment, alarms: Assessment) -> str:
    if reason == "unsupported calibration":
        return (
            "All four failed verdicts came from failed lookups. "
            "Check those omissions before drawing conclusions about either error rate."
        )
    if misses.decision == "exceeds":
        return (
            f"The judge missed {misses.rate.count} of {misses.rate.total} unit errors. "
            "The whole interval exceeds the limit. Revise the rule and test on new inputs."
        )
    if reason == "nontransferable error rates" and misses.decision == alarms.decision == "meets":
        return (
            "Both limits are met. The rate sample uses a different tool version. "
            "Validate that version before adjusting the rate."
        )
    raise ValueError(f"Unexpected demo correction decision: {reason}")


def render() -> str:
    cases = {
        "evidence": Scenario(16, 4, 3, 73, (15, 12), 72, 19, 9, incomplete=True),
        "unit": Scenario(4, 6, 1, 89, (20, 10), 24, 12, 7),
        "tool": Scenario(32, 0, 0, 68, (12, 8), 128, 32, 16, changed_tool=True),
    }
    sizes = {"rateSize": RATE_SIZE, "humanSize": HUMAN_SIZE, "freshSize": FRESH_SIZE}
    reports = {key: figures(case) for key, case in cases.items()}
    return (
        "// Rebuild with uv run --locked python -m scripts.demo_reports\n"
        "import type { ModeId, Report } from '@/model'\n\n"
        f"export const sizes = {json.dumps(sizes)}\n"
        "export const figures: Record<ModeId, Pick<Report, 'validation' | 'population'>> = "
        f"{json.dumps(reports, indent=2)}\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    if parser.parse_args().check:
        if OUTPUT.read_text(encoding="utf-8") != render():
            raise SystemExit("Stale figures. Run uv run --locked python -m scripts.demo_reports")
    else:
        OUTPUT.write_text(render(), encoding="utf-8")
