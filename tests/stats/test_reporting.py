from dataclasses import replace

import pytest

from faultbook.stats.intervals import Proportion
from faultbook.stats.reporting import Evidence, Requirement, Study, StudyPlan, report
from faultbook.stats.scoring import Observation, Sample, Selection


def _make_perfect_calibration(failures: int, selection: Selection) -> Sample:
    return Sample(
        tuple(Observation(str(i), "fail", "fail") for i in range(failures))
        + tuple(Observation(str(i), "pass", "pass") for i in range(failures, 80)),
        selection,
        independent_labels=True,
    )


CALIBRATION = _make_perfect_calibration(40, "stratified")
TARGET = Sample(
    tuple(Observation(f"t{i}", None, "fail" if i < 10 else "pass") for i in range(100)), "random"
)
PLAN = {"baseline": Requirement(0.95), "shift": Requirement(0.95)}
FROZEN_PLAN = StudyPlan(PLAN, calibration_size=80, target_size=100, fixed_failures=40)
OK = Evidence(0.96, 0.98, plan=FROZEN_PLAN)
STUDY = Study(PLAN, {"baseline": OK, "shift": OK})


def test_show_only_when_every_prespecified_scenario_supports_the_result() -> None:
    shown = report(
        CALIBRATION, TARGET, current=True, transferable=True, study=STUDY, plan=FROZEN_PLAN
    )
    assert shown.raw == Proportion(10, 100)
    assert shown.estimate is not None and float(shown.estimate.point) == 0.1
    assert shown.reason is None
    for study in (
        None,
        Study({}, {}),
        Study(PLAN, {"baseline": OK}),
        Study(PLAN, {"baseline": OK, "shift": Evidence(0.9928, 0.8921)}),
        Study(PLAN, {"baseline": OK, "shift": Evidence(0, None)}),
    ):
        withheld = report(
            CALIBRATION, TARGET, current=True, transferable=True, study=study, plan=FROZEN_PLAN
        )
        assert withheld.estimate is None and withheld.reason == "coverage unsupported"
        assert withheld.raw == shown.raw


@pytest.mark.parametrize(
    ("calibration", "target"),
    [
        (CALIBRATION, replace(TARGET, rows=TARGET.rows[:50])),
        (CALIBRATION, replace(TARGET, rows=(*TARGET.rows, Observation("t100", None, "pass")))),
        (replace(CALIBRATION, rows=CALIBRATION.rows[:-5]), TARGET),
        (replace(CALIBRATION, selection="random"), TARGET),
        (_make_perfect_calibration(39, "stratified"), TARGET),
    ],
    ids=[
        "smaller-target",
        "larger-target",
        "calibration-size",
        "sampling-method",
        "class-allocation",
    ],
)
def test_changed_samples_keep_only_the_raw_rate(calibration: Sample, target: Sample) -> None:
    result = report(
        calibration, target, current=True, transferable=True, study=STUDY, plan=FROZEN_PLAN
    )

    assert result.raw == target.raw
    assert result.estimate is None and result.reason == "sample design mismatch"


def test_three_predictions_cannot_reuse_coverage_for_one_hundred() -> None:
    calibration = Sample(
        tuple(Observation(f"f{i}", "fail", "fail" if i < 36 else "pass") for i in range(40))
        + tuple(Observation(f"p{i}", "pass", "pass" if i < 38 else "fail") for i in range(40)),
        "stratified",
        independent_labels=True,
    )
    target = replace(TARGET, rows=(TARGET.rows[0], *TARGET.rows[-2:]))

    result = report(
        calibration, target, current=True, transferable=True, study=STUDY, plan=FROZEN_PLAN
    )

    assert result.raw == Proportion(1, 3)
    assert result.estimate is None and result.reason == "sample design mismatch"


def test_legacy_plan_without_sample_sizes_keeps_the_raw_rate() -> None:
    legacy = StudyPlan(PLAN)
    evidence = Evidence(0.96, 0.98)
    study = Study(PLAN, {"baseline": evidence, "shift": evidence})

    result = report(CALIBRATION, TARGET, current=True, transferable=True, study=study, plan=legacy)

    assert result.raw == TARGET.raw
    assert result.estimate is None and result.reason == "missing sample sizes"


