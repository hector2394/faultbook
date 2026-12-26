from typing import Annotated, Literal

from pydantic import Field

from faultbook.api.models import DevelopmentItem
from faultbook.judges.blind.report import BlindPlan, BlindReport, SharedReport
from faultbook.judges.checks import Snapshot, Strict
from faultbook.judges.models import SourceField
from faultbook.judges.paid.models import Quote


class _Select(Strict):
    mode: int


class ListTests(_Select):
    kind: Literal["list"]


class QuoteTest(_Select):
    """Price a new test on the inputs shown, or the unread inputs of a stopped one."""

    kind: Literal["quote"]
    test: int | None = None
    digest: str | None = None
    candidate: int | None = None
    compare: int | None = None


class StartTest(_Select):
    kind: Literal["start"]
    candidate: int
    compare: int | None = None
    plan: BlindPlan
    approvals: list[str]
    digest: str
    confirmed: Literal[True]
    approval: str | None = None
    comparison_approval: str | None = None


class ResumeTest(_Select):
    kind: Literal["resume"]
    test: int
    approval: str | None = None
    comparison_approval: str | None = None


class OpenInput(_Select):
    kind: Literal["open"]
    test: int
    position: int


class LabelInput(_Select):
    kind: Literal["label"]
    test: int
    position: int
    decision: Literal["Present", "Absent", "Defer"]


type BlindCommand = Annotated[
    ListTests | QuoteTest | StartTest | ResumeTest | OpenInput | LabelInput,
    Field(discriminator="kind"),
]


class FrozenJudge(Strict):
    id: int
    snapshot: Snapshot


class LeftOut(Strict):
    """Count reserved inputs a test cannot use: seen before, held by another test, or unusable."""

    seen: int
    held: int
    unusable: int


class LockedInputs(Strict):
    available: int
    left_out: LeftOut
    hand_picked: bool
    digest: str
    sources: list[SourceField]


class BlindTest(Strict):
    id: int
    judge: FrozenJudge
    plan: BlindPlan
    left_out: LeftOut
    stale: bool
    status: Literal["reading", "interrupted", "ready"]
    problem: str | None
    total: int
    read: int
    completed: int
    report: BlindReport | None
    comparison: FrozenJudge | None = None
    comparison_report: BlindReport | None = None
    shared: SharedReport | None = None
    comparison_read: int = 0
    spent: int = 0
    comparison_spent: int = 0


class BlindInput(Strict):
    test: int
    position: int
    evidence: DevelopmentItem | None


class BlindTests(Strict):
    judge: FrozenJudge | None
    locked: LockedInputs | None
    tests: list[BlindTest]
    input: BlindInput | None
    quote: Quote | None
    alternatives: list[FrozenJudge] = Field(default_factory=list[FrozenJudge])
    comparison_quote: Quote | None = None
