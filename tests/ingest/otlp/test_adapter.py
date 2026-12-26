import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from faultbook.ingest.otlp import summary
from faultbook.ingest.otlp.adapter import reader, summarize_stored
from faultbook.ingest.otlp.genai import reply_text, requested_calls
from faultbook.ingest.otlp.reader import OtlpError
from faultbook.ingest.otlp.values import INPUT, OUTPUT, RESULT, Value

FIXTURES = Path(__file__).with_name("fixtures")


class Capture:
    # Capture constructor arguments without vendoring the shared records.
    Record = Location = Step = Part = Outcome = SimpleNamespace


def _read(path: Path) -> list[SimpleNamespace]:
    return list(reader(Capture(), source="api")(path))


def test_adapter_uses_one_location_per_fragment_and_consistent_evidence_keys() -> None:
    call, root = _read(FIXTURES / "spans.jsonl")
    request, reply = _read(FIXTURES / "logs.jsonl")
    assert (
        call.execution_id
        == root.execution_id
        == request.execution_id
        == reply.execution_id
        == "ab" * 16
    )
    assert root.input_id == "synthetic-q" and call.conversation_id == "synthetic-session"
    assert call.metadata["case_study.input_origin"] == "synthetic"
    assert call.location.line == 1 and root.location.pointer.endswith("/spans/1")
    assert reply.location.pointer.endswith("/logRecords/1")
    assert call.steps[0].step_id == request.steps[0].step_id == reply.steps[0].step_id == "cd" * 8
    assert call.steps[0].parent_id == root.steps[0].step_id
    assert call.steps[0].parts == request.steps[0].parts
    assert call.input == request.steps[0].parts[0].value == call.steps[0].parts[0].value
    assert not hasattr(request, "input")
    assert call.steps[0].parts[0].key == INPUT and reply.steps[0].parts[0].key == OUTPUT
    assert not hasattr(call, "outcome") and not hasattr(reply, "outcome")
    assert call.steps[0].signals["operation"] == "model"
    assert "operation" not in request.steps[0].signals
    assert reply.steps[0].signals["otlp.log"] is True


def _facts(rows: list[SimpleNamespace]) -> list[tuple[tuple[Value, ...], Value]]:
    facts: list[tuple[tuple[Value, ...], Value]] = []
    for row in rows:
        (step,) = row.steps
        for key, value in step.attributes.items():
            facts.append((("steps", step.step_id, "attributes", key), value))
    return facts


