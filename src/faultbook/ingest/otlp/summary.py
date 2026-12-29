import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from itertools import chain
from typing import Literal

from faultbook.ingest.otlp.genai import (
    COST,
    CURRENCY,
    ESTIMATE,
    INPUT_TOKENS,
    MODEL_FIELDS,
    OUTPUT_TOKENS,
    TOOL_FIELDS,
    Operation,
    ToolRequest,
    complete_messages,
    complete_requests,
    ends_silently,
    identity,
    observed,
    operation,
    requested_calls,
    tool_result,
)
from faultbook.ingest.otlp.reader import Fragment
from faultbook.ingest.otlp.values import INPUT, OUTPUT, RESULT, Fields, Value, canonical

MAX_TRACE_BYTES = 64 * 1024**2
MAX_TRACE_FRAGMENTS = 50_000
_LOG_FIELDS = {"model": MODEL_FIELDS, "tool": TOOL_FIELDS}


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
    silent: bool

    def sort_key(self) -> tuple[bool, int, str, str]:
        return (
            self.start_ns is None,
            self.start_ns or 0,
            self.span_id or "",
            ""
            if self.span_id
            else canonical([self.name, self.parent_id, self.status, self.end_ns, self.fields]),
        )


def _is_placeholder(key: str | int, name: str) -> bool:
    """ADK writes lookup_0 for a call without an ID, and gives the tool span a generated one."""
    return re.fullmatch(re.escape(name) + r"_\d+", str(key)) is not None


def _tool_name(span: SpanEvidence) -> str | None:
    name = span.fields.get("gen_ai.tool.name")
    if isinstance(name, str):
        return name
    return span.name.removeprefix("execute_tool ") if span.name else None


def _covers_requests(
    tools: list[SpanEvidence], requests: list[ToolRequest], placeholders: bool
) -> bool:
    by_id: dict[str | int, str | None] = {}
    without_id: Counter[str] = Counter()
    for span in tools:
        key = identity(span.fields, "gen_ai.tool.call.id")
        name = _tool_name(span)
        if key is not None:
            if key in by_id:
                return False
            by_id[key] = name
        elif name:
            without_id[name] += 1

    # Match explicit IDs first so a name-only request cannot use the same span twice.
    by_name: Counter[str] = Counter()
    for key, name in requests:
        if key is not None and key in by_id:
            recorded = by_id.pop(key)
            if name and recorded and recorded != name:
                return False
        elif not name:
            return False
        elif key is None or (placeholders and _is_placeholder(key, name)):
            by_name[name] += 1
        elif without_id[name]:
            without_id[name] -= 1
        else:
            return False
    return by_name <= without_id + Counter(name for name in by_id.values() if name)


def covers_tool_calls(spans: list[SpanEvidence], tools: list[SpanEvidence]) -> bool:
    """A missing outcome leaves one unknown. A missing call leaves the upper bound open."""
    ids = {span.span_id for span in spans}
    requested: list[tuple[int, ToolRequest]] = []
    for span in spans:
        if span.parent_id and span.parent_id not in ids:
            return False
        if span.start_ns is not None and span.end_ns is None:
            return False
        if span.operation == "model":
            calls = complete_requests(span.fields)
            if calls is None or span.start_ns is None:
                return False
            requested.extend((span.start_ns, call) for call in calls)
    if not _covers_requests(tools, [call for _, call in requested], placeholders=True):
        return False

    # Reserve ID matches. Only a span without an ID can fill in for an unmatched explicit ID.
    explicit = {key for _, (key, _) in requested if key is not None}
    starts: dict[str | int, int | None] = {}
    with_id: dict[str, list[int]] = defaultdict(list)
    without_id: dict[str, list[int]] = defaultdict(list)
    for tool in tools:
        key = identity(tool.fields, "gen_ai.tool.call.id")
        if key is not None and key in explicit:
            starts[key] = tool.start_ns
        elif tool.start_ns is not None and (name := _tool_name(tool)):
            available = without_id if key is None else with_id
            available[name].append(tool.start_ns)
    for start, (key, name) in reversed(requested):
        if key is not None and key in starts:
            when = starts[key]
            if when is None or when <= start:
                return False
            starts[key] = None
        elif not name:
            return False
        elif (
            (key is None or _is_placeholder(key, name))
            and with_id[name]
            and with_id[name][-1] > start
        ):
            with_id[name].pop()
        elif not without_id[name] or without_id[name].pop() <= start:
            return False
    return True


