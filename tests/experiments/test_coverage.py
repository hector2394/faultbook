import pytest

from experiments.coverage import Scenario, Totals, enumerate_balanced, enumerate_human
from faultbook.stats.intervals import Interval


@pytest.mark.parametrize(
    ("scenario", "reference_coverage", "returned", "coverage"),
    [
        (Scenario(), 0.9702, 0.9599, 0.9849),
        (Scenario(predictions=3), 0.9543, 0.4335, 0.9002),
        (Scenario(prevalence=0.01), 0.9820, 0.6259, 0.9846),
        (Scenario(sensitivity=0.55, specificity=0.55), 0.9667, 0.0157, 0.6709),
        (Scenario(target_specificity=0.90), None, 0.9928, 0.8921),
    ],
)
def test_exact_probabilities_after_each_numerical_check(
    scenario: Scenario, reference_coverage: float | None, returned: float, coverage: float
) -> None:
    reference, screened = enumerate_balanced(scenario)
    assert reference.total == pytest.approx(1, abs=1e-12)
    if reference_coverage is not None:
        assert reference.coverage == pytest.approx(reference_coverage, abs=0.00005)
    assert screened.withheld == pytest.approx(1 - returned, abs=0.00005)
    assert screened.coverage == pytest.approx(coverage, abs=0.00005)


def test_human_width_at_equal_label_budget() -> None:
    human = enumerate_human(80, 0.1)
    assert human.withheld == 0
    assert human.mean_width == pytest.approx(0.132, abs=0.0005)


def test_withheld_trials_do_not_count_as_misses_or_zero_width_intervals() -> None:
    totals = Totals()
    totals.add(None, 0.1)
    assert totals.withheld == 1
    assert totals.coverage is None and totals.mean_width is None
    totals.add(Interval(0.1, 0.2), 0.1)
    totals.add(Interval(0.4, 0.7), 0.1)
    assert totals.withheld == pytest.approx(1 / 3)
    assert totals.coverage == 0.5
    assert totals.mean_width == pytest.approx(0.2)
