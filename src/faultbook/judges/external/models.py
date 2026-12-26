from typing import Literal

from pydantic import BaseModel, Field

from faultbook.comparison.models import BatchKey
from faultbook.judges.checks import Strict


class ListVerdicts(Strict):
    kind: Literal["list"]


class RevealVerdicts(Strict):
    kind: Literal["reveal"]
    batch: BatchKey
    token: BatchKey
    page: int = Field(default=1, ge=1, le=10_000_000)


class VerdictBatch(BaseModel):
    id: str
    filename: str
    source: str
    token: str
    total: int
    remaining: int


class ExternalResult(BaseModel):
    key: str
    execution: str
    version: str | None
    human: Literal["Pass", "Fail"]
    verdict: Literal["Pass", "Fail", "Ungraded", "Error"]
    error: str | None
    stale: bool


class VerdictSummary(BaseModel):
    version: str | None
    graded: int = 0
    ungraded: int = 0
    errors: int = 0
    stale: int = 0
    misses: int = 0
    false_alarms: int = 0
    failures: int = 0
    passes: int = 0

    def add(self, result: ExternalResult) -> None:
        if result.stale:
            self.stale += 1
        elif result.verdict == "Error":
            self.errors += 1
        elif result.verdict == "Ungraded":
            self.ungraded += 1
        else:
            self.graded += 1
            if result.human == "Fail":
                self.failures += 1
                self.misses += result.verdict == "Pass"
            else:
                self.passes += 1
                self.false_alarms += result.verdict == "Fail"


class VerdictReport(BaseModel):
    batch: str
    summaries: list[VerdictSummary]
    rows: list[ExternalResult]
    more: bool
    page: int


class ExternalVerdicts(BaseModel):
    batches: list[VerdictBatch]
    report: VerdictReport | None = None
