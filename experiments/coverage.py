from dataclasses import dataclass
from math import comb, sqrt

from faultbook.stats.adjustment import screen
from faultbook.stats.intervals import Interval, Proportion, wilson
from faultbook.stats.scoring import Calibration

CLASS_SIZE = 40
LABELS = 2 * CLASS_SIZE


@dataclass(frozen=True)
class Scenario:
    sensitivity: float = 0.9
    specificity: float = 0.95
    prevalence: float = 0.1
    predictions: int = 100
    target_specificity: float | None = None

    @property
    def flag_probability(self) -> float:
        specificity = (
            self.specificity if self.target_specificity is None else self.target_specificity
        )
        return self.prevalence * self.sensitivity + (1 - self.prevalence) * (1 - specificity)


@dataclass
class Totals:
    total: float = 0
    returned: float = 0
    covered: float = 0
    width: float = 0
    squared_width: float = 0

    def add(self, interval: Interval | None, truth: float, weight: float = 1) -> None:
        self.total += weight
        if interval is not None:
            self.returned += weight
            self.covered += weight * (interval.low <= truth <= interval.high)
            self.width += weight * interval.width
            self.squared_width += weight * interval.width**2

    @property
    def withheld(self) -> float:
        return 1 - self.returned / self.total

    @property
    def coverage(self) -> float | None:
        return self.covered / self.returned if self.returned else None

    @property
    def mean_width(self) -> float | None:
        return self.width / self.returned if self.returned else None

    def standard_errors(self) -> tuple[float, float | None, float | None]:
        refusal = sqrt(self.withheld * (1 - self.withheld) / self.total)
        coverage, width = self.coverage, self.mean_width
        if coverage is None or width is None:
            return refusal, None, None
        variance = max(0, self.squared_width / self.returned - width**2)
        return (
            refusal,
            sqrt(coverage * (1 - coverage) / self.returned),
            sqrt(variance / self.returned),
        )


@dataclass
class Comparison:
    reference: Totals
    screened: Totals

    def add(
        self, calibration: Calibration, flags: Proportion, truth: float, weight: float = 1
    ) -> None:
        trial = screen(calibration, flags)
        bounds = trial.reference.interval if trial.reference else None
        self.reference.add(bounds, truth, weight)
        self.screened.add(None if trial.reason else bounds, truth, weight)


def binomial(n: int, probability: float) -> list[float]:
    return [comb(n, k) * probability**k * (1 - probability) ** (n - k) for k in range(n + 1)]


def enumerate_balanced(scenario: Scenario) -> tuple[Totals, Totals]:
    caught = binomial(CLASS_SIZE, scenario.sensitivity)
    cleared = binomial(CLASS_SIZE, scenario.specificity)
    flags = binomial(scenario.predictions, scenario.flag_probability)
    comparison = Comparison(Totals(), Totals())
    for i, p1 in enumerate(caught):
        for j, p0 in enumerate(cleared):
            calibration = Calibration(Proportion(i, CLASS_SIZE), Proportion(j, CLASS_SIZE))
            for k, p in enumerate(flags):
                comparison.add(
                    calibration,
                    Proportion(k, scenario.predictions),
                    scenario.prevalence,
                    p1 * p0 * p,
                )
    return comparison.reference, comparison.screened


def enumerate_human(labels: int, prevalence: float) -> Totals:
    totals = Totals()
    for failures, weight in enumerate(binomial(labels, prevalence)):
        totals.add(wilson(Proportion(failures, labels)), prevalence, weight)
    return totals
