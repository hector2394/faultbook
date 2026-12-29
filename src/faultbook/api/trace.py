from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from faultbook.api.evidence_projection import longest_shown
from faultbook.api.models import ToolFlag, TraceEvidence, TraceSpan, TraceValue, value_kind
from faultbook.api.trace_selections import (
    elapsed,
    selected_span,
    trace_choices,
)
from faultbook.ingest.otlp.adapter import summarize_stored
from faultbook.ingest.otlp.genai import MODEL_FIELDS, TOOL_FIELDS, Operation
from faultbook.ingest.otlp.summary import SpanEvidence, TraceSummary
from faultbook.ingest.otlp.values import Fields
from faultbook.ingest.project import Item
from faultbook.ingest.records import Json, canonical
from faultbook.ingest.ui_evidence import withheld_step_decision

_ALLOWED_FIELDS = frozenset((*MODEL_FIELDS, *TOOL_FIELDS))
_CONFLICT_FIELDS = _ALLOWED_FIELDS | {
    "startTimeUnixNano",
    "endTimeUnixNano",
    "status",
    "name",
    "parentSpanId",
    "outcome.state",
}
_MAX_SPANS = 512
_MAX_LOGS = 256
_MAX_TEXT = 2 * 1024**2
_MAX_VARIANTS = 4
_TOOL_FLAGS: tuple[ToolFlag, ...] = ("failed", "missing", "empty", "truncated")


@dataclass
class _Projection:
    truncated: bool
    limit: int
    sizes: list[int] = field(default_factory=list[int])

    def _value(self, value: Json) -> str:
        text = value if isinstance(value, str) else canonical(value)
        self.sizes.append(len(text))
        if len(text) > self.limit:
            self.truncated = True
            text = text[: self.limit] + "…"
        return text.encode("utf-8", "backslashreplace").decode("utf-8")

    def span(
        self,
        *,
        key: str | None,
        name: str | None,
        operation: Operation,
        fields: Fields,
        conflicts: dict[str, tuple[Json, ...]],
        tool_flags: frozenset[str] = frozenset(),
        reviewed: Fields | None = None,
    ) -> TraceSpan:
        return TraceSpan(
            id=key,
            name=self._value(name) if name is not None else None,
            operation=operation,
            fields={
                **{
                    key: self._value(fields[key]) for key in sorted(fields.keys() & _ALLOWED_FIELDS)
                },
                **{
                    key: self._value(value)
                    for key, value in (reviewed or {}).items()
                    if key != "name"
                },
            },
            conflicts=sorted(conflicts.keys() & _CONFLICT_FIELDS),
            tool_flags=[flag for flag in _TOOL_FLAGS if flag in tool_flags],
            conflict_values={
                key: self._variants(conflicts[key])
                for key in sorted(conflicts.keys() & _CONFLICT_FIELDS)
            },
        )

    def _variants(self, values: tuple[Json, ...]) -> list[TraceValue]:
        if len(values) > _MAX_VARIANTS:
            self.truncated = True
        return [
            TraceValue(text=self._value(value), kind=value_kind(value))
            for value in values[:_MAX_VARIANTS]
        ]


def resolved_trace(
    item: Item,
) -> tuple[TraceSummary | None, list[tuple[SpanEvidence, Fields]], bool | None]:
    raw: Iterable[tuple[tuple[Json, ...], Json]] = ((fact.field, fact.value) for fact in item.facts)
    try:
        trace = summarize_stored(raw, source=item.source)
    except (ValueError, RecursionError, OverflowError):
        return None, [], None
    if not trace.spans and not trace.unlinked_logs:
        return None, [], False
    selected = trace_choices(item.resolutions)
    projected: list[tuple[SpanEvidence, Fields]] = [(span, {}) for span in trace.spans]
    if selected:
        projected = [
            selected_span(span, selected.get(span.span_id or "", {})) for span in trace.spans
        ]
        if any("startTimeUnixNano" in reviewed for _, reviewed in projected):
            projected.sort(key=lambda pair: pair[0].sort_key())
    if selected:
        trace = replace(trace, elapsed_ns=elapsed(span for span, _ in projected))
    withheld = any(withheld_step_decision(fact.field) for fact, _reason in item.resolutions)
    return trace, projected, withheld or any(span.conflicts for span, _ in projected)


def trace_of(item: Item) -> tuple[TraceEvidence | None, bool | None]:
    trace, projected, conflicting = resolved_trace(item)
    return present_trace(item, trace, projected), conflicting


def present_trace(
    item: Item, trace: TraceSummary | None, projected: list[tuple[SpanEvidence, Fields]]
) -> TraceEvidence | None:
    if trace is None:
        return None
    incomplete = (
        any(withheld_step_decision(fact.field) for fact, _reason in item.resolutions)
        or len(trace.spans) > _MAX_SPANS
        or len(trace.unlinked_logs) > _MAX_LOGS
        or any(span.conflicts.keys() - _CONFLICT_FIELDS for span, _ in projected)
    )
    view = _Projection(incomplete, _MAX_TEXT)
    evidence = _present(view, trace, projected)
    if sum(view.sizes) > _MAX_TEXT:
        view = _Projection(incomplete, longest_shown(view.sizes, _MAX_TEXT))
        evidence = _present(view, trace, projected)
    return evidence


def _span(view: _Projection, span: SpanEvidence, reviewed: Fields | None = None) -> TraceSpan:
    return view.span(
        key=span.span_id,
        name=span.name,
        operation=span.operation,
        fields=span.fields,
        conflicts=span.conflicts,
        tool_flags=span.tool_flags,
        reviewed=reviewed,
    )


def preview_call(span: SpanEvidence) -> tuple[TraceSpan, bool]:
    view = _Projection(False, 4096)
    return _span(view, span), view.truncated


def _present(
    view: _Projection, trace: TraceSummary, projected: list[tuple[SpanEvidence, Fields]]
) -> TraceEvidence:
    spans = [_span(view, span, reviewed) for span, reviewed in projected[:_MAX_SPANS]]
    logs = [
        view.span(key=log.span_id, name=None, operation="log", fields=log.attributes, conflicts={})
        for log in trace.unlinked_logs[:_MAX_LOGS]
    ]
    return TraceEvidence(
        model_calls=trace.model_calls,
        elapsed_ns=str(trace.elapsed_ns) if trace.elapsed_ns is not None else None,
        unlinked_logs=len(trace.unlinked_logs),
        unlinked_log_evidence=logs,
        truncated=view.truncated,
        spans=spans,
    )
