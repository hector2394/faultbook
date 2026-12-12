from random import Random

import pytest

from experiments.coverage import Scenario
from experiments.simulation import bootstrap, draw_random
from faultbook.stats.intervals import Interval, Proportion
from faultbook.stats.scoring import Calibration


def test_resampling_only_perfect_calibration_gives_no_target_uncertainty() -> None:
    perfect = Calibration(Proportion(40, 40), Proportion(40, 40))
    assert bootstrap(perfect, Random(8821), 100).interval(10) == Interval(0.1, 0.1)


def test_calibration_bootstrap_loses_the_uninformative_draws() -> None:
    constant = Calibration(Proportion(40, 40), Proportion(0, 40))
    assert bootstrap(constant, Random(8821), 100).interval(50) is None


def test_random_calibration_retains_missing_classes_in_denominator() -> None:
    outputs = draw_random(Scenario(prevalence=0), 10)
    assert outputs.reference.total == 10
    assert outputs.reference.withheld == outputs.screened.withheld == 1
    assert outputs.screened.standard_errors() == (0, None, None)


def test_random_simulation_restarts_the_same_draw_sequence() -> None:
    outputs = draw_random(Scenario(), 500)
    assert draw_random(Scenario(), 500) == outputs
    assert outputs.screened.withheld > outputs.reference.withheld
    assert outputs.reference.mean_width == pytest.approx(0.223, abs=0.025)


def test_bootstrap_counts_truth_exactly_on_the_endpoint_as_covered() -> None:
    class FixedCalibration(Random):
        def binomialvariate(self, n: int = 1, p: float = 0.5) -> int:
            return round(n * p)

    calibration = Calibration(Proportion(32, 40), Proportion(40, 40))
    bounds = bootstrap(calibration, FixedCalibration(), 100).interval(8)
    assert bounds is not None
    assert bounds.low <= 0.10 <= bounds.high
