import json
from collections.abc import Iterator
from io import BytesIO
from unittest.mock import patch

import pytest

from faultbook.ingest.otlp.reader import OtlpError, read_fragments
from faultbook.ingest.otlp.values import INPUT, Fields, attributes


def _spans(*records: Fields) -> str:
    return json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": records}]}]})


def test_one_envelope_keeps_resources_scopes_traces_and_originals() -> None:
    first = {
        "traceId": "aB" * 16,
        "spanId": "Cd" * 8,
        "parentSpanId": "EF" * 8,
        "startTimeUnixNano": "1000000000000000001",
        "endTimeUnixNano": 1000000000000000002,
        "status": {"code": 2, "message": "failed"},
        "custom": ["extra"],
        "attributes": [{"key": "custom", "value": {"stringValue": "01"}}],
    }
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": "demo"}}]}
    line = json.dumps(
        {
            "extra": True,
            "resourceSpans": [
                {
                    "resource": resource,
                    "scopeSpans": [
                        {"scope": {"name": "first"}, "spans": [first, {"traceId": "b" * 32}]},
                        {"scope": {"name": "second"}, "spans": [{"traceId": "c" * 32}]},
                    ],
                },
                {"schemaUrl": "demo", "scopeSpans": [{"spans": [{"traceId": "d" * 32}]}]},
            ],
        }
    )
    a, b, c, d = read_fragments([b"\n", line], source="api")
    assert a.line == 2 and a.source == "api"
    assert (a.trace_id, a.span_id, a.parent_id) == ("ab" * 16, "cd" * 8, "ef" * 8)
    assert a.issues == () and a.raw == first and a.status == "error"
    assert (a.start_ns, a.end_ns) == (1000000000000000001, 1000000000000000002)
    assert a.attributes == {"custom": "01"}
    assert a.envelope == {"extra": True} and a.resource == {"resource": resource}
    assert [row.trace_id for row in (b, c, d)] == ["b" * 32, "c" * 32, "d" * 32]
    assert b.pointer == "/resourceSpans/0/scopeSpans/0/spans/1"
    assert c.pointer == "/resourceSpans/0/scopeSpans/1/spans/0"
    assert c.scope == {"scope": {"name": "second"}}
    assert d.pointer == "/resourceSpans/1/scopeSpans/0/spans/0"
    assert d.resource == {"schemaUrl": "demo"}


def test_pretty_json_and_jsonl_with_both_signals() -> None:
    document: Fields = {
        "resourceSpans": [{"scopeSpans": [{"spans": [{"name": "}"}]}]}],
        "resourceLogs": [
            {
                "scopeLogs": [
                    {
                        "logRecords": [
                            {"observedTimeUnixNano": "99", "body": {"stringValue": "line"}},
                            {"observedTimeUnixNano": "100", "timeUnixNano": "80", "body": {}},
                        ]
                    }
                ]
            }
        ],
    }
    lines = json.dumps(document, indent=2).splitlines(keepends=True)
    span, first, last, other = read_fragments([*lines, _spans({})], source="api")
    assert span.name == "}" and span.line == first.line == last.line == 1
    assert first.is_log and first.body == "line" and first.timestamp_ns == 99
    assert last.body is None and last.timestamp_ns == 80
    assert other.line == len(lines) + 1 and not other.is_log


@pytest.mark.parametrize(
    ("bad", "why"),
    [
        (None, "missing"),
        ("", "missing"),
        (0, "malformed"),
        ("+1" * 8, "malformed"),
        ("g" * 16, "malformed"),
        ("f" * 15, "malformed"),
        ("0" * 16, "zero"),
    ],
)
def test_invalid_ids_keep_the_original_and_never_supply_a_join_key(
    bad: str | int | None, why: str
) -> None:
    trace = bad * 2 if isinstance(bad, str) else bad
    record: Fields = {"traceId": trace, "spanId": bad, "parentSpanId": "x"}
    a, b = read_fragments([_spans(record, record)], source="same")
    assert a.pointer != b.pointer and a.raw == b.raw == record
    assert a.trace_id is a.span_id is a.parent_id is None
    assert b.issues == (f"traceId.{why}", f"spanId.{why}", "parentSpanId.malformed")