@pytest.mark.parametrize(
    "source",
    [
        None,
        replace(FROZEN_PLAN, target_size=50),
        replace(FROZEN_PLAN, calibration_size=81),
        replace(FROZEN_PLAN, fixed_failures=None),
        replace(FROZEN_PLAN, fixed_failures=39),
    ],
    ids=["unknown", "target", "calibration", "random", "class-allocation"],
)
def test_every_coverage_result_must_come_from_the_planned_samples(source: StudyPlan | None) -> None:
    study = Study(PLAN, {"baseline": OK, "shift": Evidence(0.96, 0.98, plan=source)})

    result = report(
        CALIBRATION, TARGET, current=True, transferable=True, study=study, plan=FROZEN_PLAN
    )

    assert result.raw == TARGET.raw
    assert result.estimate is None and result.reason == "coverage plan mismatch"


@pytest.mark.parametrize("failures", [35, 40])
def test_random_calibration_does_not_require_a_fixed_class_split(failures: int) -> None:
    rules = {"baseline": Requirement(0.95, min_returns=2500, max_standard_error=0.01)}
    plan = StudyPlan(rules, calibration_size=80, target_size=100)
    evidence = Evidence.simulated(5000, 2500, 2450, plan=plan)
    study = Study(rules, {"baseline": evidence})
    calibration = _make_perfect_calibration(failures, "random")

    result = report(calibration, TARGET, current=True, transferable=True, study=study, plan=plan)

    assert result.estimate is not None and result.reason is None


@pytest.mark.parametrize(
    ("calibration_size", "target_size", "fixed_failures"),
    [
        (0, 100, None),
        (80, -1, None),
        (80, True, None),
        (None, 100, None),
        (80, None, None),
        (80, 100, 0),
        (80, 100, 80),
    ],
)
def test_plan_rejects_unusable_sample_sizes(
    calibration_size: int | None, target_size: int | None, fixed_failures: int | None
) -> None:
    with pytest.raises(ValueError):
        StudyPlan(
            PLAN,
            calibration_size=calibration_size,
            target_size=target_size,
            fixed_failures=fixed_failures,
        )


def test_simulation_needs_enough_returns_and_a_conclusive_lower_bound() -> None:
    rule = Requirement(0.95, min_returns=2500, max_standard_error=0.01)
    assert rule.met(Evidence.simulated(5000, 2500, 2450))
    assert not rule.met(Evidence.simulated(5000, 2499, 2499))
    assert not rule.met(Evidence.simulated(5000, 2500, 2376))
    assert not rule.met(Evidence.simulated(5000, 0, 0))
    assert not Requirement(0.95).met(Evidence.simulated(5000, 5000, 5000))
    strict = replace(rule, max_standard_error=0.001)
    assert not strict.met(Evidence.simulated(5000, 2500, 2450))


@pytest.mark.parametrize(
    ("calibration", "target", "current", "transferable", "reason"),
    [
        (CALIBRATION, TARGET, False, True, "stale validation"),
        (CALIBRATION, TARGET, True, False, "nontransferable error rates"),
        (
            replace(CALIBRATION, independent_labels=False),
            TARGET,
            True,
            True,
            "unsupported calibration",
        ),
        (
            replace(CALIBRATION, selection="challenge"),
            TARGET,
            True,
            True,
            "unsupported calibration",
        ),
        (replace(TARGET, selection="random"), TARGET, True, True, "unsupported calibration"),
        (
            CALIBRATION,
            replace(TARGET, selection="challenge"),
            True,
            True,
            "unrepresentative target",
        ),
        (CALIBRATION, replace(TARGET, selection="batch"), True, True, "unrepresentative target"),
        (
            CALIBRATION,
            Sample((Observation("1", None, "fail"),), "random"),
            True,
            True,
            "shared inputs",
        ),
        (
            CALIBRATION,
            Sample((Observation("x", None, None),), "random"),
            True,
            True,
            "omitted predictions",
        ),
        (
            replace(CALIBRATION, rows=(*CALIBRATION.rows, Observation("x", "fail", "error"))),
            TARGET,
            True,
            True,
            "unsupported calibration",
        ),
    ],
)
def test_reasons_for_withholding_keep_raw_results(
    calibration: Sample, target: Sample, current: bool, transferable: bool, reason: str
) -> None:
    result = report(
        calibration,
        target,
        current=current,
        transferable=transferable,
        study=STUDY,
        plan=FROZEN_PLAN,
    )
    assert result.estimate is None and result.reason == reason
    assert result.raw == target.raw


