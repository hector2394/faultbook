import pytest

from experiments.bootstrap import accepted_flags, bootstrap_coverage, replay_coverage
from faultbook.stats.intervals import Proportion
from faultbook.stats.scoring import Calibration


def test_exact_calibration_resampling_has_no_spread_for_a_perfect_judge() -> None:
    assert list(accepted_flags(40, 40)) == [10]


def test_constant_calibration_has_no_eligible_resamples() -> None:
    assert list(accepted_flags(0, 40)) == []


def test_balanced_replay_checks_sampling_variation_separately_from_resampling() -> None:
    perfect = Calibration(Proportion(40, 40), Proportion(40, 40))
    assert replay_coverage([(perfect, 10, 9), (perfect, 11, 9)]) == (0.5, 0)


def test_random_sample_and_fixed_ten_failure_batch_have_different_coverage() -> None:
    random_sample, fixed_batch = bootstrap_coverage()
    assert random_sample == pytest.approx(0.73707, abs=0.00005)
    assert fixed_batch == pytest.approx(0.81611, abs=0.00005)
