import re
from typing import Annotated, Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator

from faultbook.ingest.records import Json
from faultbook.judges.measurements import check_measurement
from faultbook.judges.numbers import find_unmatched
from faultbook.review.models import Text

type EvidenceField = Literal["input", "answer", "tool_errors", "tool_results"]
type ModelName = Annotated[str, Field(min_length=1, max_length=256, pattern=r"^[!-~]+$")]
_PLACEHOLDER = re.compile(r"{(input|answer|tool_errors)}")
_LISTED_NUMBERS = 10
_LISTED_LENGTH = 1000


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ToolResult(Strict):
    tool: str | None
    arguments: Json
    result: Json
    failed: bool


class ToolErrorRange(Strict):
    minimum: int
    maximum: int | None

    def __str__(self) -> str:
        if self.maximum is None:
            return f"at least {self.minimum}"
        return f"{self.minimum} to {self.maximum}"


type Evidence = dict[EvidenceField, str | int | ToolErrorRange | list[ToolResult]]


class Contains(Strict):
    check: Literal["contains"]
    text: Text
    case_sensitive: bool


class Length(Strict):
    check: Literal["length"]
    maximum: int = Field(ge=1, le=1_000_000)


class ToolErrors(Strict):
    check: Literal["tool_errors"]
    allowed: int = Field(ge=0, le=31)


class Numbers(Strict):
    check: Literal["numbers"]


class Measurements(Strict):
    check: Literal["measurement"]


class Reply(Strict):
    check: Literal["reply"]


class ModelTarget(Strict):
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,62}$")
    protocol: str = Field(min_length=1, max_length=32)
    destination: str = Field(min_length=1, max_length=1024)


class AskModel(Strict):
    check: Literal["model"]
    model: ModelName
    # Older revisions identify the built-in service by model alone.
    target: ModelTarget | None = None


Rule = Annotated[
    Contains | Length | ToolErrors | Numbers | Measurements | Reply | AskModel,
    Field(discriminator="check"),
]


class Settings(Strict):
    instructions: Text
    fields: list[EvidenceField] = Field(min_length=1, max_length=4)
    rule: Rule

    @model_validator(mode="after")
    def validate_fields(self) -> Self:
        fields = set(self.fields)
        if len(fields) != len(self.fields):
            raise ValueError("Duplicate field")
        if isinstance(self.rule, ToolErrors):
            if fields != {"tool_errors"}:
                raise ValueError("Select tool errors only")
        elif isinstance(self.rule, Numbers | Measurements):
            if fields != {"input", "answer", "tool_results"}:
                raise ValueError("Select the input, answer and tool results")
        elif isinstance(self.rule, Reply):
            if fields != {"answer"}:
                raise ValueError("Select the answer only")
        elif "tool_errors" in fields:
            raise ValueError("Choose text fields")
        elif "tool_results" in fields and not isinstance(self.rule, AskModel):
            raise ValueError("This check cannot read tool results")
        placeholders = _PLACEHOLDER.findall(self.instructions)
        remainder = _PLACEHOLDER.sub("", self.instructions)
        if (
            "{" in remainder
            or "}" in remainder
            or len(placeholders) != len(set(placeholders))
            or (placeholders and isinstance(self.rule, AskModel))
            or not fields.issuperset(placeholders)
        ):
            raise ValueError("Use placeholders for selected fields only")
        return self


class Criteria(Strict):
    mode: int
    rubric: int
    definition: str
    rule: str
    passed: str
    failed: str


class Snapshot(Strict):
    approvals: list[str] = Field(default_factory=list)
    criteria: Criteria
    settings: Settings
    check_version: int
    output: str


class Payload(Strict):
    rule: Rule
    evidence: Evidence
    retry: str | None = Field(default=None, exclude_if=lambda value: value is None)


class Result(Strict):
    status: Literal["Pass", "Fail", "Missing evidence", "Check error"]
    reason: Text


def render(settings: Settings, evidence: Evidence) -> str:
    return _PLACEHOLDER.sub(
        lambda match: str(evidence[cast(EvidenceField, match[1])]), settings.instructions
    )


def _successful_results(evidence: Evidence) -> list[Json]:
    tools = cast(list[ToolResult], evidence["tool_results"])
    return [tool.result for tool in tools if not tool.failed]


def _list_numbers(numbers: list[str]) -> str:
    listed = ", ".join(numbers[:_LISTED_NUMBERS])[:_LISTED_LENGTH]
    more = len(numbers) - _LISTED_NUMBERS
    return f"{listed} and {more} more" if more > 0 else listed


def _tool_verdict(count: int | ToolErrorRange, allowed: int, retry: str | None) -> Result:
    if isinstance(count, int):
        status = "Fail" if count > allowed else "Pass"
        # Older revisions have no retry note and retain their original wording.
        noun = "error" if count == 1 and retry else "errors"
        reason = f"{count} recorded tool {noun}, {allowed} allowed."
    else:
        noun = "error" if count.minimum == 1 else "errors"
        reason = (
            f"At least {count.minimum} tool {noun}" if count.minimum else "No confirmed tool errors"
        )
        if count.maximum is None:
            reason += ". Calls may be missing."
        else:
            reason += f", at most {count.maximum}."
        reason += f" The limit is {allowed}."
        if count.minimum > allowed:
            status = "Fail"
        elif count.maximum is not None and count.maximum <= allowed:
            status = "Pass"
        else:
            status = "Missing evidence"
    return Result(status=status, reason=f"{reason} {retry}" if retry else reason)


def evaluate(payload: Payload) -> Result:
    rule = payload.rule
    evidence = payload.evidence
    if isinstance(rule, AskModel):
        raise TypeError("A model judge needs an approved request")
    if isinstance(rule, ToolErrors):
        count = cast(int | ToolErrorRange, evidence["tool_errors"])
        return _tool_verdict(count, rule.allowed, payload.retry)
    elif isinstance(rule, Measurements):
        status, reason = check_measurement(
            str(evidence["input"]), str(evidence["answer"]), _successful_results(evidence)
        )
        return Result(status=status, reason=reason)
    elif isinstance(rule, Numbers):
        unmatched = find_unmatched(
            str(evidence["answer"]), [str(evidence["input"]), *_successful_results(evidence)]
        )
        failed = bool(unmatched)
        reason = (
            f"Not in the question or a successful tool result: {_list_numbers(unmatched)}."
            if failed
            else "No unmatched numbers in the answer."
        )
    elif isinstance(rule, Reply):
        failed = not str(evidence["answer"]).strip()
        reason = "The run ended without a reply." if failed else "The run ended with a reply."
    elif isinstance(rule, Length):
        size = sum(len(str(value)) for value in evidence.values())
        failed = size > rule.maximum
        reason = f"{size} characters across selected fields, maximum {rule.maximum}."
    else:

        def normalize(text: str) -> str:
            return text if rule.case_sensitive else text.casefold()

        missing = [
            key
            for key, value in evidence.items()
            if normalize(rule.text) not in normalize(str(value))
        ]
        failed = bool(missing)
        reason = (
            "Required text absent from " + ", ".join(missing) + "."
            if failed
            else "Required text found in every selected field."
        )
    return Result(status="Fail" if failed else "Pass", reason=reason)
