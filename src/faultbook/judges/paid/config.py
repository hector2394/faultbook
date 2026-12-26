import os
import re
import tomllib
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import ConfigDict, Field, ValidationError, field_validator, model_validator

from faultbook.judges.checks import ModelName, ModelTarget, Strict
from faultbook.judges.paid.prices import Price

type Format = Literal["chat", "responses", "messages", "ollama", "judge"]


class Rates(Strict):
    model_config = ConfigDict(frozen=True)
    input_cents: int = Field(ge=0, le=1_000_000)
    output_cents: int = Field(ge=0, le=1_000_000)
    max_input_tokens: int = Field(ge=1, le=10_000_000)

    @property
    def price(self) -> Price:
        return Price(self.input_cents, self.output_cents)


class ModelConfig(Strict):
    model_config = ConfigDict(frozen=True)
    name: str
    protocol: Format
    destination: str
    model: ModelName
    key_env: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
    price: Rates | Literal["free"]

    @property
    def target(self) -> ModelTarget:
        return ModelTarget(name=self.name, protocol=self.protocol, destination=self.destination)

    @field_validator("destination")
    @classmethod
    def validate_destination(cls, value: str) -> str:
        if not re.fullmatch(r"https?://[A-Za-z0-9.\[\]:_-]+/[A-Za-z0-9._~:/+-]*", value):
            raise ValueError("Use a full endpoint without credentials, query or fragment")
        url = urlsplit(value)
        if not url.hostname or url.port == 0 or url.netloc.endswith(":"):
            raise ValueError("Invalid host or port")
        if "//" in url.path or {"..", "."}.intersection(url.path.split("/")):
            raise ValueError("Use the exact endpoint path")
        if url.scheme == "http" and url.hostname not in ("127.0.0.1", "::1"):
            raise ValueError("Use HTTPS outside loopback")
        return value

    @model_validator(mode="after")
    def validate_model(self) -> Self:
        if self.key_env == "OPENAI_API_KEY":
            raise ValueError("Use a separate key for configured models")
        if isinstance(self.price, Rates) and not any(self.price.price):
            raise ValueError("Declare free models explicitly")
        if self.target.name.strip() != self.name:
            raise ValueError("Invalid model name")
        return self


class ModelSettings(Strict):
    include_builtins: bool = True
    models: list[ModelConfig] = Field(max_length=128)


class ConfigurationError(ValueError):
    pass


def read_models() -> ModelSettings:
    path = os.environ.get("FAULTBOOK_MODELS")
    if path is None:
        return ModelSettings(models=[])
    try:
        with Path(path).expanduser().open("rb") as source:
            settings = ModelSettings.model_validate(tomllib.load(source))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        raise ConfigurationError("Could not read FAULTBOOK_MODELS as a TOML file.") from None
    except ValidationError as error:
        problem = error.errors(include_input=False, include_context=False)[0]
        fields = problem["loc"]
        if problem["type"] == "extra_forbidden":
            fields = fields[:-1]
        location = ".".join(str(key) for key in fields) or "models"
        raise ConfigurationError(f"Check FAULTBOOK_MODELS at {location}.") from None
    models = settings.models
    if len({(m.name.casefold(), m.model) for m in models}) != len(models):
        raise ConfigurationError("Choose distinct service and model pairs in FAULTBOOK_MODELS.")
    return settings


def read_key(name: str | None) -> str | None:
    return (os.environ.get(name, "").strip() or None) if name else None
