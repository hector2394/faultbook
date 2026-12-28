import json
import tracemalloc
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from faultbook.ingest.otlp.genai import (
    COST,
    CURRENCY,
    ESTIMATE,
    INPUT_TOKENS,
    OUTPUT_TOKENS,
    conversation,
    initial_input,
)
from faultbook.ingest.otlp.reader import Fragment, read_fragments
from faultbook.ingest.otlp.summary import recorded_tools, summarize_trace
from faultbook.ingest.otlp.values import INPUT, OUTPUT, RESULT, Fields, Value

FIXTURES = Path(__file__).with_name("fixtures")


def _file(name: str) -> list[Fragment]:
    with (FIXTURES / name).open("rb") as stream:
        return list(read_fragments(stream, source="synthetic"))


def test_repeated_out_of_order_logs_fill_gaps_once_and_prefer_matching_span() -> None:
    model, root = _file("spans.jsonl")
    assert summarize_trace([model, root]) == summarize_trace([model, root, root, model])
    request, reply = _file("logs.jsonl")
    assert model.parent_id == root.span_id
    assert conversation(model.attributes) == "synthetic-session"
    assert initial_input(model.attributes) == request.attributes[INPUT]
    assert root.attributes["case_study.question_id"] == "synthetic-q"
    assert model.attributes[INPUT] == request.attributes[INPUT]
    evidence = [reply, request, request, model, model, root, reply]
    trace = summarize_trace(evidence)
    assert trace == summarize_trace(reversed(evidence))
    assert trace.model_calls == 1 and len(trace.spans) == 2
    assert (trace.input_tokens, trace.output_tokens, trace.elapsed_ns) == (8, 2, 50)
    assert trace.cost_kind == "unknown" and trace.cost is None
    call = trace.spans[1]
    assert call.fields[OUTPUT] == [
        {"role": "assistant", "parts": [{"type": "text", "content": "Two."}], "count": 2}
    ]
    assert call.from_logs == {OUTPUT, OUTPUT_TOKENS} and not call.conflicts
    assert not trace.unlinked_logs


def test_matching_typed_log_and_json_span_compare_by_type_not_key_order() -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    encoded = '[{"count":2,"parts":[{"content":"Two.","type":"text"}],"role":"assistant"}]'
    record: Fields = dict(model.raw)
    record["attributes"] = [{"key": OUTPUT, "value": {"stringValue": encoded}}]
    line = json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": [record]}]}]})
    (span,) = read_fragments([line], source=model.source)
    (merged,) = summarize_trace([reply, span]).spans
    assert merged.fields[OUTPUT] == reply.attributes[OUTPUT]
    assert OUTPUT not in merged.from_logs and not merged.conflicts
    incompatible = replace(reply, attributes={OUTPUT: json.loads(encoded.replace(":2", ':"2"'))})
    other = replace(reply, attributes={OUTPUT: [True]})
    conflict = summarize_trace([span, reply, other, incompatible])
    assert conflict == summarize_trace([incompatible, other, reply, span])
    (call,) = conflict.spans
    assert len(call.conflicts[OUTPUT]) == 3 and OUTPUT not in call.fields


def test_no_span_no_matching_id_or_different_trace_and_source() -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    alone = summarize_trace([reply])
    assert alone.unlinked_logs == (reply,) and not alone.spans
    unrelated = replace(reply, span_id="d" * 16)
    invalid = replace(reply, span_id=None)
    trace = summarize_trace([unrelated, invalid, model, replace(model, span_id=None)])
    assert len(trace.unlinked_logs) == 2 and len(trace.spans) == 2
    assert all(OUTPUT not in call.fields for call in trace.spans)
    for wrong in (replace(reply, trace_id="f" * 32), replace(reply, source="other")):
        with pytest.raises(ValueError, match="one source and trace"):
            summarize_trace([model, wrong])


