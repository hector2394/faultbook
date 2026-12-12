from decimal import Decimal, localcontext

import pytest

from faultbook.stats.adjustment import adjusted, screen
from faultbook.stats.intervals import Proportion
from faultbook.stats.scoring import Calibration

GOOD = Calibration(Proportion(36, 40), Proportion(38, 40))


def independent_bounds(
    caught: int, failures: int, cleared: int, passes: int, flagged: int, total: int
) -> tuple[float, float]:
    # Equations 8-12 expressed as a line through the false and true positive rates.
    with localcontext() as context:
        context.prec = 50
        z = Decimal("1.95996398454005423552459443052055153")
        size = total + z * z
        y = (flagged + z * z / 2) / size
        left = Decimal(passes - cleared + 1) / (passes + 2)
        right = Decimal(caught + 1) / (failures + 2)
        slope = right - left
        weight = (y - left) / slope
        left_var = left * (1 - left) / (passes + 2)
        right_var = right * (1 - right) / (failures + 2)
        center = weight * (1 + 2 * z * z * (left_var + right_var)) - 2 * z * z * left_var
        variance = (
            y * (1 - y) / size / slope**2
            + (right - y) ** 2 * left_var / slope**4
            + (y - left) ** 2 * right_var / slope**4
        )
        radius = z * variance.sqrt()
        return max(0, min(1, float(center - radius))), max(0, min(1, float(center + radius)))


@pytest.mark.parametrize(
    ("caught", "failures", "cleared", "passes", "flagged", "total"),
    [
        (36, 40, 38, 40, 15, 100),
        (7, 9, 67, 71, 125, 1000),
        (22, 40, 22, 40, 46, 100),
        (5, 5, 5, 5, 0, 80),
        (91, 93, 15, 19, 98, 100),
        (31, 40, 35, 40, 44, 100),
    ],
)
def test_figure_10_matches_independent_decimal_calculation(
    caught: int, failures: int, cleared: int, passes: int, flagged: int, total: int
) -> None:
    low, high = independent_bounds(caught, failures, cleared, passes, flagged, total)
    calibration = Calibration(Proportion(caught, failures), Proportion(cleared, passes))
    estimate = adjusted(calibration, Proportion(flagged, total))
    assert estimate is not None
    assert estimate.interval.low == pytest.approx(low, abs=1e-14)
    assert estimate.interval.high == pytest.approx(high, abs=1e-14)


def test_swapping_both_classes_complements_the_estimate_and_reverses_the_interval() -> None:
    original = Calibration(Proportion(17, 21), Proportion(58, 60))
    swapped = Calibration(original.specificity, original.sensitivity)
    failure = adjusted(original, Proportion(22, 100))
    success = adjusted(swapped, Proportion(78, 100))
    assert failure is not None and success is not None
    assert failure.point + success.point == 1
    assert failure.interval.low == pytest.approx(1 - success.interval.high)
    assert failure.interval.high == pytest.approx(1 - success.interval.low)


def test_perfect_judge_keeps_raw_point_but_small_classes_are_insufficient() -> None:
    for size in (5, 40):
        perfect = Proportion(size, size)
        trial = screen(Calibration(perfect, perfect), Proportion(12, 100))
        assert trial.reference is not None
        assert float(trial.reference.point) == 0.12
        assert trial.reason == ("uncertain separation" if size == 5 else None)


@pytest.mark.parametrize(("caught", "cleared"), [(40, 0), (0, 40), (0, 0), (21, 20)])
def test_constant_inverted_and_below_floor_judges_are_refused(caught: int, cleared: int) -> None:
    calibration = Calibration(Proportion(caught, 40), Proportion(cleared, 40))
    trial = screen(calibration, Proportion(50, 100))
    assert trial.reference is None
    assert trial.reason == "below J floor"


def test_j_floor_is_inclusive_even_when_float_subtraction_rounds_down() -> None:
    calibration = Calibration(Proportion(23, 40), Proportion(19, 40))
    trial = screen(calibration, Proportion(55, 100))
    assert trial.reference is not None
    assert trial.reason == "uncertain separation"


@pytest.mark.parametrize(("flags", "expected"), [(4, -1 / 85), (5, 0), (90, 1), (91, 86 / 85)])
def test_unbounded_point_is_checked_before_clipping(flags: int, expected: float) -> None:
    trial = screen(GOOD, Proportion(flags, 100))
    assert trial.reference is not None
    assert float(trial.reference.point) == pytest.approx(expected)
    assert trial.reason == (None if expected in (0, 1) else "impossible estimate")


def test_no_class_or_no_predictions_gives_no_estimate() -> None:
    missing = Calibration(Proportion(0, 0), Proportion(12, 12))
    assert screen(missing, Proportion(3, 10)).reason == "missing class"
    assert screen(GOOD, Proportion(0, 0)).reason == "no predictions"
