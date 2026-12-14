from collections.abc import Iterable
from dataclasses import replace

from faultbook.ingest.evidence import Fact
from faultbook.ingest.otlp.genai import MODEL_FIELDS, TOOL_FIELDS
from faultbook.ingest.otlp.summary import SpanEvidence
from faultbook.ingest.otlp.values import Fields
from faultbook.ingest.records import Json, canonical

_ALLOWED_PARTS = frozenset((*MODEL_FIELDS, *TOOL_FIELDS))
_STEP_FIELDS = {
    "start_ns": "startTimeUnixNano",
    "end_ns": "endTimeUnixNano",
    "name": "name",
}


def withheld_step_decision(field: tuple[Json, ...]) -> bool:
    # Status and outcome jointly determine tool result badges.
    return len(field) == 3 and field[0] == "steps" and field[2] in ("outcome", "status")


def trace_choices(resolutions: Iterable[tuple[Fact, str]]) -> dict[str, Fields]:
    selected: dict[str, Fields] = {}
    for fact, _reason in resolutions:
        path = fact.field
        if len(path) >= 3 and path[0] == "steps" and isinstance(path[1], str):
            for field, value in _fields(path[2:], fact.value):
                selected.setdefault(path[1], {})[field] = value
    return selected


def _fields(path: tuple[Json, ...], value: Json) -> Iterable[tuple[str, Json]]:
    if len(path) == 1 and isinstance(path[0], str):
        field = _STEP_FIELDS.get(path[0])
        if field is not None:
            yield field, value
    if len(path) == 2 and isinstance(path[1], str) and path[1] in _ALLOWED_PARTS:
        if path[0] == "parts" and isinstance(value, dict) and "value" in value:
            yield path[1], value["value"]
        elif path[0] in ("signals", "attributes"):
            yield path[1], value


def selected_span(span: SpanEvidence, selected: Fields) -> tuple[SpanEvidence, Fields]:
    if not selected:
        return span, {}
    conflicts = dict(span.conflicts)
    fields = dict(span.fields)
    reviewed: Fields = {}
    for label, choice in selected.items():
        if label not in conflicts or not any(
            canonical(choice) == canonical(observation) for observation in conflicts[label]
        ):
            continue
        del conflicts[label]
        if label in _ALLOWED_PARTS:
            fields[label] = choice
        else:
            reviewed[label] = choice

    start, end = reviewed.get("startTimeUnixNano"), reviewed.get("endTimeUnixNano")
    name = reviewed.get("name")
    return (
        replace(
            span,
            fields=fields,
            conflicts=conflicts,
            start_ns=start if type(start) is int else span.start_ns,
            end_ns=end if type(end) is int else span.end_ns,
            name=name if isinstance(name, str) else span.name,
        ),
        reviewed,
    )


def elapsed(spans: Iterable[SpanEvidence]) -> int | None:
    start: int | None = None
    end: int | None = None
    for span in spans:
        if span.start_ns is not None and (start is None or span.start_ns < start):
            start = span.start_ns
        if span.end_ns is not None and (end is None or span.end_ns > end):
            end = span.end_ns
    return end - start if start is not None and end is not None and end >= start else None