@pytest.mark.parametrize("key", ["function_call", "functionCall"])
@pytest.mark.parametrize("shape", ["message", "parts", "object", "mixed"])
@pytest.mark.parametrize("ordered", [False, True])
def test_function_requests_require_the_matching_result(key: str, shape: str, ordered: bool) -> None:
    model, _ = _file("spans.jsonl")
    call: Fields = {key: {"name": "lookup", "id": "a"}}
    reply: Fields = {"role": "assistant", **call}
    if shape == "parts":
        reply = {"role": "assistant", "parts": [call]}
    elif shape == "mixed":
        reply = {"role": "assistant", "parts": ["Checking"], "content": [call]}
    request = replace(model, attributes={OUTPUT: reply if shape == "object" else [reply]})
    tool = replace(
        model,
        span_id="b" * 16,
        start_ns=60,
        end_ns=70,
        raw={"name": "execute_tool lookup"},
        attributes={RESULT: "one", "gen_ai.tool.call.id": "a"},
    )
    wrong_id = replace(tool, attributes={RESULT: "other", "gen_ai.tool.call.id": "b"})
    wrong_tool = replace(tool, raw={"name": "execute_tool other"})
    for rows in ([request], [request, wrong_id], [request, wrong_tool]):
        assert recorded_tools(list(summarize_trace(rows).spans), ordered=ordered) is None
    complete = list(summarize_trace([request, tool]).spans)
    assert recorded_tools(complete, ordered=ordered) == complete[1:]


def test_adk_placeholder_ids_match_by_name_only_when_asked() -> None:
    model, _ = _file("spans.jsonl")
    call: Fields = {"type": "tool_call", "name": "lookup", "id": "lookup_0"}
    request = replace(model, attributes={OUTPUT: [{"role": "assistant", "parts": [call]}]})
    tool = replace(
        model,
        span_id="b" * 16,
        start_ns=60,
        end_ns=70,
        raw={"name": "execute_tool lookup"},
        attributes={RESULT: "one", "gen_ai.tool.call.id": "adk-1"},
    )
    other = replace(tool, raw={"name": "execute_tool other"})
    spans = list(summarize_trace([request, tool]).spans)
    assert recorded_tools(spans, ordered=False) is None
    assert recorded_tools(spans, ordered=False, placeholders=True) == spans[1:]
    spans = list(summarize_trace([request, other]).spans)
    assert recorded_tools(spans, ordered=False, placeholders=True) is None


def test_name_only_requests_cannot_reuse_a_tool_identified_by_another_request() -> None:
    model, _ = _file("spans.jsonl")
    call: Fields = {"function": {"name": "lookup"}}
    reply: Fields = {"role": "assistant", "tool_calls": [call, {**call, "id": "second"}]}
    requested = replace(model, attributes={OUTPUT: [reply]})
    first = replace(
        model,
        span_id="a" * 16,
        start_ns=60,
        raw={"name": "execute_tool lookup"},
        attributes={RESULT: "one"},
    )
    second = replace(
        first,
        span_id="b" * 16,
        start_ns=70,
        attributes={RESULT: "two", "gen_ai.tool.call.id": "second"},
    )
    complete = summarize_trace([requested, first, second])
    assert recorded_tools(list(complete.spans), ordered=True) == list(complete.spans[1:])
    unrelated = replace(first, raw={"name": "execute_tool unrelated"})
    partial = summarize_trace([requested, unrelated, second])
    assert recorded_tools(list(partial.spans), ordered=True) is None


def test_tool_calls_include_failures_and_missing_results_but_skip_merged_spans() -> None:
    records: list[Fields] = []
    for index, result in enumerate(
        [
            None,
            None,
            '{"error":"failed"}',
            '{"rows":[]}',
            '{"points":[]}',
            '{"rows":[[1]],"truncated":true}',
            "[]",
            "{}",
            "",
            '{"rows":[],"truncated":true}',
        ]
    ):
        fields: Fields = {"key": "gen_ai.operation.name", "value": {"stringValue": "execute_tool"}}
        attrs: list[Fields] = [fields]
        if result is not None:
            attrs.append({"key": RESULT, "value": {"stringValue": result}})
        records.append(
            {
                "name": "execute_tool (merged)" if index == 0 else "execute_tool query",
                "traceId": "a" * 32,
                "spanId": f"{index + 1:016x}",
                "attributes": [*attrs],
                "status": {"code": 2 if index == 2 else 0},
            }
        )
    line = json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": records}]}]})
    rows = list(read_fragments([line], source="synthetic"))
    trace = summarize_trace([*rows, *rows[1:4]])
    assert trace == summarize_trace(rows) == summarize_trace(rows + rows)
    assert trace.tool_calls == 9 and trace.model_calls == 0
    assert trace.spans[0].operation == "wrapper" and not trace.spans[0].tool_flags
    assert [s.tool_flags for s in trace.spans[1:]] == [
        {"missing"},
        {"failed"},
        {"empty"},
        {"empty"},
        {"truncated"},
        {"empty"},
        {"empty"},
        {"empty"},
        {"empty", "truncated"},
    ]
    failed = replace(rows[1], status="error")
    assert summarize_trace([failed]).spans[0].tool_flags == {"failed", "missing"}
    conflict = replace(rows[3], span_id=rows[2].span_id)
    (merged,) = summarize_trace([rows[2], conflict]).spans
    assert RESULT not in merged.fields and len(merged.conflicts[RESULT]) == 2


