import re
from typing import Annotated, Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator

from faultbook.review.models import Text

type EvidenceField = Literal["input", "answer", "tool_errors"]
type Evidence = dict[EvidenceField, str | int]
_PLACEHOLDER = re.compile(r"{(input|answer|tool_errors)}")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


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


class Settings(Strict):
    instructions: Text
    fields: list[EvidenceField] = Field(min_length=1, max_length=3)
    rule: Annotated[Contains | Length | ToolErrors, Field(discriminator="check")]

    @model_validator(mode="after")
    def validate_fields(self) -> Self:
        fields = set(self.fields)
        if len(fields) != len(self.fields):
            raise ValueError("Duplicate field")
        if isinstance(self.rule, ToolErrors):
            if fields != {"tool_errors"}:
                raise ValueError("Select tool errors only")
        elif "tool_errors" in fields:
            raise ValueError("Choose text fields")
        placeholders = _PLACEHOLDER.findall(self.instructions)
        remainder = _PLACEHOLDER.sub("", self.instructions)
        if (
            "{" in remainder
            or "}" in remainder
            or len(placeholders) != len(set(placeholders))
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
    criteria: Criteria
    settings: Settings
    check_version: int
    output: str


class Payload(Strict):
    judge: Snapshot
    evidence: Evidence
    instructions: str


class Result(Strict):
    status: Literal["Pass", "Fail", "Missing evidence", "Check error"]
    reason: Text


def render(snapshot: Snapshot, evidence: Evidence) -> Payload:
    instructions = _PLACEHOLDER.sub(
        lambda match: str(evidence[cast(EvidenceField, match[1])]), snapshot.settings.instructions
    )
    return Payload(judge=snapshot, evidence=evidence, instructions=instructions)


def evaluate(payload: Payload) -> Result:
    rule = payload.judge.settings.rule
    evidence = payload.evidence
    if isinstance(rule, ToolErrors):
        count = int(evidence["tool_errors"])
        failed = count > rule.allowed
        reason = f"{count} recorded tool errors, {rule.allowed} allowed."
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