def test_typed_values_preserve_scalar_types_order_and_nested_empty_collections() -> None:
    typed: Fields = {
        "arrayValue": {
            "values": [
                {"kvlistValue": {"values": [{"key": "n", "value": {"intValue": "-7"}}]}},
                {"stringValue": "1"},
                {"doubleValue": 1.5},
                {"boolValue": False},
                {"bytesValue": "YQ=="},
                {"arrayValue": {}},
                {"kvlistValue": {}},
                {},
            ]
        }
    }
    (row,) = read_fragments([_spans({"attributes": [{"key": INPUT, "value": typed}]})], source="a")
    assert row.attributes[INPUT] == [{"n": -7}, "1", 1.5, False, "YQ==", [], {}, None]


@pytest.mark.parametrize(
    "bad",
    [
        b"\xff",
        b'{"reserved":"hidden"',
        '{"resourceSpans":[], "resourceSpans":[]}',
        '{"resourceLogs": [{"scopeLogs": "hidden"}]}',
        '{"input":"hidden"}',
        '{"resourceSpans":[], "value":NaN}',
        '{"resourceSpans":[], "value":1e999}',
        _spans({"status": {"code": "hidden"}}),
        _spans({"endTimeUnixNano": -1}),
        _spans({"startTimeUnixNano": False}),
        _spans({"startTimeUnixNano": 10, "endTimeUnixNano": 9}),
        _spans({"attributes": [{"key": "hidden", "value": {"intValue": "secret"}}]}),
        _spans({"attributes": [{"key": "hidden", "value": {"boolValue": True, "intValue": 0}}]}),
        _spans({"attributes": [{"key": INPUT, "value": {"stringValue": "[broken"}}]}),
    ],
)
def test_bad_tail_fails_privately_after_valid_evidence(bad: bytes | str) -> None:
    def partial() -> Iterator[bytes | str]:
        yield _spans({"name": "first"})
        yield bad

    stream = read_fragments(partial(), source="secret")
    assert next(stream).name == "first"
    with pytest.raises(OtlpError) as failure:
        next(stream)
    assert failure.value.line == 2
    assert str(failure.value).startswith("Invalid OTLP at line 2")
    assert not any(
        word in str(failure.value) for word in ("secret", "hidden", "reserved", "broken")
    )
    assert failure.value.__cause__ is None


def test_locations_and_backpressure_with_a_malformed_last_span() -> None:
    def lines() -> Iterator[str]:
        yield _spans({"name": "first"}, {"name": "second"}, {"attributes": "private"})
        raise AssertionError("reader consumed the next line")

    stream = read_fragments(lines(), source="api")
    assert [next(stream).name, next(stream).name] == ["first", "second"]
    with pytest.raises(OtlpError) as failure:
        next(stream)
    assert failure.value.pointer == "/resourceSpans/0/scopeSpans/0/spans/2"


def test_mixed_envelope_cannot_silently_drop_a_broken_scope() -> None:
    broken = {
        "resourceSpans": [
            {"scopeSpans": [{"spans": [{"name": "first"}]}, {"logRecords": [{"name": "hidden"}]}]}
        ]
    }
    stream = read_fragments([json.dumps(broken)], source="synthetic")
    assert next(stream).name == "first"
    with pytest.raises(OtlpError, match="line 1"):
        next(stream)


def test_large_pretty_export_still_preserves_escaped_braces_and_next_line() -> None:
    records: list[Fields] = [{"name": 'braces } { and "\\}"'} for _ in range(200)]
    pretty = json.dumps(json.loads(_spans(*records)), indent=2).splitlines(keepends=True)
    stream = read_fragments([*pretty, _spans({"name": "last"})], source="synthetic")
    assert [next(stream).raw for _ in range(200)] == records
    last = next(stream)
    assert last.line == len(pretty) + 1 and last.name == "last"