def test_elapsed_time_and_accounting_use_distinct_calls_and_disclose_gaps() -> None:
    model, _ = _file("spans.jsonl")
    request, reply = _file("logs.jsonl")
    first = replace(model, attributes={**model.attributes, COST: 0.1, CURRENCY: "USD"})
    second = replace(
        model,
        span_id="f" * 16,
        start_ns=40,
        end_ns=65,
        attributes={INPUT_TOKENS: 3, OUTPUT_TOKENS: 5, ESTIMATE: 0.2, CURRENCY: "USD"},
    )
    trace = summarize_trace([second, request, first, reply, first, request])
    assert trace.model_calls == 2 and trace.elapsed_ns == 35
    assert (trace.input_tokens, trace.output_tokens) == (11, 7)
    assert (
        trace.cost_kind == "estimated" and trace.cost == Decimal("0.3") and trace.currency == "USD"
    )
    assert summarize_trace([first]).cost_kind == "reported"
    assert summarize_trace([model]).output_tokens is None
    assert (
        summarize_trace([first, replace(second, attributes={COST: 0, CURRENCY: "EUR"})]).cost
        is None
    )
    conflict = replace(reply, attributes={INPUT_TOKENS: 99, COST: 0.3})
    disputed = summarize_trace([first, conflict])
    assert disputed.input_tokens is None and disputed.cost_kind == "unknown"
    assert disputed.spans[0].conflicts[INPUT_TOKENS] == (8, 99)


def test_partial_or_contradictory_spans_are_order_independent() -> None:
    model, _ = _file("spans.jsonl")
    first = replace(model, end_ns=None)
    last = replace(model, start_ns=None, attributes={OUTPUT: "answer"})
    summary = summarize_trace([first, last])
    assert summary.model_calls == 1 and summary.elapsed_ns == 20
    assert summary.spans[0].fields[OUTPUT] == "answer"
    wrong = replace(model, raw={"name": "execute_tool query"})
    conflict = summarize_trace([first, wrong])
    assert conflict == summarize_trace([wrong, first])
    assert not conflict.tool_calls and not conflict.model_calls
    assert "name" in conflict.spans[0].conflicts


def test_unrecognized_attributes_do_not_supply_timing_or_status() -> None:
    model, _ = _file("spans.jsonl")
    attrs: Fields = {
        "status": "error",
        "name": "wrong",
        "startTimeUnixNano": 1,
        "endTimeUnixNano": 999,
    }
    noisy = replace(model, attributes=attrs)
    trace = summarize_trace([noisy])
    assert trace.elapsed_ns == 20
    assert trace.spans[0].fields == attrs and not trace.spans[0].conflicts


def test_empty_message_slot_allows_log_enrichment_without_hiding_raw_evidence() -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    empty = replace(model, attributes={OUTPUT: []})
    (call,) = summarize_trace([empty, reply]).spans
    assert call.fields[OUTPUT] == reply.attributes[OUTPUT]
    assert OUTPUT in call.from_logs and not call.conflicts
    assert call.preferred_messages[OUTPUT] == reply.attributes[OUTPUT]
    assert empty.attributes[OUTPUT] == []


def test_anonymous_executions_cannot_share_a_summary() -> None:
    model, _ = _file("spans.jsonl")
    first = replace(model, trace_id=None)
    with pytest.raises(ValueError, match="one source and trace"):
        summarize_trace([first, first])


