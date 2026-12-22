import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from faultbook.judges.checks import Result
from faultbook.review.models import Text
from faultbook.review.session import ReviewError

HOST = "api.openai.com"
_PATH = "/v1/responses"
_TIMEOUT_SECONDS = 120
_MAX_REPLY_BYTES = 1024**2
_KEY = re.compile(r"[A-Za-z0-9._~+/=-]+")
_NO_CREDIT = {"credit_balance_exhausted", "insufficient_quota"}
_REJECTIONS = {
    401: "OpenAI refused the API key. Check OPENAI_API_KEY and restart faultbook.",
    403: "OpenAI refused access from this account or region.",
    404: "This OpenAI account cannot use the selected model.",
    429: "OpenAI asked to slow down. Wait a minute, then continue.",
}


class ProviderError(ReviewError):
    """The request may have been processed, so its cost is unknown."""


class Rejected(ProviderError):
    """The request was refused before the model ran."""

    def __init__(self, message: str, code: str = "") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Reply:
    model: str
    inputs: int
    outputs: int
    result: Result


class _Part(BaseModel):
    type: str
    text: str = ""


class _Output(BaseModel):
    content: list[_Part] | None = None


class _Usage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class _Response(BaseModel):
    model: str
    status: str
    output: list[_Output]
    usage: _Usage


class _Answer(BaseModel):
    reason: Text
    verdict: Literal["Pass", "Fail"]


def _connect() -> HTTPConnection:
    return HTTPSConnection(HOST, timeout=_TIMEOUT_SECONDS)


@dataclass(frozen=True)
class OpenAI:
    key: str = field(repr=False)
    connect: Callable[[], HTTPConnection] = _connect

    def send(self, body: str) -> Reply:
        connection = self.connect()
        try:
            status, raw = self._post(connection, body)
        finally:
            connection.close()
        if 400 <= status < 500:
            raise _rejection(status, raw)
        if status != 200:
            raise ProviderError(f"OpenAI returned status {status}. Continue later.")
        return parse_reply(raw)

    def _post(self, connection: HTTPConnection, body: str) -> tuple[int, bytes]:
        if not _KEY.fullmatch(self.key):
            raise Rejected(
                "OPENAI_API_KEY contains a space, quote or other unusual character. "
                "Correct it and restart faultbook."
            )
        try:
            connection.connect()
        except OSError as error:
            raise Rejected("Could not reach OpenAI. Check your connection.") from error
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        try:
            connection.request("POST", _PATH, body.encode(), headers)
            response = connection.getresponse()
            return response.status, response.read(_MAX_REPLY_BYTES)
        except (OSError, HTTPException) as error:
            raise ProviderError("OpenAI did not finish answering. Continue later.") from error


def _rejection(status: int, raw: bytes) -> Rejected:
    try:
        code = str(json.loads(raw)["error"]["code"])
    except (ValueError, KeyError, TypeError):
        code = ""
    # The code comes from the network, so show it only in the documented form.
    code = code if re.fullmatch(r"[a-z_]{1,60}", code) else ""
    if code in _NO_CREDIT:
        return Rejected("This OpenAI account has no credit left.", code)
    message = _REJECTIONS.get(status, f"OpenAI rejected the request ({code or status}).")
    return Rejected(message, code)


def parse_reply(raw: bytes) -> Reply:
    try:
        response = _Response.model_validate_json(raw)
    except ValidationError:
        raise ProviderError("OpenAI sent a reply that could not be read.") from None
    return Reply(
        model=response.model,
        inputs=response.usage.input_tokens,
        outputs=response.usage.output_tokens,
        result=_read_answer(response),
    )


def _read_answer(response: _Response) -> Result:
    parts = [part for output in response.output for part in output.content or []]
    if any(part.type == "refusal" for part in parts):
        return Result(status="Check error", reason="The model declined to answer.")
    if response.status != "completed":
        return Result(status="Check error", reason="The model did not finish its answer.")
    try:
        answer = _Answer.model_validate_json("".join(part.text for part in parts))
    except ValidationError:
        return Result(status="Check error", reason="The answer did not follow the format.")
    return Result(status=answer.verdict, reason=answer.reason)