def test_changing_the_original_plan_cannot_erase_a_failed_scenario() -> None:
    plan = PLAN.copy()
    study = Study(plan, {"baseline": OK, "shift": Evidence(0.9928, 0.8921)})
    plan.pop("shift")
    assert not study.supports_correction()


def test_report_requires_the_independent_plan_even_if_the_study_passes() -> None:
    result = report(CALIBRATION, TARGET, current=True, transferable=True, study=STUDY)

    assert result.raw == TARGET.raw
    assert result.estimate is None and result.reason == "missing study plan"


def test_rebuilding_a_study_cannot_hide_a_failed_scenario() -> None:
    evidence = {"baseline": OK, "shift": Evidence(0.9928, 0.8921)}
    narrowed = Study({"baseline": PLAN["baseline"]}, evidence)

    result = report(
        CALIBRATION, TARGET, current=True, transferable=True, study=narrowed, plan=FROZEN_PLAN
    )

    assert result.estimate is None and result.reason == "coverage unsupported"
    assert result.raw == TARGET.raw
    assert not narrowed.supports_correction()


def test_dropping_both_a_scenario_and_its_evidence_does_not_restore_the_estimate() -> None:
    requirements = PLAN.copy()
    plan = replace(FROZEN_PLAN, requirements=requirements)
    evidence = {"baseline": OK, "shift": Evidence(0.9928, 0.8921)}
    original = Study(requirements, evidence)
    assert not original.supports_correction()

    requirements.pop("shift")
    evidence.pop("shift")
    replacement = Study(requirements, evidence)
    result = report(
        CALIBRATION, TARGET, current=True, transferable=True, study=replacement, plan=plan
    )

    assert result.raw == TARGET.raw
    assert result.estimate is None and result.reason == "study plan mismatch"


def test_lowering_a_target_after_validation_cannot_rescue_failed_coverage() -> None:
    relaxed = Study(
        {**PLAN, "shift": Requirement(0.85)},
        {"baseline": OK, "shift": Evidence(0.9928, 0.8921)},
    )

    result = report(
        CALIBRATION, TARGET, current=True, transferable=True, study=relaxed, plan=FROZEN_PLAN
    )

    assert result.raw == TARGET.raw
    assert result.estimate is None and result.reason == "study plan mismatch"


def test_impossible_correction_is_withheld_even_if_the_study_passes() -> None:
    noisy = replace(CALIBRATION, rows=(*CALIBRATION.rows, Observation("alarm", "pass", "fail")))
    target = Sample((Observation("negative", None, "pass"),), "random")
    result = report(noisy, target, current=True, transferable=True, study=STUDY, plan=FROZEN_PLAN)
    assert result.raw == Proportion(0, 1)
    assert result.estimate is None and result.reason == "impossible estimate"


def test_evidence_and_uncertainty_requirements_must_be_consistent() -> None:
    with pytest.raises(ValueError):
        Evidence(0.99, 0.98, Proportion(2, 5))
    with pytest.raises(ValueError):
        Requirement(0.95, min_returns=0, max_standard_error=0.01)
    with pytest.raises(ValueError):
        Requirement(0.95, min_returns=2500, max_standard_error=float("inf"))


def test_simulation_requirements_reject_uncounted_evidence() -> None:
    rules = {"baseline": Requirement(0.95, min_returns=2500, max_standard_error=0.01)}
    plan = StudyPlan(rules, calibration_size=80, target_size=100, fixed_failures=40)
    uncounted = Evidence(0.96, 0.98, simulated_coverage=None, plan=plan)
    assert not rules["baseline"].met(uncounted)
    result = report(
        CALIBRATION,
        TARGET,
        current=True,
        transferable=True,
        study=Study(rules, {"baseline": uncounted}),
        plan=plan,
    )
    assert result.estimate is None and result.reason == "coverage unsupported"
