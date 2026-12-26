import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPSConnection

from pydantic import BaseModel, Field, ValidationError

from faultbook.judges.checks import AskModel, ModelName, Payload, Result, Snapshot
from faultbook.judges.paid.models import ModelOption
from faultbook.judges.paid.prices import PRICES, charge
from faultbook.judges.paid.provider import Estimate, ProviderError, Reply, read_answer
from faultbook.judges.paid.provider import Rejected as RequestRejected
from faultbook.judges.paid.request import likely_cost, maximum_cost, render_request
from faultbook.judges.paid.transport import TIMEOUT_SECONDS, credential, post

HOST = "api.openai.com"
_PATH = "/v1/responses"
_REFUSALS = {"invalid_prompt", "bio_policy", "misalignment_policy_violation"}
_NO_CREDIT = {"credit_balance_exhausted", "insufficient_quota"}
_REJECTIONS = {
    401: "OpenAI refused the API key. Check OPENAI_API_KEY and restart faultbook.",
    403: "OpenAI refused access from this account or region.",
    404: "This OpenAI account cannot use the selected model.",
    429: "OpenAI asked to slow down. Wait a minute, then continue.",
}


class Rejected(RequestRejected):
    def __init__(self, message: str, code: str = "") -> None:
        super().__init__(
            message,
            refused=code if code in _REFUSALS else "",
            too_long=code == "context_length_exceeded",
        )


class _Part(BaseModel):
    type: str
    text: str = ""


class _Output(BaseModel):
    type: str = "message"
    content: list[_Part] | None = None


class _Usage(BaseModel):
    input_tokens: int = Field(ge=0, le=1_000_000_000)
    output_tokens: int = Field(ge=0, le=1_000_000_000)


class _Response(BaseModel):
    model: str
    status: str
    output: list[_Output]
    usage: _Usage | None = None


def _connect() -> HTTPConnection:
    return HTTPSConnection(HOST, timeout=TIMEOUT_SECONDS)


@dataclass(frozen=True)
class OpenAI:
    key: str = field(repr=False)
    connect: Callable[[], HTTPConnection] = _connect

    @property
    def models(self) -> tuple[ModelOption, ...]:
        return tuple(
            ModelOption(
                rule=AskModel(check="model", model=model),
                label=f"OpenAI · {model} · {price.describe()}",
                destination=HOST,
                notice=(
                    "Faultbook asks OpenAI not to store requests. OpenAI may keep abuse "
                    "monitoring logs for 30 days by default and longer in some cases."
                ),
                cost_basis="The maximum covers one token per byte, formatting and a full answer.",
                missing_key=None if self.key else "OPENAI_API_KEY",
            )
            for model, price in PRICES.items()
        )

    def render(self, snapshot: Snapshot, payload: Payload) -> str:
        return render_request(snapshot, payload)

    def estimate(self, model: ModelName, body: str) -> Estimate:
        return Estimate(likely_cost(model, body), maximum_cost(model, body))

    def charge(self, model: ModelName, reply: Reply) -> int:
        return charge(model, reply.inputs, reply.outputs)

    def send(self, body: str) -> Reply:
        try:
            key = credential(self.key, "OPENAI_API_KEY")
            status, raw = post(
                self.connect(),
                _PATH,
                body,
                service="OpenAI",
                headers={"Authorization": f"Bearer {key}"},
            )
        except RequestRejected as error:
            raise Rejected(str(error)) from error
        if 400 <= status < 500:
            raise _rejection(status, raw, self.key)
        if status != 200:
            raise ProviderError(f"OpenAI returned status {status}. Continue later.")
        return parse_reply(raw).protect_key(self.key)


def _rejection(status: int, raw: bytes, key: str) -> Rejected:
    try:
        code = str(json.loads(raw)["error"]["code"])
    except (ValueError, KeyError, TypeError):
        code = ""
    # The code comes from the network, so show it only in the documented form.
    code = code if key not in code and re.fullmatch(r"[a-z_]{1,60}", code) else ""
    if code in _NO_CREDIT:
        return Rejected("This OpenAI account has no credit left.", code)
    message = _REJECTIONS.get(status, f"OpenAI rejected the request ({code or status}).")
    return Rejected(message, code)


def parse_reply(raw: bytes, *, metered: bool = True) -> Reply:
    try:
        response = _Response.model_validate_json(raw, strict=True)
    except ValidationError:
        raise ProviderError("The judge service sent an unreadable reply.") from None
    if metered and not response.usage:
        raise ProviderError("The judge service omitted its token usage. Check the charge.")
    return Reply(
        model=response.model,
        inputs=response.usage.input_tokens if response.usage else 0,
        outputs=response.usage.output_tokens if response.usage else 0,
        result=_read_answer(response),
    )


def _read_answer(response: _Response) -> Result:
    parts = [part for output in response.output for part in output.content or []]
    return read_answer(
        "".join(part.text for part in parts if part.type == "output_text"),
        finished=response.status == "completed"
        and all(item.type in ("message", "reasoning") for item in response.output)
        and all(part.type == "output_text" for part in parts),
        declined=any(part.type == "refusal" for part in parts),
    )
