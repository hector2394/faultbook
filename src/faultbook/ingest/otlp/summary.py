from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from faultbook.ingest.otlp.genai import (
    COST,
    CURRENCY,
    ESTIMATE,
    INPUT_TOKENS,
    MODEL_FIELDS,
    OUTPUT_TOKENS,
    Operation,
    observed,
    operation,
    tool_result,
)
from faultbook.ingest.otlp.reader import Fragment
from faultbook.ingest.otlp.values import INPUT, OUTPUT, Fields, Value, canonical

MAX_TRACE_BYTES = 64 * 1024**2
MAX_TRACE_FRAGMENTS = 50_000


@dataclass(frozen=True)
class SpanEvidence:
    span_id: str | None
    operation: Operation
    fields: Fields
    conflicts: dict[str, tuple[Value, ...]]
    preferred_messages: Fields
    from_logs: frozenset[str]
    tool_flags: frozenset[str]
    start_ns: int | None
    end_ns: int | None
    status: str | None
    name: str | None
    parent_id: str | None


@dataclass(frozen=True)
class TraceSummary:
    spans: tuple[SpanEvidence, ...]
    unlinked_logs: tuple[Fragment, ...]
    elapsed_ns: int | None
    input_tokens: int | None
    output_tokens: int | None
    cost: Decimal | None
    cost_kind: Literal["reported", "estimated", "unknown"]
    currency: str | None

    @property
    def model_calls(self) -> int:
        return sum(span.operation == "model" for span in self.spans)

    @property
    def tool_calls(self) -> int:
        return sum(span.operation == "tool" for span in self.spans)


def _agreed_value[T: (int, str)](
    key: str,
    values: Iterable[T | None],
    conflicts: dict[str, tuple[Value, ...]],
) -> T | None:
    choices = {v for v in values if v is not None}
    if len(choices) > 1:
        conflicts[key] = tuple(sorted(choices))
        return None
    return next(iter(choices), None)


def _combine(spans: list[Fragment], logs: list[Fragment]) -> SpanEvidence:
    variants: dict[str, dict[str, Value]] = defaultdict(dict)
    for span in spans:
        for key, value in span.attributes.items():
            if observed(span.attributes, key):
                variants[key][canonical(value)] = value
    kinds: set[Operation] = {operation(span) for span in spans}
    kinds.discard("span")
    kind: Operation = next(iter(kinds)) if len(kinds) == 1 else "span"
    on_span = set(variants)
    preferred: Fields = {}
    if kind == "model":
        for key in (INPUT, OUTPUT):
            if key in variants and len(variants[key]) == 1:
                preferred[key] = next(iter(variants[key].values()))
        for log in logs:
            for key in MODEL_FIELDS:
                if observed(log.attributes, key):
                    value = log.attributes[key]
                    variants[key].setdefault(canonical(value), value)

    fields: Fields = {}
    conflicts: dict[str, tuple[Value, ...]] = {}
    for key, choices in variants.items():
        if len(choices) == 1:
            fields[key] = next(iter(choices.values()))
        else:
            conflicts[key] = tuple(choices[k] for k in sorted(choices))
    status = _agreed_value("status", (s.status for s in spans), conflicts)
    if kind == "model":
        for key in (INPUT, OUTPUT):
            if key in fields and key not in on_span:
                preferred[key] = fields[key]
    flags: set[str] = set()
    if kind == "tool":
        states: set[str] = set()
        for span in spans:
            state, observed_flags = tool_result(span)
            flags.update(observed_flags)
            if state is not None:
                states.add(state)
        if len(states) > 1:
            conflicts["outcome.state"] = tuple(sorted(states))
    return SpanEvidence(
        span_id=spans[0].span_id,
        operation=kind,
        fields=fields,
        conflicts=conflicts,
        from_logs=frozenset(fields.keys() - on_span),
        preferred_messages=preferred,
        tool_flags=frozenset(flags),
        start_ns=_agreed_value("startTimeUnixNano", (s.start_ns for s in spans), conflicts),
        end_ns=_agreed_value("endTimeUnixNano", (s.end_ns for s in spans), conflicts),
        status=status,
        name=_agreed_value("name", (s.name for s in spans), conflicts),
        parent_id=_agreed_value("parentSpanId", (s.parent_id for s in spans), conflicts),
    )


def _tokens(models: list[SpanEvidence], key: str) -> int | None:
    total = 0
    for model in models:
        value = model.fields.get(key)
        if type(value) is not int or value < 0:
            return None
        total += value
    return total if models else None


def _cost(
    models: list[SpanEvidence],
) -> tuple[Decimal | None, Literal["reported", "estimated", "unknown"], str | None]:
    total = Decimal(0)
    estimated = False
    currencies = {canonical(model.fields.get(CURRENCY)) for model in models}
    if len(currencies) != 1:
        return None, "unknown", None
    for model in models:
        if COST in model.conflicts or CURRENCY in model.conflicts:
            return None, "unknown", None
        value = model.fields.get(COST)
        if value is None:
            value = model.fields.get(ESTIMATE)
            estimated = True
        if not isinstance(value, int | float) or isinstance(value, bool) or value < 0:
            return None, "unknown", None
        total += Decimal(str(value))
    currency = models[0].fields.get(CURRENCY)
    return (
        total,
        "estimated" if estimated else "reported",
        currency if isinstance(currency, str) else None,
    )


def summarize_trace(fragments: Iterable[Fragment]) -> TraceSummary:
    """Fold one source and trace after staging. Never join on span ID alone."""
    spans: dict[str | int, list[Fragment]] = defaultdict(list)
    logs: dict[str | int, list[Fragment]] = defaultdict(list)
    scope: tuple[str, str | None] | None = None
    size = 0
    for index, row in enumerate(fragments):
        size += len(canonical([row.raw, row.envelope, row.resource, row.scope]))
        if index >= MAX_TRACE_FRAGMENTS or size > MAX_TRACE_BYTES:
            raise ValueError("OTLP trace exceeds summary limit")
        if scope is None:
            scope = (row.source, row.trace_id)
        elif row.trace_id is None or (row.source, row.trace_id) != scope:
            raise ValueError("Expected one source and trace")
        key = row.span_id if row.trace_id and row.span_id else index
        (logs if row.is_log else spans)[key].append(row)

    combined = [_combine(group, logs.pop(key, [])) for key, group in spans.items()]
    combined.sort(
        key=lambda s: (
            s.start_ns is None,
            s.start_ns,
            s.span_id or "",
            "" if s.span_id else canonical([s.name, s.parent_id, s.status, s.end_ns, s.fields]),
        )
    )
    models = [span for span in combined if span.operation == "model"]
    starts = [s.start_ns for s in combined if s.start_ns is not None]
    ends = [s.end_ns for s in combined if s.end_ns is not None]
    elapsed = max(ends) - min(starts) if starts and ends and max(ends) >= min(starts) else None
    unlinked = sorted(
        (log for group in logs.values() for log in group),
        key=lambda log: (
            canonical([log.raw, log.envelope, log.resource, log.scope]),
            log.line or 0,
            log.pointer,
        ),
    )
    cost, kind, currency = _cost(models)
    return TraceSummary(
        tuple(combined),
        tuple(unlinked),
        elapsed,
        _tokens(models, INPUT_TOKENS),
        _tokens(models, OUTPUT_TOKENS),
        cost,
        kind,
        currency,
    )
