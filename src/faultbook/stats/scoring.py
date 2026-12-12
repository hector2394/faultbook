from collections import Counter
from dataclasses import dataclass
from typing import Literal

from faultbook.stats.intervals import Assessment, Interval, Proportion, assess, wilson

type Label = Literal["fail", "pass"]
type Selection = Literal["random", "stratified", "batch", "challenge", "unknown"]


@dataclass(frozen=True)
class Observation:
    input_id: str
    human: Label | Literal["defer"] | None
    judge: Label | Literal["error", "empty", "malformed", "invalid"] | None

    def __post_init__(self) -> None:
        if not self.input_id.strip():
            raise ValueError("Missing input identity")
        if self.human not in ("pass", "fail", "defer", None):
            raise ValueError("Unknown human label")
        if self.judge not in ("pass", "fail", "error", "empty", "malformed", "invalid", None):
            raise ValueError("Unknown judge outcome")


@dataclass(frozen=True)
class Counts:
    requested: int
    valid: int
    missing: int
    errors: int
    empty: int
    malformed: int
    invalid: int
    deferred: int
    unreviewed: int
    omitted_failures: int
    omitted_passes: int

    @property
    def failed(self) -> int:
        return self.errors + self.empty + self.malformed + self.invalid


@dataclass(frozen=True)
class Calibration:
    sensitivity: Proportion
    specificity: Proportion


@dataclass(frozen=True)
class HumanEstimate:
    rate: Proportion
    interval: Interval | None


@dataclass(frozen=True)
class Sample:
    rows: tuple[Observation, ...]
    selection: Selection = "unknown"
    independent_labels: bool = False

    def __post_init__(self) -> None:
        if len(self.inputs) != len(self.rows):
            raise ValueError("Select one execution per input before scoring")

    @property
    def inputs(self) -> frozenset[str]:
        return frozenset(row.input_id for row in self.rows)

    @property
    def counts(self) -> Counts:
        judges = Counter(row.judge for row in self.rows)
        human = Counter(row.human for row in self.rows)
        omitted = Counter(row.human for row in self.rows if row.judge not in ("pass", "fail"))
        return Counts(
            requested=len(self.rows),
            valid=judges["pass"] + judges["fail"],
            missing=judges[None],
            errors=judges["error"],
            empty=judges["empty"],
            malformed=judges["malformed"],
            invalid=judges["invalid"],
            deferred=human["defer"],
            unreviewed=human[None],
            omitted_failures=omitted["fail"],
            omitted_passes=omitted["pass"],
        )

    @property
    def calibration(self) -> Calibration:
        pairs = Counter((row.human, row.judge) for row in self.rows)
        caught = pairs["fail", "fail"]
        cleared = pairs["pass", "pass"]
        return Calibration(
            Proportion(caught, caught + pairs["fail", "pass"]),
            Proportion(cleared, cleared + pairs["pass", "fail"]),
        )

    @property
    def raw(self) -> Proportion:
        return Proportion(sum(row.judge == "fail" for row in self.rows), self.counts.valid)

    @property
    def can_validate(self) -> bool:
        counts = self.counts
        return (
            self.independent_labels
            and self.selection in ("random", "stratified")
            and counts.valid == counts.requested
            and not counts.deferred
            and not counts.unreviewed
        )

    def errors(
        self, miss_limit: float | None, false_alarm_limit: float | None
    ) -> tuple[Assessment, Assessment]:
        calibration = self.calibration
        ready = self.can_validate
        return (
            assess(calibration.sensitivity.complement(), miss_limit, independent=ready),
            assess(calibration.specificity.complement(), false_alarm_limit, independent=ready),
        )

    def human_estimate(self) -> HumanEstimate | None:
        if not self.rows or self.selection not in ("random", "batch"):
            return None
        humans = Counter(row.human for row in self.rows)
        if humans["defer"] or humans[None]:
            return None
        rate = Proportion(humans["fail"], len(self.rows))
        return HumanEstimate(rate, wilson(rate) if self.selection == "random" else None)
