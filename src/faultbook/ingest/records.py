"""Internal reader contract. Yield one Record per located fragment, in file order."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal, TypeGuard, get_args

from pydantic import with_config

from .jsonl import ADAPTER as JSONL_ADAPTER

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None
type Identity = str | int
type Split = Literal["development", "test", "audit"]
SPLITS: tuple[Split, ...] = get_args(Split.__value__)


class Absent(Enum):
    VALUE = "absent"


ABSENT = Absent.VALUE
_ENCODER = json.JSONEncoder(sort_keys=True, separators=(",", ":"), allow_nan=False)


def canonical(value: Json) -> str:
    """Compare decoded JSON without losing type, string content or array order."""
    _validate_json(value)
    return _ENCODER.encode(value)


def _validate_json(value: Json) -> None:
    # json.dumps silently turns integer keys into strings and tuples into arrays.
    if type(value) is dict:
        for key, child in value.items():
            if type(key) is not str:
                raise ValueError("Expected a JSON object with string keys")
            _validate_json(child)
    elif type(value) is list:
        for child in value:
            _validate_json(child)
    elif value is not None and type(value) not in (str, bool, int, float):
        raise ValueError("Expected a JSON value")


def fingerprint(value: Json) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


@with_config(
    strict=True, revalidate_instances="always", allow_inf_nan=False, hide_input_in_errors=True
)
@dataclass(frozen=True)
class Batch:
    source: str
    adapter: str
    mapping: Json = None
    file_fingerprint: str | None = None  # Optional expected SHA-256 of the original bytes.
    origin: str | None = None
    versions: dict[str, Json] = field(default_factory=dict[str, Json])
    selection: Json = None
    split: Split = "development"
    line_delimited: bool = False

    def __post_init__(self) -> None:
        if type(self.line_delimited) is not bool:
            raise ValueError("Expected a boolean line scope")
        if self.adapter == JSONL_ADAPTER:
            object.__setattr__(self, "line_delimited", True)

    @property
    def mapping_fingerprint(self) -> str:
        # Keep existing file-scoped fingerprints valid on upgrade.
        if self.line_delimited:
            return fingerprint([self.adapter, self.mapping, "line"])
        return fingerprint([self.adapter, self.mapping])


@dataclass(frozen=True)
class Location:
    line: int
    pointer: str = ""

    def __post_init__(self) -> None:
        if (
            type(self.line) is not int
            or self.line < 1
            or type(self.pointer) is not str
            or (self.pointer and not self.pointer.startswith("/"))
            or re.search(r"~(?![01])", self.pointer)
        ):
            raise ValueError("Expected a one-based line and a JSON Pointer")


@dataclass(frozen=True)
class Outcome:
    """None on the containing record means no observation yet. Missing is explicit."""

    state: Literal["response", "error", "missing"]
    value: Json | Absent = ABSENT
    truncated: bool = False

    def __post_init__(self) -> None:
        if self.state not in ("response", "error", "missing") or type(self.truncated) is not bool:
            raise ValueError("Invalid outcome state or truncation flag")
        if self.state == "response" and self.value is ABSENT:
            raise ValueError("A response needs a value")
        if self.state == "missing" and (self.value is not ABSENT or self.truncated):
            raise ValueError("A missing response cannot carry data")


@dataclass(frozen=True)
class Part:
    """Use a stable key within the item or step, e.g. 'messages/0/content/1'."""

    key: str
    kind: str
    value: Json
    truncated: bool = False

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value.strip() for value in (self.key, self.kind)):
            raise ValueError("Expected a part key and kind")
        if type(self.truncated) is not bool:
            raise ValueError("Invalid part truncation flag")


@dataclass(frozen=True)
class Step:
    step_id: Identity | None
    parent_id: Identity | None = None
    name: str | None = None
    start_ns: int | None = None
    end_ns: int | None = None
    status: str | None = None
    signals: dict[str, Json] = field(default_factory=dict[str, Json])
    attributes: dict[str, Json] = field(default_factory=dict[str, Json])
    parts: tuple[Part, ...] = ()
    outcome: Outcome | None = None

    def __post_init__(self) -> None:
        for timestamp in (self.start_ns, self.end_ns):
            if timestamp is not None and type(timestamp) is not int:
                raise ValueError("Expected integer nanoseconds")
        for text in (self.name, self.status):
            if text is not None and type(text) is not str:
                raise ValueError("Expected step text")


def valid_grader_version(value: object) -> TypeGuard[str]:
    return (
        type(value) is str
        and len(value) <= 256
        and bool(value.strip())
        and not re.search(r"[\ud800-\udfff]", value)
    )


@dataclass(frozen=True)
class ExternalGrade:
    passed: bool | None
    error: Json
    version: str | None

    def __post_init__(self) -> None:
        if self.passed is not None and type(self.passed) is not bool:
            raise ValueError("Invalid external decision")
        if self.version is not None and not valid_grader_version(self.version):
            raise ValueError("Invalid external version")


@dataclass(frozen=True)
class Record:
    """Repeat execution and step IDs to add evidence. Omit unknown fields."""

    location: Location
    execution_id: Identity | None = None
    input_id: Identity | None = None
    input: Json | Absent = ABSENT
    outcome: Outcome | None = None
    reference: Json | Absent = ABSENT
    conversation_id: Identity | None = None
    metadata: dict[str, Json] = field(default_factory=dict[str, Json])
    parts: tuple[Part, ...] = ()
    steps: tuple[Step, ...] = ()
    external: ExternalGrade | None = None
