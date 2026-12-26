from dataclasses import dataclass, replace
from typing import Literal, NamedTuple, Protocol

from pydantic import ValidationError

from faultbook.judges.checks import ModelName, Payload, Result, Snapshot, Strict
from faultbook.judges.paid.models import ModelOption
from faultbook.review.models import Text
from faultbook.review.session import ReviewError


class ProviderError(ReviewError):
    """The request may have been processed, so its cost is unknown."""


class Rejected(ProviderError):
    """The service rejected the request before the model ran."""

    def __init__(self, message: str, *, refused: str = "", too_long: bool = False) -> None:
        super().__init__(message)
        self.refused = refused
        self.too_long = too_long


@dataclass(frozen=True)
class Reply:
    model: str
    inputs: int
    outputs: int
    result: Result

    def protect_key(self, key: str | None) -> "Reply":
        if key and key in self.result.reason:
            error = Result(status="Check error", reason="The service echoed its credential.")
            return replace(self, result=error)
        return self


class Estimate(NamedTuple):
    likely: int
    maximum: int


class Provider(Protocol):
    @property
    def models(self) -> tuple[ModelOption, ...]: ...

    def render(self, snapshot: Snapshot, payload: Payload) -> str: ...

    def estimate(self, model: ModelName, body: str) -> Estimate: ...

    def charge(self, model: ModelName, reply: Reply) -> int: ...

    def send(self, body: str) -> Reply: ...


class _Answer(Strict):
    reason: Text
    verdict: Literal["Pass", "Fail"]


def read_answer(text: str, *, finished: bool, declined: bool = False) -> Result:
    if declined:
        return Result(status="Check error", reason="The model declined to answer.")
    if not finished:
        return Result(status="Check error", reason="The model did not finish its answer.")
    try:
        answer = _Answer.model_validate_json(text)
    except ValidationError:
        return Result(status="Check error", reason="The answer did not follow the format.")
    return Result(status=answer.verdict, reason=answer.reason)
