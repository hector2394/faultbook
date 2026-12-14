from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from faultbook.api.models import ValueKind

type ReviewAction = Literal["choose_field", "replay", "separate", "choose_input"]


class EvidenceValue(BaseModel):
    text: str
    kind: ValueKind
    truncated: bool


class SelectionProvenance(BaseModel):
    method: Literal["unknown", "challenge", "random"]
    owner_declared: bool


class EvidenceSource(BaseModel):
    id: str
    source: str
    filename: str | None
    adapter: str
    origin: str | None
    versions: dict[str, str]
    selection: SelectionProvenance | None = None


class EvidenceFact(BaseModel):
    label: str
    step_id: str | None = None
    value: EvidenceValue


class EvidenceHistory(BaseModel):
    entries: list[EvidenceSource]
    truncated: bool


class HistoricalEvidence(BaseModel):
    entry: EvidenceSource
    input_id: EvidenceValue | None = None
    execution_id: EvidenceValue | None = None
    facts: list[EvidenceFact]
    truncated: bool


class EvidenceChoice(BaseModel):
    id: str
    item: str
    value: EvidenceValue
    sources: list[EvidenceSource]


class FieldConflict(BaseModel):
    label: str
    step_id: str | None = None
    options: list[EvidenceChoice]


class ReviewRun(BaseModel):
    item: str
    source: str
    execution_id: str | None
    input: EvidenceValue | None
    outcome: EvidenceValue | None


class MatchCandidate(BaseModel):
    id: str
    other: ReviewRun


class InputAmbiguity(BaseModel):
    runs: list[ReviewRun]
    options: list[EvidenceChoice]


class ReviewDecision(BaseModel):
    kind: Literal["field", "match", "input"]
    label: str
    step_id: str | None = None
    value: EvidenceValue | None
    decision: Literal["replay", "separate"] | None
    reason: str
    current: bool


class EvidenceReview(BaseModel):
    run: ReviewRun
    snapshot: str | None
    conflicts: list[FieldConflict]
    matches: list[MatchCandidate]
    input: InputAmbiguity | None
    decisions: list[ReviewDecision]
    truncated: bool


def _reason(text: str) -> str:
    reason = text.strip()
    if not reason or not text.isprintable():
        raise ValueError("Expected a reason in printable text")
    return reason


type Reason = Annotated[str, Field(min_length=1, max_length=512), AfterValidator(_reason)]


class EvidenceDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    snapshot: str = Field(pattern=r"^[a-f0-9]{32}$")
    choice: str = Field(pattern=r"^[a-f0-9]{32}$")
    action: ReviewAction
    reason: Reason
