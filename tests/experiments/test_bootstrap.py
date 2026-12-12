from experiments.bootstrap import accepted_flags, replay_coverage
from faultbook.stats.intervals import Proportion
from faultbook.stats.scoring import Calibration


def test_exact_calibration_resampling_has_no_spread_for_a_perfect_judge() -> None:
    assert list(accepted_flags(40, 40)) == [10]


def test_constant_calibration_has_no_eligible_resamples() -> None:
    assert list(accepted_flags(0, 40)) == []


def test_balanced_replay_checks_sampling_variation_separately_from_resampling() -> None:
    perfect = Calibration(Proportion(40, 40), Proportion(40, 40))
    assert replay_coverage([(perfect, 10, 9), (perfect, 11, 9)]) == (0.5, 0)
