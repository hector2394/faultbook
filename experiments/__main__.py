import platform

from experiments.bootstrap import bootstrap_coverage, replay_coverage
from experiments.coverage import LABELS, Scenario, Totals, enumerate_balanced, enumerate_human
from experiments.simulation import (
    BOOTSTRAP_DRAWS,
    SEED,
    balanced_cases,
    draw_balanced,
    draw_random,
    draw_weak,
)


def percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.4%}"


def show(label: str, totals: Totals, *, simulated: bool = False) -> None:
    metrics = (totals.withheld, totals.coverage, totals.mean_width)
    print(f"{label:23}", "  ".join(map(percent, metrics)), end="")
    if simulated:
        print(
            f"  {totals.covered:g}/{totals.returned:g}/{totals.total:g}",
            "  SE",
            "  ".join(map(percent, totals.standard_errors())),
            end="",
        )
    print()


def main() -> None:
    print(f"{platform.python_implementation()} {platform.python_version()}, seed {SEED}")
    print("Method                  Withheld  Coverage  Mean width  Covered/returned/trials")
    print("Coverage and width use returns only. Simulation SEs follow the same column order.")
    print("Balanced calibration, 40 failures and 40 passes, exact binomial weights")
    for scenario in (
        Scenario(),
        Scenario(prevalence=0.01),
        Scenario(0.55, 0.55),
        Scenario(target_specificity=0.90),
    ):
        print(scenario)
        reference, screened = enumerate_balanced(scenario)
        show("Reference", reference)
        show("Numerical checks", screened)
    print("Balanced calibration, 55% sensitivity and specificity, 100 predictions")
    weak = draw_weak()
    show("Reference", weak.reference, simulated=True)
    show("Numerical checks", weak.screened, simulated=True)

    print(f"Balanced baseline, 100 predictions, {BOOTSTRAP_DRAWS} resamples per calibration")
    balanced, population, fixed = draw_balanced()
    show("Reference", balanced.reference, simulated=True)
    show("Numerical checks", balanced.screened, simulated=True)
    show("Calibration bootstrap", population, simulated=True)
    show("Fixed 10 failures", fixed, simulated=True)
    replay, fixed_replay = replay_coverage(balanced_cases())
    print("Same trials with exact bootstrap cutoffs", percent(replay), percent(fixed_replay))
    random_coverage, fixed_coverage = bootstrap_coverage()
    print(
        "Binomial bootstrap coverage for random and fixed batches",
        percent(random_coverage),
        percent(fixed_coverage),
    )

    print(f"{LABELS} random human labels at 10% prevalence")
    show("Human Wilson, exact", enumerate_human(LABELS, 0.10))
    for scenario in (
        Scenario(),
        Scenario(predictions=1000),
        Scenario(predictions=1000, target_specificity=0.9),
        Scenario(0.97, 0.99, predictions=1000),
    ):
        print(scenario)
        comparison = draw_random(scenario)
        show("Reference", comparison.reference, simulated=True)
        show("Numerical checks", comparison.screened, simulated=True)


if __name__ == "__main__":
    main()