def test_disputed_span_message_is_identifiable_without_resolving_the_dispute() -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    complete = replace(model, attributes={OUTPUT: [{"role": "assistant", "content": "span"}]})
    for rows in ([complete, reply], [reply, complete]):
        (call,) = summarize_trace(rows).spans
        assert OUTPUT not in call.fields and len(call.conflicts[OUTPUT]) == 2
        assert call.preferred_messages[OUTPUT] == complete.attributes[OUTPUT]
    conflicting = replace(
        complete, attributes={OUTPUT: [{"role": "assistant", "content": "other"}]}
    )
    (call,) = summarize_trace([complete, conflicting, reply]).spans
    assert OUTPUT not in call.preferred_messages and len(call.conflicts[OUTPUT]) == 3


def test_conflicting_tool_results_keep_positive_flags_and_omit_a_winner() -> None:
    call, _ = _file("spans.jsonl")
    error = replace(
        call,
        raw={"name": "execute_tool test"},
        status="error",
        attributes={RESULT: {"error": "failed"}},
    )
    cut = replace(error, attributes={RESULT: {"rows": [], "truncated": True}})
    for rows in ([error, cut], [cut, error]):
        (tool,) = summarize_trace(rows).spans
        assert tool.tool_flags == {"failed", "empty", "truncated"}
        assert RESULT not in tool.fields and len(tool.conflicts[RESULT]) == 2


def test_unbounded_repetitions_do_not_fill_a_trace_summary() -> None:
    model, _ = _file("spans.jsonl")
    with pytest.raises(ValueError, match="limit"):
        summarize_trace(model for _ in range(50001))


def test_large_trace_hits_size_limit_before_fragment_limit() -> None:
    model, _ = _file("spans.jsonl")
    large = replace(model, raw={**model.raw, "padding": "x" * 1024**2})
    with pytest.raises(ValueError, match="limit"):
        summarize_trace(large for _ in range(65))


def test_repeated_unlinked_logs_retain_positions_in_either_order() -> None:
    request, _ = _file("logs.jsonl")
    repeated = replace(request, line=7)
    forward = summarize_trace([request, repeated])
    backward = summarize_trace([repeated, request])
    assert forward == backward
    assert [log.line for log in backward.unlinked_logs] == [1, 7]


def test_explicit_missing_outcome_and_response_remain_a_visible_conflict() -> None:
    model, _ = _file("spans.jsonl")
    missing = replace(model, raw={"name": "execute_tool fetch"}, attributes={})
    answer = replace(missing, attributes={RESULT: {"rows": [1]}})
    for rows in ([missing, answer], [answer, missing]):
        summary = summarize_trace(rows)
        (tool,) = summary.spans
        assert summary.tool_calls == 1 and tool.tool_flags == {"missing"}
        assert tool.conflicts["outcome.state"] == ("missing", "response")
        assert tool.fields[RESULT] == {"rows": [1]}


@pytest.mark.parametrize(
    "placeholder",
    [
        [{}],
        [{"role": "assistant", "parts": []}],
        [{"role": "assistant", "parts": [], "finish_reason": "stop"}],
        [{"role": "assistant", "parts": [{"type": "text", "content": ""}]}],
        [{"role": "assistant", "content": None}],
    ],
)
def test_incomplete_span_messages_can_be_filled_from_a_complete_log(placeholder: Value) -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    partial = replace(model, attributes={OUTPUT: placeholder})
    for rows in ([partial, reply], [reply, partial, reply]):
        (call,) = summarize_trace(rows).spans
        assert call.fields[OUTPUT] == call.preferred_messages[OUTPUT] == reply.attributes[OUTPUT]
        assert OUTPUT in call.from_logs and OUTPUT not in call.conflicts
        assert partial.attributes[OUTPUT] == placeholder


def test_partial_history_keeps_disagreement_but_prefers_the_only_complete_message() -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    partial = replace(model, attributes={OUTPUT: [{"role": "assistant", "content": "first"}, {}]})
    (call,) = summarize_trace([partial, reply]).spans
    assert call.preferred_messages[OUTPUT] == reply.attributes[OUTPUT]
    assert len(call.conflicts[OUTPUT]) == 2 and OUTPUT not in call.fields