def recorded_tools(
    spans: list[SpanEvidence], *, ordered: bool, placeholders: bool = False
) -> list[SpanEvidence] | None:
    tools = [span for span in spans if span.operation == "tool"]
    asked = [requested_calls(span.fields) for span in spans if span.operation == "model"]
    # Only complete replies can establish that no tool calls were requested.
    if not tools and (not asked or None in asked):
        return None
    requests = [request for calls in asked if calls for request in calls]
    if len(requests) > len(tools) or any(
        "truncated" in span.tool_flags
        or (RESULT not in span.fields and "failed" not in span.tool_flags)
        for span in tools
    ):
        return None
    if ordered:
        starts = {span.start_ns for span in tools}
        if None in starts or len(starts) != len(tools):
            return None
        if any(RESULT not in span.fields or "missing" in span.tool_flags for span in tools):
            return None
    if not _covers_requests(tools, requests, placeholders):
        return None
    return tools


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


type Variants = dict[str, dict[str, Value]]


def _variants(rows: Iterable[Fragment], keys: tuple[str, ...] | None = None) -> Variants:
    variants: Variants = defaultdict(dict)
    for row in rows:
        for key in row.attributes if keys is None else keys:
            if observed(row.attributes, key):
                value = row.attributes[key]
                variants[key][canonical(value)] = value
    return variants


def _preferred_messages(spans: Variants, logs: Variants) -> Fields:
    preferred: Fields = {}
    for key in (INPUT, OUTPUT):
        for source in (spans, logs):
            messages = [v for v in source.get(key, {}).values() if complete_messages(v)]
            if messages:
                if len(messages) == 1:
                    preferred[key] = messages[0]
                break
    return preferred


def _resolve_attributes(
    spans: Variants, logs: Variants, conflicts: dict[str, tuple[Value, ...]]
) -> Fields:
    fields: Fields = {}
    keys = spans.keys() | logs.keys()
    for key in sorted(keys):
        choices = logs.get(key, {}) | spans.get(key, {})
        if len(choices) == 1:
            fields[key] = next(iter(choices.values()))
        else:
            # Keep span keys stable and never shadow a literal attribute name.
            label = key
            if key in conflicts:
                while label in keys or label in conflicts:
                    label = f"attributes.{label}"
            conflicts[label] = tuple(choices[k] for k in sorted(choices))
    return fields


def _tool_flags(
    rows: Iterable[Fragment],
    result_from_logs: bool,
    conflicts: dict[str, tuple[Value, ...]],
) -> frozenset[str]:
    flags: set[str] = set()
    states: set[str] = set()
    for row in rows:
        state, observed_flags = tool_result(row)
        flags.update(observed_flags)
        if state is not None:
            states.add(state)
    if result_from_logs:
        flags.discard("missing")
        states.discard("missing")
    if len(states) > 1:
        conflicts["outcome.state"] = tuple(sorted(states))
    return frozenset(flags)


def _span_kind(spans: list[Fragment]) -> Operation:
    kinds: set[Operation] = {operation(span) for span in spans}
    kinds.discard("span")
    return next(iter(kinds)) if len(kinds) == 1 else "span"


