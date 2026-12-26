from collections.abc import Callable
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPSConnection
from urllib.parse import SplitResult, urlsplit

from faultbook.judges.checks import AskModel, ModelName, Payload, Snapshot
from faultbook.judges.paid.config import ModelConfig, Rates
from faultbook.judges.paid.formats import parse_reply, render
from faultbook.judges.paid.models import ModelOption
from faultbook.judges.paid.provider import Estimate, ProviderError, Reply
from faultbook.judges.paid.request import MAX_OUTPUT_TOKENS, likely_tokens
from faultbook.judges.paid.transport import TIMEOUT_SECONDS, credential, post


def _maximum(rates: Rates) -> int:
    return rates.price.amount(rates.max_input_tokens, MAX_OUTPUT_TOKENS)


def _connect(url: SplitResult) -> HTTPConnection:
    connection = HTTPSConnection if url.scheme == "https" else HTTPConnection
    return connection(url.netloc, timeout=TIMEOUT_SECONDS)


@dataclass(frozen=True)
class ConfiguredProvider:
    config: ModelConfig
    key: str | None = field(repr=False)
    connect: Callable[[SplitResult], HTTPConnection] = _connect

    @property
    def models(self) -> tuple[ModelOption, ...]:
        config = self.config
        rates = config.price
        if rates == "free":
            price = "No charge"
            basis = "Verify that the service is free as configured."
        else:
            price = rates.price.describe()
            basis = (
                f"The maximum uses the configured service limit of {rates.max_input_tokens:,} "
                f"input and {MAX_OUTPUT_TOKENS} output tokens per request at {price}."
            )
        return (
            ModelOption(
                rule=AskModel(check="model", model=config.model, target=config.target),
                label=f"{config.name} · {config.model} · {price}",
                destination=config.destination,
                missing_key=None if self.key else config.key_env,
                cost_basis=basis,
                notice="Check the service's retention and forwarding settings before sending.",
            ),
        )

    def render(self, snapshot: Snapshot, payload: Payload) -> str:
        return render(self.config.protocol, snapshot, payload)

    def estimate(self, model: ModelName, body: str) -> Estimate:
        rates = self.config.price
        if rates == "free":
            return Estimate(0, 0)
        maximum = _maximum(rates)
        likely = rates.price.amount(*likely_tokens(body))
        return Estimate(min(likely, maximum), maximum)

    def charge(self, model: ModelName, reply: Reply) -> int:
        rates = self.config.price
        if rates == "free":
            return 0
        cost = rates.price.amount(reply.inputs, reply.outputs)
        # The configured rates cannot establish what a substitute model cost.
        return cost if reply.model == model else max(cost, _maximum(rates))

    def send(self, body: str) -> Reply:
        config = self.config
        url = urlsplit(config.destination)
        headers: dict[str, str] = {}
        if config.protocol == "messages":
            headers["anthropic-version"] = "2026-10-21"
        if config.key_env:
            key = credential(self.key, config.key_env)
            if config.protocol == "messages":
                headers["x-api-key"] = key
            else:
                headers["Authorization"] = f"Bearer {key}"
        status, raw = post(self.connect(url), url.path, body, service=config.name, headers=headers)
        if status != 200:
            advice = "Check the service." if config.price == "free" else "Check the charge."
            raise ProviderError(f"{config.name} returned status {status}. {advice}")
        return parse_reply(config.protocol, raw, metered=config.price != "free").protect_key(
            self.key
        )