def test_tool_log_fills_a_gap_once_and_preserves_flags_in_both_orders() -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    tool = replace(model, raw={"name": "execute_tool fetch"}, attributes={})
    log = replace(reply, attributes={RESULT: {"rows": [], "truncated": True}})
    unrelated = replace(log, span_id="f" * 16)
    for rows in ([tool, log, unrelated, log], [log, unrelated, tool]):
        trace = summarize_trace(rows)
        (call,) = trace.spans
        assert trace.tool_calls == 1 and trace.unlinked_logs == (unrelated,)
        assert call.fields[RESULT] == log.attributes[RESULT] and call.from_logs == {RESULT}
        assert call.tool_flags == {"empty", "truncated"} and not call.conflicts


def test_disputed_tool_log_results_keep_all_values_and_flags() -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    tool = replace(model, raw={"name": "execute_tool fetch"}, attributes={RESULT: {"rows": []}})
    error = replace(reply, attributes={RESULT: {"error": "failed"}})
    for rows in ([tool, error], [error, error, tool]):
        (call,) = summarize_trace(rows).spans
        assert RESULT not in call.fields and len(call.conflicts[RESULT]) == 2
        assert call.tool_flags == {"failed", "empty"}
        assert call.conflicts["outcome.state"] == ("error", "response")


def test_mixed_empty_and_populated_parts_do_not_outrank_a_complete_reply() -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    partial = replace(
        model, attributes={OUTPUT: [{"role": "assistant", "parts": [{"content": "first"}, {}]}]}
    )
    (call,) = summarize_trace([reply, partial]).spans
    assert call.preferred_messages[OUTPUT] == reply.attributes[OUTPUT]
    assert len(call.conflicts[OUTPUT]) == 2 and OUTPUT not in call.fields


def test_log_only_tool_and_wrapper_are_never_counted_as_tool_calls() -> None:
    model, _ = _file("spans.jsonl")
    _, reply = _file("logs.jsonl")
    log = replace(reply, attributes={RESULT: {"rows": [1]}})
    wrapper = replace(model, raw={"name": "execute_tool (merged)"}, attributes={})
    assert summarize_trace([log]).unlinked_logs == (log,)
    summary = summarize_trace([wrapper, log])
    assert not summary.tool_calls and summary.spans[0].operation == "wrapper"
    assert not summary.spans[0].tool_flags


def _tool_message(part: Fields) -> Fields:
    return {OUTPUT: [{"role": "assistant", "parts": [{"type": "tool_call", **part}]}]}


@pytest.mark.parametrize(
    "partial",
    [
        {"arguments": {}},
        {"name": "  ", "arguments": {"query": "example"}},
        {"name": 7, "arguments": {}},
        {"name": "lookup"},
        {"name": "lookup", "arguments": None},
    ],
)
def test_incomplete_tool_call_does_not_outrank_a_complete_log(partial: Fields) -> None:
    model, _ = _file("spans.jsonl")
    _, log = _file("logs.jsonl")
    incomplete = replace(model, attributes=_tool_message(partial))
    complete = replace(log, attributes=_tool_message({"name": "lookup", "arguments": {}}))
    for rows in ([incomplete, complete], [complete, incomplete, complete]):
        trace = summarize_trace(rows)
        (call,) = trace.spans
        assert trace.model_calls == 1 and not trace.tool_calls
        assert call.preferred_messages[OUTPUT] == complete.attributes[OUTPUT]
        assert OUTPUT not in call.fields and len(call.conflicts[OUTPUT]) == 2
        assert incomplete.attributes[OUTPUT] in call.conflicts[OUTPUT]


def test_named_call_with_empty_arguments_wins_but_incomplete_span_cannot_break_a_tie() -> None:
    model, _ = _file("spans.jsonl")
    _, log = _file("logs.jsonl")
    lookup = _tool_message({"name": "lookup", "arguments": {}})
    other = replace(log, attributes=_tool_message({"name": "other", "arguments": {}}))
    (preferred,) = summarize_trace([other, replace(model, attributes=lookup)]).spans
    assert preferred.preferred_messages[OUTPUT] == lookup[OUTPUT]
    partial = replace(model, attributes=_tool_message({"arguments": {}}))
    (disputed,) = summarize_trace([partial, other, replace(log, attributes=lookup)]).spans
    assert OUTPUT not in disputed.preferred_messages and len(disputed.conflicts[OUTPUT]) == 3


