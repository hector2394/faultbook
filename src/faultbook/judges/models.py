from typing import Literal

from pydantic import Field

from faultbook.judges.checks import Payload, Result, Settings, Snapshot, Strict
from faultbook.judges.paid.models import ModelOption, Quote
from faultbook.review.models import ReviewItem, Text


class SelectJudge(Strict):
    mode: int
    rubric: int


class Inspect(SelectJudge):
    kind: Literal["inspect"]


class Edit(SelectJudge):
    approvals: list[str] = Field(default_factory=list)
    settings: Settings


class PreviewJudge(Edit):
    kind: Literal["preview"]
    execution: str
    revision: int


class SaveJudge(Edit):
    kind: Literal["save"]
    previous: int
    reason: Text


class Transition(SelectJudge):
    kind: Literal["freeze", "quote", "run"]
    candidate: int
    batch: str
    approval: str | None = None


class Reveal(SelectJudge):
    kind: Literal["reveal"]
    run: int
    execution: str
    review_version: int


type JudgeCommand = Inspect | PreviewJudge | SaveJudge | Transition | Reveal


class Candidate(Strict):
    id: int
    snapshot: Snapshot
    reason: str
    frozen: bool
    stale: bool


class Prediction(Strict):
    execution: str
    revision: int
    remaining: int
    stale: bool
    done: bool
    result: Result | None


class Run(Strict):
    id: int
    candidate: int
    status: Literal["running", "complete", "interrupted"]
    problem: str | None
    total: int
    completed: int
    predictions: list[Prediction]


class SourceField(Strict):
    source: str
    field: Literal["input", "answer"]
    path: str
    token: str


class JudgeState(Strict):
    models: list[ModelOption]
    sources: list[SourceField]
    instructions: str | None
    candidates: list[Candidate]
    runs: list[Run]
    batch: str
    items: list[ReviewItem]
    eligible: list[str]
    preview: Payload | None
    request: str | None
    missing: str | None
    quote: Quote | None