@pytest.mark.parametrize("key", ["function_call", "functionCall"])
def test_a_tool_only_reply_survives_import_and_counts_once(tmp_path: Path, key: str) -> None:
    call = {"name": "lookup", "arguments": "{}"}
    reply = [{"role": "assistant", "content": None, key: call}]
    raw = json.loads((FIXTURES / "spans.jsonl").read_bytes())
    span = raw["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    span["attributes"].append({"key": OUTPUT, "value": {"stringValue": json.dumps(reply)}})
    path = tmp_path / "trace.jsonl"
    path.write_text(json.dumps(raw))
    rows = _read(path)
    assert any(part.key == OUTPUT and part.value == reply for part in rows[0].steps[0].parts)
    report = summarize_stored(_facts(rows), source="api")
    fields = next(span.fields for span in report.spans if span.operation == "model")
    assert requested_calls(fields) == [(None, "lookup")]
    assert reply_text(fields) is None


def test_stored_summary_joins_only_observations_and_checks_integrity() -> None:
    rows = _read(FIXTURES / "logs.jsonl") + _read(FIXTURES / "spans.jsonl")
    facts = [(("metadata", "other"), "ignored"), *_facts(rows)]
    report = summarize_stored(facts, source="api")
    assert report == summarize_stored(reversed(facts), source="api")
    assert report.model_calls == 1 and report.elapsed_ns == 50
    output = report.spans[1].fields[OUTPUT]
    assert isinstance(output, list) and isinstance(output[0], dict) and output[0]["count"] == 2
    field, original = facts[1]
    assert isinstance(original, dict)
    damaged = {**original, "scope": "tampered"}
    with pytest.raises(ValueError):
        summarize_stored([(field, damaged)], source="api")


def test_stored_spans_and_logs_have_the_same_size_limit_as_the_originals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = 'meter "水" 🌊'
    facts = _facts(
        [
            row
            for name in ("spans.jsonl", "logs.jsonl")
            for row in reader(Capture(), source=source)(FIXTURES / name)
        ]
    )
    total = 0
    for _, original in facts:
        assert isinstance(original, dict)
        payload = [
            original.get("span", original.get("log")),
            original["envelope"],
            original["resource"],
            original["scope"],
        ]
        total += len(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())
    monkeypatch.setattr(summary, "MAX_TRACE_BYTES", total)
    assert summarize_stored(facts, source=source).model_calls == 1
    monkeypatch.setattr(summary, "MAX_TRACE_BYTES", total - 1)
    with pytest.raises(ValueError, match="summary limit"):
        summarize_stored(reversed(facts), source=source)


def test_tool_results_keep_missing_empty_failure_and_truncation(tmp_path: Path) -> None:
    rows: list[object] = []
    for i, result in enumerate(
        (None, '{"rows":[]}', '{"error":"bad query"}', '{"rows":[[1]],"truncated":true}')
    ):
        attributes = [{"key": "session.id", "value": {"intValue": "0"}}]
        if result is not None:
            attributes.append({"key": RESULT, "value": {"stringValue": result}})
        rows.append({"spanId": f"{i:016x}", "name": "execute_tool query", "attributes": attributes})
    path = tmp_path / "tool.jsonl"
    path.write_text(
        json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": rows}]}]}), encoding="utf-8"
    )
    records = _read(path)
    missing, empty, failed, cut = (r.steps[0] for r in records)
    assert records[0].conversation_id == records[0].metadata["session.id"] == 0
    assert (
        missing.step_id is None
        and missing.signals["spanId.zero"]
        and missing.signals["traceId.missing"]
    )
    assert missing.outcome.state == "missing" and missing.signals["tool.missing"]
    assert not hasattr(missing.outcome, "value")
    assert (
        empty.outcome.state == "response"
        and empty.outcome.value == {"rows": []}
        and empty.signals["tool.empty"]
    )
    assert failed.outcome.state == "error" and failed.outcome.value["error"] == "bad query"
    assert cut.outcome.truncated and cut.outcome.value["rows"] == [[1]]
    assert all(not hasattr(r, "outcome") for r in records)


def test_late_errors_escape_the_adapter_with_no_path_or_data(tmp_path: Path) -> None:
    path = tmp_path / "sensitive.jsonl"
    path.write_bytes((FIXTURES / "spans.jsonl").read_bytes() + b'{"sensitive"')
    stream = reader(Capture(), source="sensitive")(path)
    assert next(stream).steps[0].name == "generate_content demo"
    assert next(stream).input_id == "synthetic-q"
    with pytest.raises(OtlpError, match="line 2") as exc:
        next(stream)
    assert "sensitive" not in str(exc.value)


def test_storage_cannot_accidentally_mix_sources_with_identical_trace_ids() -> None:
    request = _read(FIXTURES / "logs.jsonl")[0]
    call = next(reader(Capture(), source="other")(FIXTURES / "spans.jsonl"))
    facts = _facts([call, request])
    with pytest.raises(ValueError):
        summarize_stored(facts, source="api")


def test_log_only_input_stays_step_evidence_and_keeps_each_position(tmp_path: Path) -> None:
    raw = json.loads((FIXTURES / "logs.jsonl").read_bytes())
    log = raw["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
    for key in ("session.id", "gen_ai.conversation.id", "case_study.question_id"):
        log["attributes"].append({"key": key, "value": {"stringValue": "example"}})
    path = tmp_path / "log"
    path.write_text("\n" + json.dumps(raw), encoding="utf-8")
    rows = _read(path)
    summary = summarize_stored(_facts(rows), source="api")
    assert not summary.spans and len(summary.unlinked_logs) == 2
    assert {(log.line, log.pointer) for log in summary.unlinked_logs} == {
        (2, f"/resourceLogs/0/scopeLogs/0/logRecords/{index}") for index in range(2)
    }
    assert rows[0].input_id is None and rows[0].conversation_id is None
    assert not hasattr(rows[0], "input") and "session.id" not in rows[0].metadata
    assert rows[0].steps[0].parts[0].key == INPUT


def test_open_failure_does_not_expose_the_path(tmp_path: Path) -> None:
    with pytest.raises(OtlpError) as failure:
        _read(tmp_path / "secret-path")
    assert "secret" not in str(failure.value) and str(tmp_path) not in str(failure.value)


def test_closed_tool_without_response_records_explicit_missing_outcome(tmp_path: Path) -> None:
    path = tmp_path / "closed"
    path.write_text(
        '{"resourceSpans":[{"scopeSpans":[{"spans":['
        '{"name":"execute_tool fetch","endTimeUnixNano":"10"}]}]}]}',
        encoding="utf-8",
    )
    (record,) = _read(path)
    assert record.steps[0].outcome.state == "missing"
    assert record.steps[0].signals["tool.missing"]


def test_open_tool_can_gain_a_result_without_a_stale_missing_signal(tmp_path: Path) -> None:
    tool = {"name": "execute_tool fetch", "traceId": "ab" * 16, "spanId": "cd" * 8}
    result = {"key": RESULT, "value": {"stringValue": '{"rows":[1]}'}}
    spans = [
        {**tool, "startTimeUnixNano": "1"},
        {**tool, "endTimeUnixNano": "10", "attributes": [result]},
    ]
    path = tmp_path / "partial"
    path.write_text(
        json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}), encoding="utf-8"
    )
    opened, closed = _read(path)
    assert opened.steps[0].outcome is None and "tool.missing" not in opened.steps[0].signals
    assert closed.steps[0].outcome.value == {"rows": [1]}
    summary = summarize_stored(_facts([opened, closed]), source="api")
    assert summary.tool_calls == 1 and not summary.spans[0].tool_flags
    assert not summary.spans[0].conflicts
    (partial,) = summarize_stored(_facts([opened]), source="api").spans
    assert "missing" not in partial.tool_flags