def test_all_header_conflicts_survive_alongside_attribute_disputes_in_both_orders() -> None:
    model, _ = _file("spans.jsonl")
    first = replace(
        model,
        start_ns=1,
        end_ns=4,
        status="ok",
        parent_id="a" * 16,
        raw={"name": "chat a"},
        attributes={"extra": 1},
    )
    second = replace(
        model,
        start_ns=2,
        end_ns=5,
        status="error",
        parent_id="b" * 16,
        raw={"name": "chat b"},
        attributes={"extra": 2},
    )
    for rows in ([first, second], [second, first]):
        (call,) = summarize_trace(rows).spans
        assert call.start_ns is call.end_ns is call.status is call.parent_id is call.name is None
        assert call.conflicts == {
            "extra": (1, 2),
            "startTimeUnixNano": (1, 2),
            "endTimeUnixNano": (4, 5),
            "status": ("error", "ok"),
            "parentSpanId": ("a" * 16, "b" * 16),
            "name": ("chat a", "chat b"),
        }


def test_header_disputes_keep_same_named_attribute_disputes_in_both_orders() -> None:
    model, _ = _file("spans.jsonl")
    keys = ("startTimeUnixNano", "endTimeUnixNano", "name", "parentSpanId", "status")
    first = replace(
        model,
        start_ns=1,
        end_ns=4,
        status="ok",
        parent_id="a" * 16,
        raw={"name": "chat a"},
        attributes={key: "first" for key in keys},
    )
    second = replace(
        first,
        start_ns=2,
        end_ns=5,
        status="error",
        parent_id="b" * 16,
        raw={"name": "chat b"},
        attributes={key: "second" for key in keys},
    )
    trace = summarize_trace([first, second])
    assert trace == summarize_trace([second, first, second])
    (call,) = trace.spans
    assert not call.fields
    assert call.conflicts == {
        "startTimeUnixNano": (1, 2),
        "endTimeUnixNano": (4, 5),
        "status": ("error", "ok"),
        "parentSpanId": ("a" * 16, "b" * 16),
        "name": ("chat a", "chat b"),
        **{f"attributes.{key}": ("first", "second") for key in keys},
    }


def test_conflict_prefix_skips_literal_attribute_names_even_when_agreed() -> None:
    model, _ = _file("spans.jsonl")
    attrs: Fields = {"status": 1, "attributes.status": "fixed", "attributes.attributes.status": 3}
    first = replace(model, status="ok", attributes=attrs)
    second = replace(
        first,
        status="error",
        attributes={**attrs, "status": 2, "attributes.attributes.status": 4},
    )
    for rows in ([first, second], [second, first]):
        (call,) = summarize_trace(rows).spans
        assert call.fields == {"attributes.status": "fixed"}
        assert call.conflicts == {
            "status": ("error", "ok"),
            "attributes.attributes.status": (3, 4),
            "attributes.attributes.attributes.status": (1, 2),
        }


def test_tool_outcome_and_custom_state_disputes_survive_together() -> None:
    model, _ = _file("spans.jsonl")
    first = replace(
        model,
        raw={"name": "execute_tool fetch"},
        attributes={"outcome.state": "cached", RESULT: {"rows": []}},
    )
    second = replace(first, attributes={"outcome.state": "live", RESULT: {"error": "failed"}})
    for rows in ([first, second], [second, first]):
        trace = summarize_trace(rows)
        (tool,) = trace.spans
        assert trace.tool_calls == 1 and tool.tool_flags == {"empty", "failed"}
        assert tool.conflicts["outcome.state"] == ("error", "response")
        assert tool.conflicts["attributes.outcome.state"] == ("cached", "live")
        assert len(tool.conflicts[RESULT]) == 2 and not tool.fields


def test_many_copies_of_a_span_do_not_multiply_its_attributes() -> None:
    model, _ = _file("spans.jsonl")
    wide = replace(model, attributes={**dict.fromkeys(map(str, range(1000)), True), OUTPUT: ""})
    rows = [wide, *[replace(model, attributes={OUTPUT: ""})] * 1000]
    tracemalloc.start()
    try:
        summarize_trace(rows)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 10 * 1024**2
