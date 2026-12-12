from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from string import hexdigits

from faultbook.ingest.otlp.recognition import ENVELOPES, iter_record_counts
from faultbook.ingest.otlp.stream import MAX_ENVELOPE_BYTES, Document, documents
from faultbook.ingest.otlp.stream import OtlpError as OtlpError
from faultbook.ingest.otlp.values import (
    Fields,
    Value,
    as_list,
    as_object,
    attributes,
    canonical,
    decode_value,
    parse_int64,
)

MAX_CONTEXT_EXPANSION = 16
MAX_ENVELOPE_RECORDS = 50_000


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
    return parse_int64(record[key]) if key in record else None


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


def _without(fields: Fields, *keys: str) -> Fields:
    return {k: v for k, v in fields.items() if k not in keys}


def _metadata_size(fields: Fields) -> int:
    return len(canonical(fields)) if fields else 0


class _Envelope:
    def __init__(self, document: Document, source: str) -> None:
        self.line = document.line
        self.source = source
        self.remaining = min(MAX_ENVELOPE_BYTES, document.size * MAX_CONTEXT_EXPANSION)
        self.fields = as_object(document.value)
        self.metadata = _without(self.fields, "resourceSpans", "resourceLogs")
        self.header_size = _metadata_size(self.metadata)

    def _objects(self, items: list[Value], path: str) -> Iterator[tuple[str, Fields]]:
        for index, value in enumerate(items):
            pointer = f"{path}/{index}"
            if not isinstance(value, dict):
                raise OtlpError(self.line, pointer)
            yield pointer, value

    def _scopes(
        self, group: Fields, path: str, scopes: str, records: str
    ) -> Iterator[tuple[str, ScopeContext, list[Value]]]:
        resource = _without(group, scopes)
        size = self.header_size + _metadata_size(resource)
        decoded = attributes(as_object(resource.get("resource", {})))
        for pointer, section in self._objects(as_list(group.get(scopes)), f"{path}/{scopes}"):
            try:
                scope = _without(section, records)
                attributes(as_object(scope.get("scope", {})))
                items = as_list(section.get(records))
            except (ValueError, RecursionError, OverflowError):
                raise OtlpError(self.line, pointer) from None
            # Charge repeated context before the adapter hashes and stores each observation.
            self.remaining -= (size + _metadata_size(scope)) * len(items)
            if self.remaining < 0:
                raise OtlpError(self.line, pointer, reason="OTLP metadata exceeds expansion limit")
            yield pointer, ScopeContext(self.metadata, resource, scope, decoded), items

    def _records(
        self, pointer: str, context: ScopeContext, items: list[Value], records: str
    ) -> Iterator[Fragment]:
        for path, raw in self._objects(items, f"{pointer}/{records}"):
            try:
                yield decode_fragment(
                    self.source, self.line, path, records == "logRecords", raw, context
                )
            except (ValueError, RecursionError, OverflowError):
                raise OtlpError(self.line, path) from None

    def fragments(self) -> Iterator[Fragment]:
        for resources, scopes, records in ENVELOPES:
            path = f"/{resources}"
            try:
                groups = as_list(self.fields.get(resources, []))
                for path, group in self._objects(groups, f"/{resources}"):
                    for pointer, context, items in self._scopes(group, path, scopes, records):
                        yield from self._records(pointer, context, items, records)
            except OtlpError:
                raise
            except (ValueError, RecursionError, OverflowError):
                raise OtlpError(self.line, path) from None


def _check_envelope(document: Document) -> None:
    fields = document.value
    if not isinstance(fields, dict) or not any(key in fields for key, _, _ in ENVELOPES):
        raise OtlpError(document.line)
    remaining = MAX_ENVELOPE_RECORDS
    for pointer, count in iter_record_counts(fields):
        remaining -= count
        if remaining < 0:
            raise OtlpError(document.line, pointer, reason="OTLP envelope exceeds record limit")


def read_fragments(lines: Iterable[bytes | str], *, source: str) -> Iterator[Fragment]:
    for document in documents(lines):
        _check_envelope(document)
        try:
            envelope = _Envelope(document, source)
        except (ValueError, RecursionError, OverflowError):
            raise OtlpError(document.line) from None
        yield from envelope.fragments()
