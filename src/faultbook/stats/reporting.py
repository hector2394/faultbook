from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite, sqrt
from types import MappingProxyType

from faultbook.stats.adjustment import Estimate, screen
from faultbook.stats.intervals import Proportion, exact
from faultbook.stats.scoring import Sample


@dataclass(frozen=True)
class Evidence:
    returned_fraction: float
    coverage: float | None
    simulated_coverage: Proportion | None = None

    def __post_init__(self) -> None:
        if not 0 <= self.returned_fraction <= 1:
            raise ValueError("Invalid fraction returned")
        if (self.coverage is None) != (self.returned_fraction == 0):
            raise ValueError("Coverage is defined only among returns")
        if self.coverage is not None and not 0 <= self.coverage <= 1:
            raise ValueError("Invalid coverage")
        if self.simulated_coverage is not None and self.simulated_coverage.value != self.coverage:
            raise ValueError("Coverage disagrees with the simulation counts")

    @classmethod
    def simulated(cls, trials: int, returned: int, covered: int) -> Evidence:
        if trials <= 0 or returned > trials:
            raise ValueError("Invalid simulation size")
        counts = Proportion(covered, returned)
        return cls(returned / trials, counts.value, counts)


@dataclass(frozen=True)
class Requirement:
    minimum: float
    min_returns: int | None = None
    max_standard_error: float | None = None

    def __post_init__(self) -> None:
        if not 0 < self.minimum <= 1:
            raise ValueError("Specify a positive coverage target up to one")
        if self.min_returns is not None and self.min_returns <= 0:
            raise ValueError("The minimum number of returns must be positive")
        error = self.max_standard_error
        if error is not None and (not isfinite(error) or error <= 0):
            raise ValueError("The maximum standard error must be finite and positive")

    def met(self, evidence: Evidence) -> bool:
        if evidence.coverage is None or evidence.coverage < self.minimum:
            return False
        counts = evidence.simulated_coverage
        if counts is None:
            return True
        if self.min_returns is None or self.max_standard_error is None:
            return False
        if counts.total < self.min_returns or not counts.total:
            return False
        bounds = exact(counts)
        return (
            sqrt(0.25 / counts.total) <= self.max_standard_error
            and bounds is not None
            and bounds.low >= self.minimum
        )


@dataclass(frozen=True)
class StudyPlan:
    """Snapshot the scenario requirements before collecting validation evidence."""

    requirements: Mapping[str, Requirement]

    def __post_init__(self) -> None:
        object.__setattr__(self, "requirements", MappingProxyType(dict(self.requirements)))


@dataclass(frozen=True)
class Study:
    requirements: Mapping[str, Requirement]
    evidence: Mapping[str, Evidence]

    def __post_init__(self) -> None:
        object.__setattr__(self, "requirements", MappingProxyType(dict(self.requirements)))
        object.__setattr__(self, "evidence", MappingProxyType(dict(self.evidence)))

    def supports_correction(self) -> bool:
        if not self.requirements or self.requirements.keys() != self.evidence.keys():
            return False
        return all(rule.met(self.evidence[name]) for name, rule in self.requirements.items())


@dataclass(frozen=True)
class Report:
    raw: Proportion
    estimate: Estimate | None
    reason: str | None


def report(
    calibration: Sample,
    target: Sample,
    *,
    current: bool,
    transferable: bool,
    study: Study | None = None,
    plan: StudyPlan | None = None,
) -> Report:
    raw = target.raw
    if not current:
        return Report(raw, None, "stale validation")
    if not transferable:
        return Report(raw, None, "nontransferable error rates")
    if not calibration.can_validate:
        return Report(raw, None, "unsupported calibration")
    if target.selection != "random":
        return Report(raw, None, "unrepresentative target")
    if calibration.inputs & target.inputs:
        return Report(raw, None, "shared inputs")
    if raw.total != len(target.rows):
        return Report(raw, None, "omitted predictions")
    trial = screen(calibration.calibration, raw)
    if trial.reason:
        return Report(raw, None, trial.reason)
    if not study or not study.supports_correction():
        return Report(raw, None, "coverage unsupported")
    if plan is None:
        return Report(raw, None, "missing study plan")
    if study.requirements != plan.requirements:
        return Report(raw, None, "study plan mismatch")
    return Report(raw, trial.reference, None)
