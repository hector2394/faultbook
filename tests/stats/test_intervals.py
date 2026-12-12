import math

import pytest

from faultbook.stats.intervals import Proportion, assess, exact, wilson


@pytest.mark.parametrize(
    ("total", "upper", "decision"),
    [(16, 0.2059072142078227, "inconclusive"), (17, 0.1950643229690932, "meets")],
)
def test_zero_errors_can_still_leave_the_limit_uncertain(
    total: int, upper: float, decision: str
) -> None:
    report = assess(Proportion(0, total), 0.2)
    assert report.interval is not None and report.interval.low == 0
    assert report.interval.high == pytest.approx(upper, abs=1e-12)
    assert report.decision == decision


def test_decisions_compare_unrounded_endpoints_inclusively_only_at_upper_bound() -> None:
    errors = Proportion(3, 17)
    bounds = exact(errors)
    assert bounds is not None
    assert bounds.low == pytest.approx(0.037985068070626, abs=1e-12)
    assert bounds.high == pytest.approx(0.434317872844284, abs=1e-12)
    assert assess(errors, bounds.high).decision == "meets"
    assert assess(errors, math.nextafter(bounds.high, 0)).decision == "inconclusive"
    assert assess(errors, bounds.low).decision == "inconclusive"
    assert assess(errors, math.nextafter(bounds.low, 0)).decision == "exceeds"
    assert assess(errors, None).decision == "inconclusive"


def test_empty_class_does_not_imply_zero_error() -> None:
    empty = Proportion(0, 0)
    assert empty.value is None
    assert wilson(empty) is None
    assert assess(empty, 1).interval is None
    assert assess(empty, 1).decision == "inconclusive"


def test_human_interval_uses_wilson_including_the_extremes() -> None:
    bounds = wilson(Proportion(8, 80))
    assert bounds is not None
    assert bounds.low == pytest.approx(0.051547615567380814)
    assert bounds.high == pytest.approx(0.18510688806104086)
    none = wilson(Proportion(0, 80))
    all_failed = wilson(Proportion(80, 80))
    assert none is not None and none.low == 0
    assert none.high == pytest.approx(0.045818129535527)
    assert all_failed is not None and all_failed.high == 1
    assert all_failed.low == pytest.approx(0.954181870464473)


@pytest.mark.parametrize(("events", "total"), [(-1, 2), (3, 2), (0, -1)])
def test_bad_counts_are_rejected(events: int, total: int) -> None:
    with pytest.raises(ValueError):
        Proportion(events, total)


@pytest.mark.parametrize("limit", [-0.1, 1.01, math.nan])
def test_bad_limits_are_rejected_even_for_empty_classes(limit: float) -> None:
    with pytest.raises(ValueError):
        assess(Proportion(0, 0), limit)
