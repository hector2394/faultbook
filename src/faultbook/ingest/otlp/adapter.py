from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from faultbook.ingest.messages import system_text
from faultbook.ingest.otlp.genai import (
    USAGE,
    Operation,
    conversation,
    identity,
    initial_input,
    observed,
    operation,
    tool_result,
)
from faultbook.ingest.otlp.reader import (
    Fragment,
    OtlpError,
    ScopeContext,
    decode_fragment,
    read_fragments,
)
from faultbook.ingest.otlp.summary import TraceSummary, summarize_measured
from faultbook.ingest.otlp.values import (
    ARGUMENTS,
    INPUT,
    OUTPUT,
    RESULT,
    Fields,
    Value,
    as_object,
    attributes,
    canonical,
)

_PREFIX = {signal: f"otlp.{signal}." for signal in ("span", "log")}


class RecordTypes[T](Protocol):
    """The integration layer supplies faultbook.ingest.records."""

    @property
    def Record(self) -> Callable[..., T]: ...

    @property
    def Location(self) -> Callable[..., object]: ...

    @property
    def Part(self) -> Callable[..., object]: ...

    @property
    def Step(self) -> Callable[..., object]: ...

    @property
    def Outcome(self) -> Callable[..., object]: ...


def _observation(signal: str, source: str, raw: Fields, context: ScopeContext) -> Fields:
    return {
        signal: raw,
        "source": source,
        "resource": context.resource,
        "scope": context.scope,
        "envelope": context.envelope,
    }


def _original(row: Fragment) -> tuple[str, Fields, int]:
    # Each observation keeps its own raw encoding. Only normalized fields compete.
    signal = "log" if row.is_log else "span"
    original = _observation(signal, row.source, row.raw, row.context)
    # Storage keeps span locations separately. Unlinked logs also need them on readback.
    if row.is_log:
        original["line"] = row.line
        original["pointer"] = row.pointer
    encoded = canonical(original).encode()
    return _PREFIX[signal] + sha256(encoded).hexdigest(), original, len(encoded)


def _signals(row: Fragment, kind: Operation) -> Fields:
    fields = row.attributes
    signals: Fields = {k: fields[k] for k in (*USAGE, "error.type") if k in fields}
    for issue in row.issues:
        signals[issue] = True
    if row.is_log:
        signals["otlp.log"] = True
    else:
        signals["otlp.span"] = True
        if kind != "span":
            signals["operation"] = kind
    return signals


def _step(row: Fragment, records: RecordTypes[object]) -> object:
    fields = row.attributes
    parts = tuple(
        records.Part(key=key, kind=kind, value=fields[key])
        for key, kind in ((INPUT, "messages"), (OUTPUT, "messages"), (ARGUMENTS, "tool_call"))
        if observed(fields, key)
    )
    kind = operation(row)
    signals = _signals(row, kind)
    outcome = None
    if kind == "tool":
        state, flags = tool_result(row)
        for flag in flags:
            signals[f"tool.{flag}"] = True
        if state == "missing":
            outcome = records.Outcome(state=state)
        elif state is not None:
            outcome = records.Outcome(
                state=state,
                value=fields[RESULT],
                truncated="truncated" in flags,
            )
    key, original, _ = _original(row)
    return records.Step(
        step_id=row.span_id,
        parent_id=row.parent_id,
        name=row.name,
        start_ns=row.start_ns,
        end_ns=row.end_ns,
        status=row.status,
        signals=signals,
        attributes={key: original},
        parts=parts,
        outcome=outcome,
    )


def _system_prefix(instructions: Value) -> list[Value]:
    if instructions in (None, "", []):
        return []
    if isinstance(instructions, dict) and instructions.get("role") == "system":
        return [instructions]
    if isinstance(instructions, list) and all(
        isinstance(item, dict) and item.get("role") == "system" for item in instructions
    ):
        return instructions
    field = "parts" if isinstance(instructions, list) else "content"
    return [{"role": "system", field: instructions}]


