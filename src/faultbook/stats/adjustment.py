from dataclasses import dataclass
from fractions import Fraction
from math import sqrt

from faultbook.stats.intervals import Interval, Proportion, Z, exact
from faultbook.stats.scoring import Calibration

MIN_J = Fraction(1, 20)


@dataclass(frozen=True)
class Estimate:
    point: Fraction
    interval: Interval


@dataclass(frozen=True)
class Trial:
    reference: Estimate | None
    reason: str | None


def adjusted(calibration: Calibration, flags: Proportion) -> Estimate | None:
    """Figure 10 of https://arxiv.org/html/2511.21140v4 with the point left unclipped."""
    caught, cleared = calibration.sensitivity, calibration.specificity
    if not (caught.total and cleared.total and flags.total):
        return None
    alarms = cleared.complement()
    separation = caught.count * alarms.total - alarms.count * caught.total
    if separation <= 0:
        return None
    point = Fraction(
        (flags.count * alarms.total - alarms.count * flags.total) * caught.total,
        flags.total * separation,
    )
    bounds = _adjusted_interval(caught, cleared, flags)
    return Estimate(point, bounds) if bounds is not None else None


def _adjusted_interval(
    caught: Proportion, cleared: Proportion, flags: Proportion
) -> Interval | None:
    n = flags.total + Z**2
    p = (flags.count + Z**2 / 2) / n
    q0 = (cleared.count + 1) / (cleared.total + 2)
    q1 = (caught.count + 1) / (caught.total + 2)
    separation = q0 + q1 - 1
    if separation <= 0:
        return None
    theta = (p + q0 - 1) / separation
    v0 = q0 * (1 - q0) / (cleared.total + 2)
    v1 = q1 * (1 - q1) / (caught.total + 2)
    center = theta + 2 * Z**2 * (theta * v1 - (1 - theta) * v0)
    variance = p * (1 - p) / n + (1 - theta) ** 2 * v0 + theta**2 * v1
    radius = Z * sqrt(variance) / separation
    return Interval(_clip(center - radius), _clip(center + radius))


def _clip(endpoint: float) -> float:
    return min(1.0, max(0.0, endpoint))


def screen(calibration: Calibration, flags: Proportion) -> Trial:
    caught, cleared = calibration.sensitivity, calibration.specificity
    if not flags.total:
        return Trial(None, "no predictions")
    if not caught.total or not cleared.total:
        return Trial(None, "missing class")
    j = Fraction(caught.count, caught.total) + Fraction(cleared.count, cleared.total) - 1
    if j < MIN_J:
        return Trial(None, "below J floor")
    estimate = adjusted(calibration, flags)
    if estimate is None:
        return Trial(None, "nonpositive adjusted J")
    sensitivity, specificity = exact(caught), exact(cleared)
    if not sensitivity or not specificity or sensitivity.low + specificity.low <= 1:
        return Trial(estimate, "uncertain separation")
    if not 0 <= estimate.point <= 1:
        return Trial(estimate, "impossible estimate")
    return Trial(estimate, None)
