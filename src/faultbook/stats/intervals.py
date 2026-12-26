from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import exp, lgamma, log, log1p, sqrt
from statistics import NormalDist
from typing import Literal

TAIL = 0.025
Z = NormalDist().inv_cdf(1 - TAIL)


@dataclass(frozen=True)
class Proportion:
    count: int
    total: int

    def __post_init__(self) -> None:
        if not 0 <= self.count <= self.total:
            raise ValueError("Counts must be between zero and the total")

    @property
    def value(self) -> float | None:
        return self.count / self.total if self.total else None

    def complement(self) -> Proportion:
        return Proportion(self.total - self.count, self.total)


@dataclass(frozen=True)
class Interval:
    low: float
    high: float

    @property
    def width(self) -> float:
        return self.high - self.low


@dataclass(frozen=True)
class Assessment:
    rate: Proportion
    interval: Interval | None
    decision: Literal["meets", "exceeds", "inconclusive"]


def assess(rate: Proportion, limit: float | None, *, independent: bool = True) -> Assessment:
    if limit is not None and not 0 <= limit <= 1:
        raise ValueError("An error limit must be a probability")
    bounds = exact(rate) if independent else None
    if bounds is not None and limit is not None:
        if bounds.high <= limit:
            return Assessment(rate, bounds, "meets")
        if bounds.low > limit:
            return Assessment(rate, bounds, "exceeds")
    return Assessment(rate, bounds, "inconclusive")


def wilson(rate: Proportion) -> Interval | None:
    p, n = rate.value, rate.total
    if p is None:
        return None
    center = (rate.count + Z**2 / 2) / (n + Z**2)
    radius = Z * sqrt(n * p * (1 - p) + Z**2 / 4) / (n + Z**2)
    return Interval(center - radius if p else 0, center + radius if p < 1 else 1)


def exact(rate: Proportion) -> Interval | None:
    if not rate.total:
        return None
    return Interval(_lower(rate.count, rate.total), 1 - _lower(rate.total - rate.count, rate.total))


@lru_cache(maxsize=4096)
def _lower(k: int, n: int) -> float:
    # Invert P(X >= k) = 0.025 on the side where successive terms decrease.
    if k == 0:
        return 0
    if k == n:
        return TAIL ** (1 / n)
    log_choices = lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1)
    low, high = 0.0, k / n
    while low < (p := (low + high) / 2) < high:
        term = exp(log_choices + k * log(p) + (n - k) * log1p(-p))
        tail = term
        for i in range(k, n):
            term *= (n - i) / (i + 1) * p / (1 - p)
            if tail + term == tail:
                break
            tail += term
        if tail < TAIL:
            low = p
        else:
            high = p
    return p


def minimum_class_size(limit: float) -> int | Literal["infinite", "too_large"]:
    """Find the first zero-error sample that meets the same unrounded bound as a report."""
    if limit == 0:
        return "infinite"
    # Restrict the count to integers that the browser can display exactly.
    largest = 2**53 - 1
    low, high = 0, 1
    while assess(Proportion(0, high), limit).decision != "meets":
        if high == largest:
            return "too_large"
        low, high = high, min(high * 2, largest)
    while high - low > 1:
        middle = (low + high) // 2
        if assess(Proportion(0, middle), limit).decision == "meets":
            high = middle
        else:
            low = middle
    return high
