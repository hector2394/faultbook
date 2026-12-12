from dataclasses import replace

import pytest

from faultbook.stats.intervals import Proportion
from faultbook.stats.reporting import Evidence, Requirement, Study, StudyPlan, report
from faultbook.stats.scoring import Observation, Sample

CALIBRATION = Sample(
    tuple(
        Observation(str(i), "fail" if i < 40 else "pass", "fail" if i < 40 else "pass")
        for i in range(80)
    ),
    "stratified",
    independent_labels=True,
)
TARGET = Sample(
    tuple(Observation(f"t{i}", None, "fail" if i < 10 else "pass") for i in range(100)), "random"
)
PLAN = {"baseline": Requirement(0.95), "shift": Requirement(0.95)}
FROZEN_PLAN = StudyPlan(PLAN)
OK = Evidence(0.96, 0.98)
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
    plan = StudyPlan(requirements)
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
