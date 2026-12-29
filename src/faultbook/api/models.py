from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    model_validator,
)

from faultbook.ingest.item_search import ItemFilter, OutcomeState
from faultbook.ingest.otlp.genai import Operation
from faultbook.ingest.records import Json, Split
from faultbook.ingest.ui_jobs import ImportFormat as ImportFormat
from faultbook.ingest.ui_jobs import Receipt as Receipt

type ValueKind = Literal["null", "boolean", "integer", "number", "string", "object", "array"]
type ToolFlag = Literal["failed", "missing", "empty", "truncated"]


def value_kind(value: Json) -> ValueKind:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    return "object" if isinstance(value, dict) else "array"


def _confirm_actual_response(value: object) -> object:
    if value is not True:
        raise ValueError("Confirm the actual response")
    return value


type ConfirmedResponse = Annotated[Literal[True], BeforeValidator(_confirm_actual_response)]


class MappingChoices(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    input: str
    response: str
    response_confirmed: ConfirmedResponse
    reference: str | None = None
    error: str | None = None
    missing: str | None = None
    input_id: str | None = None
    execution_id: str | None = None
    evidence: str | None = None
    external_verdict: str | None = None
    external_error: str | None = None
    external_version: str | None = None
    metadata: list[str] = Field(default_factory=list)


class MapImport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    template: dict[str, JsonValue]
    mapping: MappingChoices


class ReuseMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    saved_revision: str = Field(pattern=r"^[a-f0-9]{32}$")
    response_confirmed: ConfirmedResponse


def _printable_text(value: str) -> str:
    cleaned = value.strip()
    if not cleaned or not value.isprintable():
        raise ValueError("Expected printable provenance text")
    return cleaned


type SourceText = Annotated[
    str, Field(min_length=1, max_length=128), AfterValidator(_printable_text)
]
type ProvenanceText = Annotated[
    str, Field(min_length=1, max_length=256), AfterValidator(_printable_text)
]
type ProcedureText = Annotated[
    str, Field(min_length=1, max_length=512), AfterValidator(_printable_text)
]


class SamplingSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    method: Literal["unknown", "challenge", "random"]
    population: ProvenanceText | None = None
    procedure: ProcedureText | None = None

    @model_validator(mode="after")
    def require_random_record(self) -> Self:
        if self.method == "random" and (self.population is None or self.procedure is None):
            raise ValueError("A random selection needs a population and a procedure")
        return self


class ProducerVersions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    producer: SourceText | None = None
    model: SourceText | None = None
    prompt: SourceText | None = None
    code: SourceText | None = None
    tools: SourceText | None = None
    dataset: SourceText | None = None


class StartImport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source: SourceText
    split: Split = "development"
    selection: SamplingSelection | None = None
    origin: ProvenanceText | None = None
    versions: ProducerVersions | None = None
    template: dict[str, JsonValue] | None = None
    mapping: MappingChoices | None = None


class ProblemResponse(BaseModel):
    detail: str


class ItemSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    search: str = Field(default="", max_length=256)
    filter: ItemFilter = "all"
    page: int = Field(default=0, ge=0, le=2**31 - 1)


class ItemKey(BaseModel):
    id: str


class Items(BaseModel):
    items: list[ItemKey]


class Outcome(BaseModel):
    state: OutcomeState
    text: str | None = None
    kind: ValueKind | None = None


class TraceValue(BaseModel):
    text: str
    kind: ValueKind


class TraceSpan(BaseModel):
    id: str | None
    name: str | None
    operation: Operation
    fields: dict[str, str]
    conflicts: list[str]
    conflict_values: dict[str, list[TraceValue]]
    tool_flags: list[ToolFlag]


class TraceEvidence(BaseModel):
    model_calls: int
    elapsed_ns: str | None
    unlinked_logs: int
    unlinked_log_evidence: list[TraceSpan]
    truncated: bool
    spans: list[TraceSpan]


class EvidenceValue(BaseModel):
    text: str
    kind: ValueKind
    truncated: bool


class EvidenceFact(BaseModel):
    label: str
    step_id: str | None = None
    value: EvidenceValue


type ReviewField = (
    EvidenceValue | Literal["missing", "ambiguous", "conflicting", "unavailable", "error"]
)


class ReviewSummary(BaseModel):
    question: ReviewField
    answer: ReviewField
    retry: str | None


class DevelopmentItem(ItemKey):
    evidence: list[EvidenceFact] = Field(default_factory=list[EvidenceFact])
    review: ReviewSummary | None = None
    source: str
    execution_id: str | None
    execution_id_kind: Literal["integer", "string"] | None
    input: str | None
    input_kind: ValueKind | None
    reference: str | None
    reference_kind: ValueKind | None
    outcome: Outcome
    conflicting: bool | None
    unresolved: bool
    trace: TraceEvidence | None
    trace_unavailable: bool
