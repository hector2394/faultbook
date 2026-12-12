"""Integrate the calibration-only bootstrap at the balanced study's true rate of 10%."""

from collections.abc import Iterable
from functools import cache
from itertools import accumulate
from math import fsum

from experiments.coverage import CLASS_SIZE, LABELS, Scenario, binomial
from experiments.simulation import FIXED_FAILURES, TARGET_SIZE
from faultbook.stats.adjustment import MIN_J
from faultbook.stats.intervals import TAIL
from faultbook.stats.scoring import Calibration

PASSES = TARGET_SIZE - FIXED_FAILURES


@cache
def _resampled(n: int, count: int) -> list[float]:
    return binomial(n, count / CLASS_SIZE)


@cache
def accepted_flags(caught: int, cleared: int) -> range:
    # At truth, solve the correction for flags, then invert both percentile tests.
    floors = [0.0] * (TARGET_SIZE + 1)
    ceilings = floors.copy()
    for failures, weight in enumerate(binomial(LABELS, 0.5)):
        passes = LABELS - failures
        if not failures or not passes:
            continue
        denominator = failures * passes
        alarm_mass = _resampled(passes, CLASS_SIZE - cleared)
        for i, p in enumerate(_resampled(failures, caught)):
            if not p:
                continue
            max_alarms = (i * passes * MIN_J.denominator - denominator * MIN_J.numerator) // (
                failures * MIN_J.denominator
            )
            for j in range(max_alarms + 1):
                mass = weight * p * alarm_mass[j]
                threshold = FIXED_FAILURES * i * passes + PASSES * j * failures
                floor, remainder = divmod(threshold, denominator)
                floors[floor] += mass
                ceilings[floor + bool(remainder)] += mass
    cutoff = TAIL * fsum(floors)
    if not cutoff:
        return range(0)
    lower = next(i for i, p in enumerate(accumulate(ceilings)) if p >= cutoff)
    upper = next(i for i, p in enumerate(accumulate(reversed(floors))) if p >= cutoff)
    return range(lower, TARGET_SIZE - upper + 1)


def bootstrap_coverage() -> tuple[float, float]:
    scenario = Scenario()
    population = binomial(TARGET_SIZE, scenario.flag_probability)
    fixed = [0.0] * (TARGET_SIZE + 1)
    for i, p in enumerate(binomial(FIXED_FAILURES, scenario.sensitivity)):
        for j, q in enumerate(binomial(PASSES, 1 - scenario.specificity)):
            fixed[i + j] += p * q

    returned = covered = fixed_covered = 0.0
    for i, p in enumerate(binomial(CLASS_SIZE, scenario.sensitivity)):
        for j, q in enumerate(binomial(CLASS_SIZE, scenario.specificity)):
            if i + j - CLASS_SIZE < MIN_J * CLASS_SIZE:
                continue
            accepted = accepted_flags(i, j)
            returned += p * q
            covered += p * q * fsum(population[k] for k in accepted)
            fixed_covered += p * q * fsum(fixed[k] for k in accepted)
    return covered / returned, fixed_covered / returned


def replay_coverage(cases: Iterable[tuple[Calibration, int, int]]) -> tuple[float, float]:
    # Hold the outer samples fixed while replacing finite resampling with exact cutoffs.
    covered = fixed_covered = returned = 0
    for calibration, flags, fixed_flags in cases:
        caught = calibration.sensitivity.count
        cleared = calibration.specificity.count
        if caught + cleared - CLASS_SIZE < MIN_J * CLASS_SIZE:
            continue
        accepted = accepted_flags(caught, cleared)
        covered += flags in accepted
        fixed_covered += fixed_flags in accepted
        returned += 1
    return covered / returned, fixed_covered / returned
