from __future__ import annotations

from collections.abc import Mapping
from dataclasses import KW_ONLY, dataclass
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
    _: KW_ONLY
    plan: StudyPlan | None = None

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
    def simulated(
        cls, trials: int, returned: int, covered: int, *, plan: StudyPlan | None = None
    ) -> Evidence:
        if trials <= 0 or returned > trials:
            raise ValueError("Invalid simulation size")
        counts = Proportion(covered, returned)
        return cls(returned / trials, counts.value, counts, plan=plan)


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
            return self.min_returns is None and self.max_standard_error is None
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
    """Freeze sizes and requirements. Omit fixed_failures for random calibration."""

    requirements: Mapping[str, Requirement]
    _: KW_ONLY
    calibration_size: int | None = None
    target_size: int | None = None
    fixed_failures: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "requirements", MappingProxyType(dict(self.requirements)))
        if (
            self.calibration_size is None
            and self.target_size is None
            and self.fixed_failures is None
        ):
            return
        if type(self.calibration_size) is not int or self.calibration_size < 1:
            raise ValueError("Specify a positive calibration size")
        if type(self.target_size) is not int or self.target_size < 1:
            raise ValueError("Specify a positive target size")
        if self.fixed_failures is not None and (
            type(self.fixed_failures) is not int
            or not 0 < self.fixed_failures < self.calibration_size
        ):
            raise ValueError("A stratified calibration needs both failures and passes")


@dataclass(frozen=True)
class Study:
    requirements: Mapping[str, Requirement]
    evidence: Mapping[str, Evidence]

    def __post_init__(self) -> None:
        object.__setattr__(self, "requirements", MappingProxyType(dict(self.requirements)))
        object.__setattr__(self, "evidence", MappingProxyType(dict(self.evidence)))

    def supports_correction(self) -> bool:
        """Check scenario coverage. The report also checks the plan and observed samples."""
        if not self.requirements or self.requirements.keys() != self.evidence.keys():
            return False
        return all(rule.met(self.evidence[name]) for name, rule in self.requirements.items())


@dataclass(frozen=True)
class Report:
    raw: Proportion
    estimate: Estimate | None
    reason: str | None


@dataclass(frozen=True)
class _SampleDesign:
    calibration_size: int
    target_size: int
    fixed_failures: int | None

    def matches(self, plan: StudyPlan) -> bool:
        return (
            self.calibration_size == plan.calibration_size
            and self.target_size == plan.target_size
            and self.fixed_failures == plan.fixed_failures
        )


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
    reason = _ineligible(calibration, target, raw, current=current, transferable=transferable)
    if reason:
        return Report(raw, None, reason)
    rates = calibration.calibration
    trial = screen(rates, raw)
    if trial.reason:
        return Report(raw, None, trial.reason)
    fixed_failures = rates.sensitivity.total if calibration.selection == "stratified" else None
    observed = _SampleDesign(len(calibration.rows), raw.total, fixed_failures)
    reason = _unsupported_design(study, plan, observed)
    if reason:
        return Report(raw, None, reason)
    return Report(raw, trial.reference, None)


def _ineligible(
    calibration: Sample, target: Sample, raw: Proportion, *, current: bool, transferable: bool
) -> str | None:
    if not current:
        return "stale validation"
    if not transferable:
        return "nontransferable error rates"
    if not calibration.can_validate:
        return "unsupported calibration"
    if target.selection != "random":
        return "unrepresentative target"
    if calibration.inputs & target.inputs:
        return "shared inputs"
    if raw.total != len(target.rows):
        return "omitted predictions"
    return None


def _unsupported_design(
    study: Study | None,
    plan: StudyPlan | None,
    observed: _SampleDesign,
) -> str | None:
    if not study or not study.supports_correction():
        return "coverage unsupported"
    if plan is None:
        return "missing study plan"
    if study.requirements != plan.requirements:
        return "study plan mismatch"
    if plan.calibration_size is None:
        return "missing sample sizes"
    if not observed.matches(plan):
        return "sample design mismatch"
    if any(result.plan != plan for result in study.evidence.values()):
        return "coverage plan mismatch"
    return None
