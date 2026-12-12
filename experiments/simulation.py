from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from random import Random
from statistics import quantiles

from experiments.coverage import CLASS_SIZE, LABELS, Comparison, Scenario, Totals
from faultbook.stats.adjustment import MIN_J
from faultbook.stats.intervals import Interval, Proportion
from faultbook.stats.scoring import Calibration

SEED = 8821
BOOTSTRAP_DRAWS = 5000
BALANCED_TRIALS = 25_000
RANDOM_TRIALS = 50_000
WEAK_TRIALS = 250_000
TARGET_SIZE = 100
FIXED_FAILURES = 10


@dataclass(frozen=True)
class Bootstrap:
    coefficients: tuple[tuple[int, int, int], ...]

    def interval(self, flags: int) -> Interval | None:
        if not self.coefficients:
            return None
        # A rounded alarm rate or J can move an inclusive endpoint past the truth.
        estimates = [
            min(1.0, max(0.0, (flags * scale - offset) / denominator))
            for scale, offset, denominator in self.coefficients
        ]
        if len(estimates) == 1:
            return Interval(estimates[0], estimates[0])
        cuts = quantiles(estimates, n=40, method="inclusive")
        return Interval(cuts[0], cuts[-1])


def bootstrap(calibration: Calibration, rng: Random, draws: int) -> Bootstrap:
    # Paired resampling is multinomial, factored into three conditional binomials.
    coefficients: list[tuple[int, int, int]] = []
    sensitivity = calibration.sensitivity.count / CLASS_SIZE
    alarm_rate = calibration.specificity.complement().count / CLASS_SIZE
    for _ in range(draws):
        failures = rng.binomialvariate(LABELS, 0.5)
        passes = LABELS - failures
        if not failures or not passes:
            continue
        caught = rng.binomialvariate(failures, sensitivity)
        alarms = rng.binomialvariate(passes, alarm_rate)
        separation = caught * passes - alarms * failures
        if separation * MIN_J.denominator >= failures * passes * MIN_J.numerator:
            coefficients.append(
                (failures * passes, TARGET_SIZE * alarms * failures, TARGET_SIZE * separation)
            )
    return Bootstrap(tuple(coefficients))


def balanced_cases() -> Iterator[tuple[Calibration, int, int]]:
    scenario = Scenario()
    population = Random(SEED)
    fixed = Random(f"{SEED}/fixed")
    for _ in range(BALANCED_TRIALS):
        calibration = Calibration(
            Proportion(population.binomialvariate(CLASS_SIZE, scenario.sensitivity), CLASS_SIZE),
            Proportion(population.binomialvariate(CLASS_SIZE, scenario.specificity), CLASS_SIZE),
        )
        flags = population.binomialvariate(TARGET_SIZE, scenario.flag_probability)
        fixed_flags = fixed.binomialvariate(FIXED_FAILURES, scenario.sensitivity)
        fixed_flags += fixed.binomialvariate(TARGET_SIZE - FIXED_FAILURES, 1 - scenario.specificity)
        yield calibration, flags, fixed_flags


def draw_balanced() -> tuple[Comparison, Totals, Totals]:
    scenario = Scenario()
    resampling = Random(f"{SEED}/bootstrap")
    comparison = Comparison(Totals(), Totals())
    random_batch, fixed_batch = Totals(), Totals()

    @cache
    def draws(calibration: Calibration) -> Bootstrap:
        return bootstrap(calibration, resampling, BOOTSTRAP_DRAWS)

    @cache
    def bounds(calibration: Calibration, flags: int) -> Interval | None:
        return draws(calibration).interval(flags)

    for calibration, flags, fixed_flags in balanced_cases():
        comparison.add(calibration, Proportion(flags, TARGET_SIZE), scenario.prevalence)
        random_batch.add(bounds(calibration, flags), scenario.prevalence)
        fixed_batch.add(bounds(calibration, fixed_flags), FIXED_FAILURES / TARGET_SIZE)
    return comparison, random_batch, fixed_batch


def draw_random(scenario: Scenario, trials: int = RANDOM_TRIALS) -> Comparison:
    rng = Random(SEED)
    comparison = Comparison(Totals(), Totals())
    for _ in range(trials):
        failures = rng.binomialvariate(LABELS, scenario.prevalence)
        passes = LABELS - failures
        caught = rng.binomialvariate(failures, scenario.sensitivity)
        cleared = rng.binomialvariate(passes, scenario.specificity)
        flags = rng.binomialvariate(scenario.predictions, scenario.flag_probability)
        comparison.add(
            Calibration(Proportion(caught, failures), Proportion(cleared, passes)),
            Proportion(flags, scenario.predictions),
            scenario.prevalence,
        )
    return comparison


def draw_weak() -> Comparison:
    rng = Random(SEED)
    comparison = Comparison(Totals(), Totals())
    for _ in range(WEAK_TRIALS):
        misses = rng.binomialvariate(CLASS_SIZE, 0.45)
        alarms = rng.binomialvariate(CLASS_SIZE, 0.45)
        flags = rng.binomialvariate(TARGET_SIZE, 0.46)
        comparison.add(
            Calibration(
                Proportion(CLASS_SIZE - misses, CLASS_SIZE),
                Proportion(CLASS_SIZE - alarms, CLASS_SIZE),
            ),
            Proportion(flags, TARGET_SIZE),
            0.1,
        )
    return comparison