def _single_span(row: Fragment) -> SpanEvidence:
    # Without a second observation there are no variants to encode and compare.
    kind = operation(row)
    fields = {k: row.attributes[k] for k in sorted(row.attributes) if observed(row.attributes, k)}
    return SpanEvidence(
        span_id=row.span_id,
        operation=kind,
        fields=fields,
        conflicts={},
        from_logs=frozenset(),
        preferred_messages={
            k: fields[k] for k in (INPUT, OUTPUT) if k in fields and complete_messages(fields[k])
        }
        if kind == "model"
        else {},
        tool_flags=tool_result(row)[1] if kind == "tool" else frozenset(),
        start_ns=row.start_ns,
        end_ns=row.end_ns,
        status=row.status,
        name=row.name,
        parent_id=row.parent_id,
        silent=kind == "model" and ends_silently(row.attributes),
    )


def _is_silent(
    rows: Iterable[Fragment], fields: Fields, conflicts: dict[str, tuple[Value, ...]]
) -> bool:
    if OUTPUT in conflicts:
        return False
    if OUTPUT in fields:
        return ends_silently(fields)
    # An empty reply does not count as an observed field, so read it from the rows.
    replies = {canonical(row.attributes[OUTPUT]) for row in rows if OUTPUT in row.attributes}
    return len(replies) == 1 and ends_silently({**fields, OUTPUT: json.loads(replies.pop())})


def _combine(spans: list[Fragment], logs: list[Fragment]) -> SpanEvidence:
    if len(spans) == 1 and not logs:
        return _single_span(spans[0])
    kind = _span_kind(spans)
    on_span = _variants(spans)
    linked = _variants(logs, _LOG_FIELDS.get(kind, ()))
    conflicts: dict[str, tuple[Value, ...]] = {}
    flags: frozenset[str] = frozenset()
    if kind == "tool":
        flags = _tool_flags(
            chain(spans, logs), RESULT in linked and RESULT not in on_span, conflicts
        )
    start = _agreed_value("startTimeUnixNano", (s.start_ns for s in spans), conflicts)
    end = _agreed_value("endTimeUnixNano", (s.end_ns for s in spans), conflicts)
    status = _agreed_value("status", (s.status for s in spans), conflicts)
    name = _agreed_value("name", (s.name for s in spans), conflicts)
    parent = _agreed_value("parentSpanId", (s.parent_id for s in spans), conflicts)
    fields = _resolve_attributes(on_span, linked, conflicts)
    preferred = _preferred_messages(on_span, linked) if kind == "model" else {}
    from_logs = frozenset(fields.keys() - on_span.keys())

    return SpanEvidence(
        span_id=spans[0].span_id,
        operation=kind,
        fields=fields,
        conflicts=conflicts,
        from_logs=from_logs,
        preferred_messages=preferred,
        tool_flags=flags,
        start_ns=start,
        end_ns=end,
        status=status,
        name=name,
        parent_id=parent,
        silent=kind == "model" and _is_silent(chain(spans, logs), fields, conflicts),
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
    return summarize_measured(
        (row, len(canonical([row.raw, row.envelope, row.resource, row.scope]))) for row in fragments
    )


def summarize_measured(fragments: Iterable[tuple[Fragment, int]]) -> TraceSummary:
    spans: dict[str | int, list[Fragment]] = defaultdict(list)
    logs: dict[str | int, list[Fragment]] = defaultdict(list)
    scope: tuple[str, str | None] | None = None
    size = 0
    for index, (row, length) in enumerate(fragments):
        size += length
        if index >= MAX_TRACE_FRAGMENTS or size > MAX_TRACE_BYTES:
            raise ValueError("OTLP trace exceeds summary limit")
        if scope is None:
            scope = (row.source, row.trace_id)
        elif row.trace_id is None or (row.source, row.trace_id) != scope:
            raise ValueError("Expected one source and trace")
        key = row.span_id if row.trace_id and row.span_id else index
        (logs if row.is_log else spans)[key].append(row)

    combined = [_combine(group, logs.pop(key, [])) for key, group in spans.items()]
    combined.sort(key=SpanEvidence.sort_key)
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