def test_excess_shared_metadata_fails_before_emitting_the_scope(tmp_path: Path) -> None:
    path = tmp_path / "synthetic"
    spans = [
        {"name": "synthetic", "traceId": "a" * 32, "spanId": f"{n:016x}"} for n in range(1, 65)
    ]
    resource = {"resource": {"tag": "x" * 16384}, "scopeSpans": [{"spans": spans}]}
    path.write_text(json.dumps({"resourceSpans": [resource]}), encoding="utf-8")
    with pytest.raises(OtlpError, match="limit") as error:
        next(reader(Capture(), source="api")(path))
    assert error.value.line == 1 and error.value.pointer == "/resourceSpans/0/scopeSpans/0"


def test_repeated_context_is_bounded_across_scopes_and_traces(tmp_path: Path) -> None:
    path = tmp_path / "synthetic"
    scopes = [
        {"scope": {"tag": "s" * 1024}, "spans": [{"traceId": f"{j:032x}"} for j in range(1, 11)]}
        for _ in range(7)
    ]
    data = {"extra": "x" * (1024**2), "resourceSpans": [{"scopeSpans": scopes}]}
    path.write_text(json.dumps(data), encoding="utf-8")
    rows = reader(Capture(), source="api")(path)
    assert next(rows).execution_id == f"{1:032x}"
    with pytest.raises(OtlpError, match="limit") as failure:
        list(rows)
    assert failure.value.pointer == "/resourceSpans/0/scopeSpans/1"


def test_stored_typed_log_matches_a_tool_and_fills_its_missing_result(tmp_path: Path) -> None:
    ids = {"traceId": "ab" * 16, "spanId": "cd" * 8}
    span = {**ids, "name": "execute_tool fetch", "endTimeUnixNano": 20}
    result: Value = {"kvlistValue": {"values": [{"key": "rows", "value": {"arrayValue": {}}}]}}
    log = {**ids, "attributes": [{"key": RESULT, "value": result}]}
    spans = tmp_path / "spans"
    logs = tmp_path / "logs"
    spans.write_text(json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]}))
    logs.write_text(json.dumps({"resourceLogs": [{"scopeLogs": [{"logRecords": [log]}]}]}))
    facts = _facts(_read(spans) + _read(logs))
    view = summarize_stored(facts, source="api")
    assert view == summarize_stored(reversed(facts), source="api")
    assert view.tool_calls == 1 and not view.unlinked_logs
    (tool,) = view.spans
    assert tool.fields[RESULT] == {"rows": []} and tool.from_logs == {RESULT}
    assert tool.tool_flags == {"empty"} and not tool.conflicts