def test_unclosed_late_line_does_not_consume_the_rest_of_a_jsonl_stream() -> None:
    def damaged() -> Iterator[str]:
        yield _spans({"name": "first"})
        yield '{"resourceSpans": ['
        raise AssertionError("an invalid line caused the rest of the batch to be read")

    rows = read_fragments(damaged(), source="api")
    assert next(rows).name == "first"
    with pytest.raises(OtlpError, match="line 2"):
        next(rows)


@pytest.mark.parametrize(
    ("line", "pointer"),
    [
        ('{"resourceSpans":[{"scopeSpans":[]},42]}', "/resourceSpans/1"),
        (
            '{"resourceLogs":[{"scopeLogs":[{"logRecords":[]},false]}]}',
            "/resourceLogs/0/scopeLogs/1",
        ),
        (
            '{"resourceSpans":[{"scopeSpans":[{"spans":[{},false]}]}]}',
            "/resourceSpans/0/scopeSpans/0/spans/1",
        ),
    ],
)
def test_bad_element_points_to_itself(line: str, pointer: str) -> None:
    with pytest.raises(OtlpError) as failure:
        list(read_fragments([line], source="synthetic"))
    assert failure.value.pointer == pointer


def test_unclosed_first_envelope_cannot_consume_the_file() -> None:
    def damaged() -> Iterator[str]:
        yield '{"resourceSpans": ['
        yield _spans({})
        raise AssertionError("read into the next batch")

    with pytest.raises(OtlpError, match="line 1"):
        next(read_fragments(damaged(), source="api"))


def test_sanitize_stream_errors_after_a_valid_line() -> None:
    def broken() -> Iterator[bytes]:
        yield _spans({}).encode()
        raise OSError("sensitive path")

    rows = read_fragments(broken(), source="secret")
    assert next(rows).line == 1
    with pytest.raises(OtlpError) as failure:
        next(rows)
    assert failure.value.line == 2 and "sensitive" not in str(failure.value)


def test_oversized_envelope_stops_before_its_last_line() -> None:
    def oversized() -> Iterator[str]:
        yield "{"
        yield '"resourceSpans": [],"large": ['
        for _ in range(18):
            yield '"' + ("x" * 1024**2) + '",'
        raise AssertionError("accepted more than the per-object limit")

    with pytest.raises(OtlpError, match="limit"):
        next(read_fragments(oversized(), source="api"))


def test_resources_shared_over_scopes_are_decoded_once() -> None:
    line = (
        '{"resourceSpans":[{"resource":{"attributes":['
        '{"key":"service.name","value":{"stringValue":"api"}}]},'
        '"scopeSpans":[{"spans":[{}]},{"spans":[{}]}]}]}'
    )
    with patch("faultbook.ingest.otlp.reader.attributes", wraps=attributes) as decoded:
        left, right = read_fragments([line], source="api")
    resource = json.loads(line)["resourceSpans"][0]["resource"]
    assert sum(call.args == (resource,) for call in decoded.call_args_list) == 1
    assert (
        left.context.resource_attributes
        == right.context.resource_attributes
        == {"service.name": "api"}
    )


def test_multiline_first_object_can_start_with_a_field() -> None:
    lines = ['{"resourceSpans": [', '{"scopeSpans":[{"spans":[{"name":"one"}]}]}', "]}"]
    first, last = read_fragments([*lines, _spans({"name": "two"})], source="api")
    assert (first.line, last.line) == (1, 4)
    assert (first.name, last.name) == ("one", "two")


def test_binary_read_stops_before_the_end_of_an_oversized_row() -> None:
    raw = b'{"resourceSpans":[],"large":"' + b"x" * (17 * 1024**2) + b'"}'
    stream = BytesIO(raw)
    with pytest.raises(OtlpError, match="limit"):
        next(read_fragments(stream, source="api"))
    assert stream.tell() < len(raw)


