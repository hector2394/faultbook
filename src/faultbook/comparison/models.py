from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from faultbook.api.models import TraceSpan
from faultbook.ingest.item_search import OutcomeState

BatchKey = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
ItemKey = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
type Change = Literal[
    "regressed",
    "recovered",
    "both_completed",
    "both_failed",
    "incomplete",
    "unpaired",
    "unresolved",
    "same_run",
]


class SavedBatch(BaseModel):
    id: str
    filename: str
    source: str
    versions: dict[str, str]
    attempts: int


class BatchPair(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    before: BatchKey
    after: BatchKey


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    side: Literal["before", "after"]
    key: ItemKey


class Compare(BatchPair):
    choices: list[Pick] = Field(default_factory=list[Pick], max_length=1000)
    filter: Change | None = None
    page: int = Field(default=1, ge=1, le=10_000_000)


class InspectPair(BatchPair):
    left: ItemKey
    right: ItemKey


class Attempt(BaseModel):
    key: str
    execution: str | None
    state: OutcomeState
    review: Literal["Pass", "Fail", "Defer"] | None
    selected: bool = False


class Pair(BaseModel):
    input_id: str | None
    change: Change
    before: list[Attempt]
    after: list[Attempt]


class Comparison(BaseModel):
    counts: dict[Change, int]
    comparable: int
    before_completed: int
    after_completed: int
    total: int
    more: bool
    rows: list[Pair]


class Difference(BaseModel):
    kind: Literal["tool", "evidence", "unavailable", "unchanged"]
    position: int | None = None
    before: str | None = None
    after: str | None = None
    before_call: TraceSpan | None = None
    after_call: TraceSpan | None = None
    shortened: bool = False
