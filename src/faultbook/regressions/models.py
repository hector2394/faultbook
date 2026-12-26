from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from faultbook.comparison.models import Attempt, BatchKey, ItemKey, SavedBatch
from faultbook.review.models import Text

type Decision = Literal["Pass", "Fail", "Defer"]
Positive = Annotated[int, Field(gt=0, le=2**53 - 1)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RegressionRule(Request):
    rule: Text
    repair: Text
    preserve: Text


class ListPairs(Request):
    kind: Literal["list"]


class CreatePair(Request):
    kind: Literal["create"]
    failure: Positive
    contrast: Positive
    rule: RegressionRule


class Target(Request):
    pair: ItemKey
    revision: Positive


class RevisePair(Target):
    kind: Literal["revise"]
    rule: RegressionRule
    reason: Text


class ExportPair(Target):
    kind: Literal["export"]


class PreviewPair(Target):
    kind: Literal["preview"]
    batch: BatchKey


class RecordCheck(Target):
    kind: Literal["record"]
    batch: BatchKey
    token: BatchKey
    failure: ItemKey
    contrast: ItemKey
    repair: Decision
    preserve: Decision


type RegressionCommand = (
    ListPairs | CreatePair | RevisePair | ExportPair | PreviewPair | RecordCheck
)


class Example(BaseModel):
    label: int
    outcome: Literal["Pass", "Fail"]
    key: str
    source: str
    input_id: str
    execution: str


class RegressionCheck(BaseModel):
    revision: int
    batch: str
    failure: str
    contrast: str
    repair: Decision
    preserve: Decision
    result: Decision
    current: bool


class RegressionPair(BaseModel):
    id: str
    failure: Example
    contrast: Example
    revision: int
    rule: RegressionRule
    previous: list[RegressionRule]
    reasons: dict[int, str]
    checks: list[RegressionCheck]
    batches: list[str]


class PairPreview(BaseModel):
    pair: str
    revision: int
    batch: str
    token: str
    failure: list[Attempt]
    contrast: list[Attempt]


class PairExport(RegressionRule):
    id: str
    revision: int
    selection: Literal["challenge"]


class RegressionState(BaseModel):
    examples: list[Example]
    pairs: list[RegressionPair]
    batches: list[SavedBatch]
    preview: PairPreview | None = None
    export: PairExport | None = None