def test_nested_metadata_in_a_formatted_export_is_not_another_export() -> None:
    lines = [
        "{",
        '"resourceSpans": [{"scopeSpans": [{"spans": [{"custom":',
        '{"resourceLogs":[]}',
        "}]}]}]}",
    ]
    (row,) = read_fragments(lines, source="api")
    assert row.raw["custom"] == {"resourceLogs": []}


def test_damaged_first_envelope_stops_before_rows_with_metadata() -> None:
    def damaged() -> Iterator[str]:
        yield '{"resourceSpans": ['
        yield '{"extra":"data","resourceLogs":[]}'
        raise AssertionError("an invalid row was treated as a multiline document")

    with pytest.raises(OtlpError, match="line 1"):
        next(read_fragments(damaged(), source="api"))


def test_bad_records_array_identifies_its_scope_after_an_earlier_valid_scope() -> None:
    raw = '{"resourceSpans":[{"scopeSpans":[{"spans":[{}]},{"spans":"secret"}]}]}'
    rows = read_fragments([raw], source="api")
    assert next(rows).pointer.endswith("/spans/0")
    with pytest.raises(OtlpError) as failure:
        next(rows)
    assert failure.value.pointer == "/resourceSpans/0/scopeSpans/1"
    assert "secret" not in str(failure.value)


def test_expanded_metadata_has_an_absolute_ceiling_and_resets_per_envelope() -> None:
    def envelope(count: int) -> str:
        scope = {
            "scope": {"extra": "x" * (2 * 1024**2)},
            "logRecords": [{"severityNumber": 1}] * count,
        }
        return json.dumps({"resourceLogs": [{"scopeLogs": [scope]}]})

    valid = envelope(5)
    assert sum(1 for _ in read_fragments([valid, valid], source="api")) == 10
    with pytest.raises(OtlpError, match="metadata exceeds") as failure:
        next(read_fragments([envelope(9)], source="api"))
    assert failure.value.pointer == "/resourceLogs/0/scopeLogs/0"


def test_empty_observations_count_toward_the_envelope_limit_and_reset_on_next_line() -> None:
    spans: list[Fields] = [{}] * 50_000
    full = json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]})
    stream = read_fragments([full, _spans({"name": "next"})], source="api")
    for index in range(len(spans)):
        row = next(stream)
        assert row.pointer.endswith(f"/spans/{index}") and row.line == 1
    assert next(stream).name == "next"


def test_excess_empty_spans_are_rejected_before_yielding_any_record() -> None:
    spans: list[Fields] = [{}] * 50_001
    raw = json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]})
    with pytest.raises(OtlpError, match="limit") as error:
        next(read_fragments([raw], source="api"))
    assert error.value.line == 1 and error.value.pointer.endswith("/spans")


def test_envelope_limit_combines_all_resources_scopes_and_signals_before_emission() -> None:
    rows: list[Fields] = [{}] * 12_500
    data = {
        "resourceSpans": [
            {"scopeSpans": [{"spans": rows}, {"spans": rows}]},
            {"scopeSpans": [{"spans": rows}]},
        ],
        "resourceLogs": [
            {"scopeLogs": [{"logRecords": rows}, {"logRecords": [{"severityNumber": 1}]}]}
        ],
    }
    stream = read_fragments([_spans({"name": "first"}), json.dumps(data)], source="api")
    assert next(stream).name == "first"
    with pytest.raises(OtlpError, match="limit") as error:
        next(stream)
    assert error.value.line == 2
    assert error.value.pointer == "/resourceLogs/0/scopeLogs/1/logRecords"


@pytest.mark.parametrize("key", ["resourceSpans", "resourceLogs"])
def test_nested_resource_array_survives_line_breaks(key: str) -> None:
    compact = _spans({"custom": {key: [{"other": True}]}})
    lines = compact.replace('[{"other": true}]', '[\n{"other": true}\n]').splitlines()
    (formatted,) = read_fragments(lines, source="api")
    (original,) = read_fragments([compact], source="api")
    assert formatted.raw == original.raw
