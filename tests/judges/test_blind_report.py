import pytest

from faultbook.judges.blind.report import BlindPlan, shared_report, summarize
from faultbook.stats.scoring import Observation

PLAN = BlindPlan(
    population="Fictional support tasks",
    sampling="Uniform draw without replacement from the synthetic study",
    selection="random",
    miss_limit=0.2,
    false_alarm_limit=0.1,
)
FAILURES = tuple(Observation(f"f{i}", "fail", "fail") for i in range(17))
PASSES = tuple(Observation(f"p{i}", "pass", "pass") for i in range(17))


def test_the_same_performance_can_meet_only_one_limit() -> None:
    report = summarize(PLAN, FAILURES + PASSES)
    assert (report.misses.decision, report.false_alarms.decision) == ("meets", "inconclusive")
    assert "upper bound" in report.miss_guidance and "Even zero" in report.alarm_guidance
    assert report.limitation is None
    assert report.human is not None and report.human.interval is not None


def test_one_example_fewer_leaves_a_perfect_judge_inconclusive() -> None:
    report = summarize(PLAN, FAILURES[:-1] + PASSES)
    assert report.misses.rate.count == 0 and report.misses.decision == "inconclusive"


@pytest.mark.parametrize(
    "extra",
    [Observation("extra", "fail", "error"), Observation("extra", "defer", "pass")],
)
def test_one_incomplete_pair_withholds_both_intervals(extra: Observation) -> None:
    report = summarize(PLAN, (*FAILURES, *PASSES, extra))
    assert report.counts.requested == 35
    assert report.misses.interval is report.false_alarms.interval is None
    assert report.misses.rate.total == report.false_alarms.rate.total == 17
    assert report.limitation is not None and "Incomplete" in report.limitation


def test_an_unconfirmed_draw_gives_rates_without_intervals() -> None:
    report = summarize(PLAN.model_copy(update={"selection": "batch"}), FAILURES + PASSES)
    assert report.misses.interval is report.false_alarms.interval is None
    assert report.misses.decision == report.false_alarms.decision == "inconclusive"
    assert report.human is not None and report.human.interval is None


def test_a_class_without_examples_stays_unknown() -> None:
    missed = tuple(Observation(str(i), "fail", "pass") for i in range(17))
    report = summarize(PLAN, missed)
    assert report.misses.decision == "exceeds"
    assert report.false_alarms.rate.value is None and "No paired" in report.alarm_guidance
    assert all(row.false_alarms.value is None for row in report.comparators)
    assert report.limitation is not None and "One class" in report.limitation


def test_constant_answers_are_scored_on_the_same_pairs() -> None:
    flag, clear = summarize(PLAN, FAILURES + PASSES[:3]).comparators
    assert (flag.misses.value, flag.false_alarms.value) == (0, 1)
    assert (clear.misses.value, clear.false_alarms.value) == (1, 0)


def test_shared_errors_require_two_grades_and_a_human_class() -> None:
    first = (
        Observation("both", "fail", "pass"),
        Observation("absent", "fail", None),
        Observation("error", "pass", "error"),
        Observation("second", "pass", None),
        Observation("first", "fail", "pass"),
        Observation("later", "defer", "fail"),
    )
    second = (
        Observation("both", "fail", "pass"),
        Observation("absent", "fail", "pass"),
        Observation("error", "pass", "error"),
        Observation("second", "pass", "fail"),
        Observation("first", "fail", None),
        Observation("later", "defer", "pass"),
    )
    result = shared_report(first, second)
    assert result.coverage.model_dump() == {
        "both": 2,
        "first_only": 1,
        "second_only": 2,
        "neither": 1,
        "total": 6,
    }
    assert result.deferred.both == result.deferred.total == 1
    assert result.misses.both == result.misses.total == 1
    assert result.false_alarms.total == 0
    with pytest.raises(ValueError, match="same inputs"):
        shared_report(first, tuple(reversed(second)))
