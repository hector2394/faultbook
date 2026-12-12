from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from string import hexdigits

from faultbook.ingest.otlp.recognition import ENVELOPES
from faultbook.ingest.otlp.stream import OtlpError as OtlpError
from faultbook.ingest.otlp.stream import documents
from faultbook.ingest.otlp.values import (
    Fields,
    Value,
    as_list,
    as_object,
    attributes,
    decode_value,
    integer,
)


@dataclass(frozen=True)
class ScopeContext:
    envelope: Fields
    resource: Fields
    scope: Fields
    resource_attributes: Fields


@dataclass(frozen=True)
class Fragment:
    source: str
    line: int | None
    pointer: str
    is_log: bool
    trace_id: str | None
    span_id: str | None
    parent_id: str | None
    issues: tuple[str, ...]
    raw: Fields
    context: ScopeContext
    attributes: Fields
    start_ns: int | None
    end_ns: int | None
    timestamp_ns: int | None
    status: str | None
    body: Value

    @property
    def envelope(self) -> Fields:
        return self.context.envelope

    @property
    def resource(self) -> Fields:
        return self.context.resource

    @property
    def scope(self) -> Fields:
        return self.context.scope

    @property
    def name(self) -> str | None:
        name = self.raw.get("name")
        return name if isinstance(name, str) else None


def _identifier(record: Fields, key: str, width: int, issues: list[str]) -> str | None:
    value = record.get(key)
    if value is None or value == "":
        reason = "missing"
    elif (
        not isinstance(value, str) or len(value) != width or not all(c in hexdigits for c in value)
    ):
        reason = "malformed"
    elif value == "0" * width:
        reason = "zero"
    else:
        return value.lower()
    issues.append(f"{key}.{reason}")
    return None


def _time(record: Fields, key: str) -> int | None:
    return integer(record[key]) if key in record else None


def _status(record: Fields) -> str | None:
    if "status" not in record:
        return None
    status = as_object(record["status"])
    code = status.get("code", 0)
    if type(code) is not int:
        raise ValueError("Invalid status")
    return {0: "unset", 1: "ok", 2: "error"}.get(code, str(code))


def decode_fragment(
    source: str,
    line: int | None,
    pointer: str,
    is_log: bool,
    raw: Fields,
    context: ScopeContext,
) -> Fragment:
    issues: list[str] = []
    trace = _identifier(raw, "traceId", 32, issues)
    span = _identifier(raw, "spanId", 16, issues)
    parent = None
    if raw.get("parentSpanId") not in (None, ""):
        parent = _identifier(raw, "parentSpanId", 16, issues)
    if "name" in raw and not isinstance(raw["name"], str):
        raise ValueError("Invalid name")
    start = _time(raw, "startTimeUnixNano")
    end = _time(raw, "endTimeUnixNano")
    if start is not None and end is not None and end < start:
        raise ValueError("Reversed span interval")
    timestamp = _time(raw, "timeUnixNano")
    observed = _time(raw, "observedTimeUnixNano")
    return Fragment(
        source=source,
        line=line,
        pointer=pointer,
        is_log=is_log,
        trace_id=trace,
        span_id=span,
        parent_id=parent,
        issues=tuple(issues),
        raw=raw,
        context=context,
        attributes=attributes(raw),
        start_ns=start,
        end_ns=end,
        timestamp_ns=timestamp if timestamp is not None else observed,
        status=_status(raw),
        body=decode_value(raw["body"]) if is_log and "body" in raw else None,
    )


def _children(parent: Fields, key: str, path: str) -> Iterator[tuple[str, Value]]:
    if path and key not in parent:
        raise ValueError("Missing signal array")
    for index, value in enumerate(as_list(parent.get(key, []))):
        yield f"{path}/{key}/{index}", value


def _without(fields: Fields, *keys: str) -> Fields:
    return {k: v for k, v in fields.items() if k not in keys}


def _unpack(source: str, line: int, envelope: Fields) -> Iterator[Fragment]:
    metadata = _without(envelope, "resourceSpans", "resourceLogs")
    path = ""
    try:
        for resources, scopes, records in ENVELOPES:
            path = f"/{resources}"
            for group_path, item in _children(envelope, resources, ""):
                path = group_path
                group = as_object(item)
                resource = _without(group, scopes)
                decoded = attributes(as_object(resource.get("resource", {})))
                for scope_path, entry in _children(group, scopes, group_path):
                    path = scope_path
                    section = as_object(entry)
                    scope = _without(section, records)
                    attributes(as_object(scope.get("scope", {})))
                    context = ScopeContext(metadata, resource, scope, decoded)
                    for path, raw in _children(section, records, scope_path):
                        yield decode_fragment(
                            source, line, path, records == "logRecords", as_object(raw), context
                        )
    except (ValueError, RecursionError, OverflowError):
        raise OtlpError(line, path) from None


def read_fragments(lines: Iterable[bytes | str], *, source: str) -> Iterator[Fragment]:
    for start, envelope in documents(lines):
        if not isinstance(envelope, dict) or not any(key in envelope for key, _, _ in ENVELOPES):
            raise OtlpError(start)
        yield from _unpack(source, start, envelope)
