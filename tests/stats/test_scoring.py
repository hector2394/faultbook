from typing import cast

import pytest

from faultbook.stats.intervals import Proportion, wilson
from faultbook.stats.scoring import Calibration, Label, Observation, Sample


def test_failure_is_positive_and_each_error_uses_its_own_human_class() -> None:
    rows = (
        *(Observation(f"f{i}", "fail", "fail") for i in range(17)),
        Observation("p1", "pass", "fail"),
        Observation("p2", "pass", "pass"),
        Observation("p3", "pass", "fail"),
    )
    sample = Sample(rows, "stratified", independent_labels=True)
    assert sample.calibration == Calibration(Proportion(17, 17), Proportion(1, 3))
    assert sample.raw == Proportion(19, 20)
    misses, alarms = sample.errors(miss_limit=0.2, false_alarm_limit=0.05)
    assert misses.rate == Proportion(0, 17)
    assert alarms.rate == Proportion(2, 3)
    assert (misses.decision, alarms.decision) == ("meets", "exceeds")
    assert sample.human_estimate() is None


def test_disclose_all_outcomes_and_selective_omissions_without_inventing_passes() -> None:
    sample = Sample(
        (
            Observation("a", "fail", "fail"),
            Observation("b", "fail", None),
            Observation("c", "fail", "error"),
            Observation("d", "pass", "pass"),
            Observation("e", "defer", "fail"),
            Observation("f", None, "pass"),
            Observation("g", "fail", "empty"),
            Observation("h", "fail", "malformed"),
            Observation("i", "fail", "invalid"),
        ),
        "random",
        independent_labels=True,
    )
    counts = sample.counts
    assert counts.requested == counts.valid + counts.missing + counts.failed == 9
    assert (counts.valid, counts.missing, counts.failed) == (4, 1, 4)
    assert (counts.errors, counts.empty, counts.malformed, counts.invalid) == (1, 1, 1, 1)
    assert (counts.deferred, counts.unreviewed) == (1, 1)
    assert (counts.omitted_failures, counts.omitted_passes) == (5, 0)
    assert sample.calibration == Calibration(Proportion(1, 1), Proportion(1, 1))
    assert sample.raw == Proportion(2, 4)
    assert sample.errors(1, 1)[0].decision == "inconclusive"
    assert sample.human_estimate() is None


def test_exploratory_judgments_keep_raw_rate_but_cannot_validate() -> None:
    unlabeled = Sample((Observation("x", None, "fail"),))
    assert unlabeled.raw.value == 1
    assert unlabeled.errors(1, 1)[0].rate.value is None
    exploratory = Sample((Observation("x", "pass", "pass"),), "random")
    assert exploratory.errors(1, 1)[1].decision == "inconclusive"


def test_repeated_inputs_require_one_prespecified_observation() -> None:
    row = Observation("same", "fail", "fail")
    for rerun in (row, Observation("same", "pass", "pass")):
        with pytest.raises(ValueError, match="input"):
            Sample((row, rerun), "random")


def test_complete_batch_and_population_have_different_uncertainty() -> None:
    rows = (Observation("a", "fail", None), Observation("b", "pass", None))
    human = Sample(rows, "random").human_estimate()
    batch = Sample(rows, "batch").human_estimate()
    assert human is not None and batch is not None
    assert human.rate == batch.rate == Proportion(1, 2)
    assert human.interval == wilson(human.rate)
    assert batch.interval is None
    assert Sample(rows, "challenge").human_estimate() is None
    assert Sample((), "random").human_estimate() is None


def test_unknown_values_cannot_silently_change_the_denominators() -> None:
    unrecognized = cast(Label, "unrecognized")
    with pytest.raises(ValueError, match="human"):
        Observation("x", unrecognized, "pass")
    with pytest.raises(ValueError, match="judge"):
        Observation("x", "pass", unrecognized)
