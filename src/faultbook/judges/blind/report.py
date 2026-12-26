from typing import Literal

from pydantic import BaseModel, Field

from faultbook.judges.checks import Strict
from faultbook.review.models import Text
from faultbook.stats.intervals import Assessment, Proportion, exact, minimum_class_size
from faultbook.stats.scoring import Calibration, Counts, HumanEstimate, Observation, Sample


class BlindPlan(Strict):
    population: Text
    sampling: Text
    selection: Literal["batch", "random"]
    miss_limit: float = Field(ge=0, le=1)
    false_alarm_limit: float = Field(ge=0, le=1)


class Comparator(BaseModel):
    name: Literal["Always flag", "Always clear"]
    misses: Proportion
    false_alarms: Proportion


class BlindReport(BaseModel):
    counts: Counts
    calibration: Calibration
    flagged: Proportion
    misses: Assessment
    false_alarms: Assessment
    miss_guidance: str
    alarm_guidance: str
    limitation: str | None
    human: HumanEstimate | None
    comparators: list[Comparator]


def _guide(result: Assessment, limit: float) -> str:
    if not result.rate.total:
        return "No paired examples in this class, so its error rate is unknown."
    if result.interval is None:
        return "These pairs alone cannot show whether the judge meets the limit."
    if result.decision == "meets":
        return "The upper bound is at or below the limit."
    if result.decision == "exceeds":
        return "Even the lower bound is above the limit."
    if limit == 0:
        return "A finite sample cannot establish a zero error rate."
    best = exact(Proportion(0, result.rate.total))
    if best is not None and best.high > limit:
        return "Even zero errors in this many examples would leave the limit inconclusive."
    return "The interval includes the limit and higher error rates."


def _limitation(sample: Sample, misses: Assessment, alarms: Assessment) -> str | None:
    counts = sample.counts
    if counts.valid != counts.requested or counts.deferred or counts.unreviewed:
        return "Incomplete pairs. Rates describe only the completed pairs."
    if sample.selection != "random":
        return "No random draw was confirmed. Rates describe these inputs only."
    if not misses.rate.total or not alarms.rate.total:
        return "One class has no examples, so its error rate is unknown."
    return None


def summarize(plan: BlindPlan, rows: tuple[Observation, ...]) -> BlindReport:
    if not rows:
        raise ValueError("A blind test needs at least one input")
    sample = Sample(rows, selection=plan.selection, independent_labels=True)
    misses, alarms = sample.errors(plan.miss_limit, plan.false_alarm_limit)
    failures, passes = misses.rate.total, alarms.rate.total
    return BlindReport(
        counts=sample.counts,
        calibration=sample.calibration,
        flagged=sample.raw,
        misses=misses,
        false_alarms=alarms,
        miss_guidance=_guide(misses, plan.miss_limit),
        alarm_guidance=_guide(alarms, plan.false_alarm_limit),
        limitation=_limitation(sample, misses, alarms),
        human=sample.human_estimate(),
        comparators=[
            Comparator(
                name="Always flag",
                misses=Proportion(0, failures),
                false_alarms=Proportion(passes, passes),
            ),
            Comparator(
                name="Always clear",
                misses=Proportion(failures, failures),
                false_alarms=Proportion(0, passes),
            ),
        ],
    )


class Overlap(BaseModel):
    both: int
    first_only: int
    second_only: int
    neither: int
    total: int


class SharedReport(BaseModel):
    coverage: Overlap
    deferred: Overlap
    misses: Overlap
    false_alarms: Overlap


def _overlap(pairs: list[tuple[bool, bool]]) -> Overlap:
    return Overlap(
        both=pairs.count((True, True)),
        first_only=pairs.count((True, False)),
        second_only=pairs.count((False, True)),
        neither=pairs.count((False, False)),
        total=len(pairs),
    )


def shared_report(first: tuple[Observation, ...], second: tuple[Observation, ...]) -> SharedReport:
    coverage: list[tuple[bool, bool]] = []
    deferred: list[tuple[bool, bool]] = []
    misses: list[tuple[bool, bool]] = []
    alarms: list[tuple[bool, bool]] = []
    for a, b in zip(first, second, strict=True):
        if a.input_id != b.input_id or a.human != b.human or not a.human:
            raise ValueError("Both judges need the same inputs and final labels.")
        scored = (a.judge in ("pass", "fail"), b.judge in ("pass", "fail"))
        coverage.append(scored)
        if a.human == "defer":
            deferred.append(scored)
        elif all(scored):
            errors = misses if a.human == "fail" else alarms
            errors.append((a.judge != a.human, b.judge != a.human))
    return SharedReport(
        coverage=_overlap(coverage),
        deferred=_overlap(deferred),
        misses=_overlap(misses),
        false_alarms=_overlap(alarms),
    )


class PlanningLimits(Strict):
    miss_limit: float = Field(ge=0, le=1)
    false_alarm_limit: float = Field(ge=0, le=1)
    available: int = Field(ge=0, le=2**53 - 1)


class SamplePlan(BaseModel):
    failures: int | Literal["infinite", "too_large"]
    passes: int | Literal["infinite", "too_large"]
    fits: bool


def plan_sample(limits: PlanningLimits) -> SamplePlan:
    failures = minimum_class_size(limits.miss_limit)
    passes = minimum_class_size(limits.false_alarm_limit)
    return SamplePlan(
        failures=failures,
        passes=passes,
        fits=isinstance(failures, int)
        and isinstance(passes, int)
        and failures + passes <= limits.available,
    )