def _with_system_context(row: Fragment) -> Fragment:
    messages = row.attributes.get(INPUT)
    if not isinstance(messages, list) or not messages:
        return row
    prefix = _system_prefix(row.attributes.get("gen_ai.system_instructions"))
    request = [system_text(message) for message in (*prefix, *messages)]
    return replace(row, attributes={**row.attributes, INPUT: request})


def _record[T](row: Fragment, records: RecordTypes[T]) -> T:
    row = _with_system_context(row)
    # Only a span can establish input identity. A log may arrive before its span.
    fields = {} if row.is_log else row.attributes
    request = initial_input(fields)
    metadata: Fields = {}
    if not row.is_log:
        metadata = {
            k: v for k, v in row.context.resource_attributes.items() if k.startswith("case_study.")
        }
        session = identity(fields, "session.id", "gen_ai.session.id", "gcp.vertex.agent.session_id")
        if session is not None:
            metadata["session.id"] = session
    return records.Record(
        location=records.Location(line=row.line, pointer=row.pointer),
        execution_id=row.trace_id,
        input_id=identity(fields, "case_study.question_id"),
        conversation_id=conversation(fields),
        metadata=metadata,
        steps=(_step(row, records),),
        **({"input": request} if request is not None else {}),
    )


def reader[T](records: RecordTypes[T], *, source: str) -> Callable[[Path], Iterator[T]]:
    """Build the path callback accepted by Project.import_file."""

    def read(path: Path) -> Iterator[T]:
        try:
            with path.open("rb") as stream:
                for row in read_fragments(stream, source=source):
                    yield _record(row, records)
        except OSError:
            raise OtlpError(1, reason="Could not read input") from None

    return read


def _restore(source: str, step_id: Value, key: str, original: Fields) -> tuple[Fragment, int]:
    if original.get("source") != source:
        raise ValueError("Mismatched OTLP source")
    is_log = key.startswith(_PREFIX["log"])
    line = original.get("line")
    pointer = original.get("pointer", "")
    if not isinstance(pointer, str) or (
        is_log and (type(line) is not int or line < 1 or not pointer)
    ):
        raise ValueError("Invalid stored OTLP location")
    resource = as_object(original.get("resource"))
    context = ScopeContext(
        envelope=as_object(original.get("envelope")),
        resource=resource,
        scope=as_object(original.get("scope")),
        resource_attributes=attributes(as_object(resource.get("resource", {}))),
    )
    row = decode_fragment(
        source=source,
        line=line if type(line) is int else None,
        pointer=pointer,
        is_log=is_log,
        raw=as_object(original.get("log" if is_log else "span")),
        context=context,
    )
    expected, _, length = _original(row)
    if (row.span_id is not None and row.span_id != step_id) or key != expected:
        raise ValueError("Invalid stored OTLP observation")
    return row, length


def summarize_stored(
    facts: Iterable[tuple[tuple[Value, ...], Value]], *, source: str
) -> TraceSummary:
    """Read one item's original observations after storage has grouped all contributing files."""

    def observations() -> Iterator[tuple[Fragment, int]]:
        overhead = None
        prefixes = tuple(_PREFIX.values())
        for path, value in facts:
            match path:
                case ("steps", step_id, "attributes", str(key)) if key.startswith(prefixes):
                    row, length = _restore(source, step_id, key, as_object(value))
                case _:
                    continue
            if row.is_log:
                size = len(canonical([row.raw, row.envelope, row.resource, row.scope]))
            else:
                # Spans share the same source and field names. Logs have variable locations.
                if overhead is None:
                    empty = _observation("span", source, {}, ScopeContext({}, {}, {}, {}))
                    overhead = len(canonical(empty)) - len("[{},{},{},{}]")
                size = length - overhead
            yield _with_system_context(row), size

    return summarize_measured(observations())
