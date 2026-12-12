import hashlib
import json
from collections.abc import Iterator
from dataclasses import replace
from itertools import repeat
from pathlib import Path
from traceback import format_exception

import pytest

from faultbook.ingest import records
from faultbook.ingest.jsonl.mapping import ADAPTER, confirm_mapping
from faultbook.ingest.jsonl.reader import JsonlError, inspect_stream, preview_jsonl, read_jsonl

OPTIONS: dict[str, records.Json] = {
    "input": "/q",
    "response": "/actual",
    "response_confirmed": True,
    "reference": "/output",
    "error": "/error",
    "missing": "/missing",
    "input_id": "/id",
    "execution_id": "/run",
    "evidence": "/calls",
}
BATCH = records.Batch(
    "synthetic", ADAPTER, confirm_mapping({"q": "q", "actual": None}, OPTIONS).to_dict()
)


def test_anonymous_rows_are_consumed_one_at_a_time_including_the_first() -> None:
    seen: list[int] = []

    def lines() -> Iterator[bytes]:
        for n in range(1, 4):
            seen.append(n)
            yield '{"q":"é","actual":false}\r\n'.encode()

    otlp, stream = inspect_stream(lines())
    assert not otlp and seen == [1]
    streamed = read_jsonl(stream, BATCH)
    for line in range(1, 4):
        record = next(streamed)
        assert record.location.line == len(seen) == line
        assert record.execution_id is record.input_id is None
        assert record.input == "é" and record.outcome == records.Outcome("response", False)
    assert next(streamed, None) is None


def test_response_types_and_reference_presence_survive_decoding() -> None:
    values: list[records.Json] = [None, "", 0, False, [], {}]
    lines = (json.dumps({"q": "q", "actual": value, "output": value}).encode() for value in values)
    decoded = list(read_jsonl(lines, BATCH))
    assert len(decoded) == len(values)
    for record, value in zip(decoded, values, strict=True):
        assert record.outcome is not None and record.outcome.state == "response"
        assert record.outcome.value is not records.ABSENT and record.reference is not records.ABSENT
        assert (
            records.canonical(record.outcome.value)
            == records.canonical(value)
            == records.canonical(record.reference)
        )


def test_failed_and_explicitly_missing_do_not_borrow_the_reference() -> None:
    failure, missing = read_jsonl(
        [
            b'{"q":"q","error":"timeout","output":"ref","run":90071992547409931234}',
            b'{"q":"q","missing":true,"id":0}',
        ],
        BATCH,
    )
    assert failure.outcome == records.Outcome("error", "timeout") and failure.reference == "ref"
    assert failure.execution_id == 90071992547409931234
    assert missing.outcome == records.Outcome("missing") and missing.reference is records.ABSENT
    assert missing.input_id == 0


@pytest.mark.parametrize(
    ("raw", "kind"),
    [
        (b"\t \r\n", "blank_line"),
        (b'{"q":', "invalid_json"),
        (b'{"q":"\xff"}', "invalid_utf8"),
        (b"\xef\xbb\xbf{}", "invalid_json"),
        (b"{}{}", "invalid_json"),
        (b"[]", "expected_object"),
        (b'{"a":1,"a":2}', "duplicate_key"),
        (rb'{"x":[{"a":1,"\u0061":2}]}', "duplicate_key"),
        (b'{"x":NaN}', "invalid_number"),
        (b'{"x":Infinity}', "invalid_number"),
        (b'{"x":-Infinity}', "invalid_number"),
        (b'{"x":1e900}', "invalid_number"),
        (b'{"q":"q"}', "missing_outcome"),
        (b'{"q":"q","output":"ref"}', "missing_outcome"),
        (b'{"q":"q","missing":false}', "missing_outcome"),
        (b'{"q":"q","error":false}', "missing_outcome"),
        (b'{"q":"q","missing":"yes"}', "incompatible_type"),
        (b'{"q":"q","actual":false,"error":"failed"}', "ambiguous_outcome"),
        (b'{"q":"q","missing":true,"error":"failed"}', "ambiguous_outcome"),
        (b'{"actual":"a"}', "missing_input"),
        (b'{"q":[],"actual":"a"}', "incompatible_type"),
        (b'{"q":"q","actual":"a","calls":{}}', "incompatible_type"),
        (b'{"q":"q","actual":"a","id":false}', "incompatible_type"),
        (b'{"q":"q","actual":"a","run":1.5}', "incompatible_type"),
        (b'{"q":"q","actual":"a","run":" "}', "incompatible_type"),
    ],
)
def test_invalid_line_rejects_batch(raw: bytes, kind: str) -> None:
    with pytest.raises(JsonlError) as caught:
        list(read_jsonl([raw], BATCH))
    assert caught.value.report["errors"] == {kind: 1}


def test_malformed_first_line_and_later_errors_are_all_checked_with_bounded_detail() -> None:
    lines = [b"!\n", *repeat(b" \n", 40), b"[]"]
    batch = replace(BATCH, file_fingerprint=hashlib.sha256(b"".join(lines)).hexdigest())
    otlp, stream = inspect_stream(iter(lines))
    assert not otlp
    with pytest.raises(JsonlError) as caught:
        list(read_jsonl(stream, batch, expose=lambda _, loc: loc.line != 1))
    report = caught.value.report
    assert report["rows"] == 42
    assert report["errors"] == {"invalid_json": 1, "blank_line": 40, "expected_object": 1}
    issues = report["issues"]
    assert isinstance(issues, list) and len(issues) == 20
    assert issues[0] == {"line": 2, "path": "", "kind": "blank_line"}
    assert preview_jsonl([], BATCH)["errors"] == {"empty_file": 1}


@pytest.mark.parametrize("split", ["test", "audit"])
def test_reserved_diagnostics_never_disclose_keys_ids_or_values(
    split: records.Split, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "reserved-marker"
    options: dict[str, records.Json] = {**OPTIONS, "input": "/" + secret}
    mapping = confirm_mapping({secret: "template"}, options)
    batch = replace(BATCH, mapping=mapping.to_dict(), source=secret, split=split)
    lines = [
        b'{"reserved-marker":"reserved-marker","actual":0,"id":"reserved-marker"}',
        b'{"reserved-marker":1,"actual":false}',
        b'{"reserved-marker":1,"reserved-marker":2}',
        b'{"reserved-marker":"reserved-marker"',
        b'{"actual":"reserved-marker"}',
    ]

    lines = [line + b"\n" for line in lines]
    batch = replace(batch, file_fingerprint=hashlib.sha256(b"".join(lines)).hexdigest())

    def forbidden(_: records.Batch, _location: records.Location) -> bool:
        pytest.fail("A reserved batch must never request exposure")

    per_line = [
        preview_jsonl([line], replace(batch, file_fingerprint=None))["new_fields"] for line in lines
    ]
    assert per_line == [2, 1, 0, 0, 1]
    preview = preview_jsonl(lines, batch, sample_line=1, expose=forbidden)
    with pytest.raises(JsonlError) as caught:
        list(read_jsonl(lines, batch, expose=forbidden))
    assert (
        preview
        == caught.value.report
        == {
            "rows": 5,
            "objects": 3,
            "new_fields": 4,
            "errors": {
                "incompatible_type": 1,
                "duplicate_key": 1,
                "invalid_json": 1,
                "missing_input": 1,
            },
        }
    )
    error = caught.value
    assert error.__context__ is error.__cause__ is None
    assert secret not in repr((vars(error), error, format_exception(error), preview, caplog.text))


def test_preview_only_releases_fields_after_recording_the_exposure_even_if_cancelled() -> None:
    exposures: list[int] = []

    def record(verified: records.Batch, location: records.Location) -> bool:
        assert verified == batch
        exposures.append(location.line)
        return True

    batch = records.Batch("synthetic", ADAPTER)
    lines = [b'{"hidden":"never"}\n', b'{"q":"eligible"}']
    batch = replace(batch, file_fingerprint=hashlib.sha256(b"".join(lines)).hexdigest())
    assert "fields" not in preview_jsonl(lines, batch, sample_line=1)
    assert "fields" not in preview_jsonl(lines, batch, sample_line=1, expose=lambda _, _loc: False)
    preview = preview_jsonl(lines, batch, sample_line=2, expose=record)
    assert exposures == [2]
    assert preview["fields"] == [{"pointer": "/q", "type": "string"}]
    assert "eligible" not in records.canonical(preview) and "hidden" not in records.canonical(
        preview
    )


@pytest.mark.parametrize(
    ("first", "count"),
    [
        (b'{"resourceSpans":[{"scopeSpans":[{"spans":[{}]}]}]}', 60),
        (b'{"resourceLogs":[{"scopeLogs":[{"logRecords":[{}]}]}]}', 288),
    ],
)
def test_otlp_envelopes_bypass_mapping_and_keep_every_line(first: bytes, count: int) -> None:
    otlp, stream = inspect_stream(repeat(first, count))
    assert otlp and list(stream) == [first] * count
    preview = preview_jsonl(
        [first], records.Batch("synthetic", ADAPTER), sample_line=1, expose=lambda _, _loc: True
    )
    assert "fields" not in preview and preview["errors"] == {"otlp": 1}
    with pytest.raises(JsonlError) as caught:
        list(read_jsonl([b'{"q":"q","actual":0}', first], BATCH))
    assert caught.value.report["errors"] == {"otlp": 1}


def test_interrupted_reserved_input_does_not_expose_a_filename() -> None:
    def interrupted() -> Iterator[bytes]:
        yield b'{"q":"safe","actual":0}'
        raise OSError("reserved-marker.jsonl")

    with pytest.raises(JsonlError) as caught:
        list(read_jsonl(interrupted(), replace(BATCH, split="test")))
    error = caught.value
    assert error.report["errors"] == {"read_error": 1}
    assert error.__context__ is None and "reserved-marker" not in repr(format_exception(error))


@pytest.mark.parametrize(
    "number", ["1e-400", "-1e-400", "0.100000000000000001", "9007199254740993.0"]
)
def test_rounding_cannot_collapse_distinct_input_groups(number: str) -> None:
    mapping = confirm_mapping({"q": 0.0, "actual": "a"}, OPTIONS)
    batch = replace(BATCH, mapping=mapping.to_dict())
    raw = ('{"q":' + number + ',"actual":"a"}').encode()
    with pytest.raises(JsonlError) as caught:
        list(read_jsonl([raw], batch))
    assert caught.value.report["errors"] == {"invalid_number": 1}


@pytest.mark.parametrize("outcome", [{"error": "failed"}, {"missing": True}])
def test_failure_retains_the_presence_of_a_null_response(outcome: dict[str, records.Json]) -> None:
    rows = ({"q": "q", **outcome}, {"q": "q", "actual": None, **outcome})
    absent, explicit = read_jsonl((json.dumps(row).encode() for row in rows), BATCH)
    assert absent.outcome == explicit.outcome
    assert "/actual" not in absent.metadata and explicit.metadata == {"/actual": None}


def _nested_batch() -> records.Batch:
    template: dict[str, records.Json] = {"q": "q", "result": {"text": "a"}}
    mapping = confirm_mapping(template, {**OPTIONS, "response": "/result/text"})
    return replace(BATCH, mapping=mapping.to_dict())


@pytest.mark.parametrize(
    ("marker", "expected"),
    [
        ({"error": "failed"}, records.Outcome("error", "failed")),
        ({"missing": True}, records.Outcome("missing")),
    ],
)
def test_null_response_parent_preserves_explicit_failure(
    marker: dict[str, records.Json], expected: records.Outcome
) -> None:
    raw = json.dumps({"q": "q", "result": None, **marker}).encode()
    (row,) = read_jsonl([raw], _nested_batch())
    assert row.outcome == expected
    assert "/result/text" not in row.metadata


@pytest.mark.parametrize(
    "raw",
    [
        b'{"q":"q","result":null}',
        b'{"q":"q","result":null,"error":false,"missing":false}',
        b'{"q":"q","result":"invalid","error":"failed"}',
        b'{"q":"q","result":[],"missing":true}',
    ],
)
def test_invalid_nested_response_still_rejects_batch(raw: bytes) -> None:
    with pytest.raises(JsonlError):
        list(read_jsonl([raw], _nested_batch()))


def test_route_before_applying_ordinary_decimal_checks() -> None:
    raw = b'{"resourceLogs":[{"scopeLogs":[]}],"extra":1e-400}\n'
    otlp, stream = inspect_stream(iter([raw]))
    assert otlp and list(stream) == [raw]


def test_routing_preserves_a_formatted_otlp_file(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.jsonl"
    raw = b'{\n  "resourceSpans": [{"scopeSpans": []}]\n}\n'
    path.write_bytes(raw)
    with path.open("rb") as file:
        otlp, stream = inspect_stream(file)
        assert otlp and b"".join(stream) == raw


def test_representable_decimals_remain_numbers() -> None:
    (row,) = read_jsonl([b'{"q":"q","actual":[0.1,1.25e-8,0.0]}'], BATCH)
    assert row.outcome == records.Outcome("response", [0.1, 1.25e-8, 0.0])


@pytest.mark.parametrize("markers", [{"error": None}, {"error": False}, {"missing": False}])
def test_inactive_outcome_markers_remain_distinct_from_absence(
    markers: dict[str, records.Json],
) -> None:
    row = {"q": "q", "actual": False}
    absent, explicit = read_jsonl(
        (json.dumps(item).encode() for item in (row, {**row, **markers})), BATCH
    )
    assert absent.outcome == explicit.outcome == records.Outcome("response", False)
    assert absent.metadata == {}
    assert records.canonical(explicit.metadata) == records.canonical(
        {"/" + name: value for name, value in markers.items()}
    )


def test_inactive_markers_survive_other_failure_states() -> None:
    failed, missing = read_jsonl(
        [
            b'{"q":"q","actual":null,"error":"failed","missing":false}',
            b'{"q":"q","actual":null,"error":false,"missing":true}',
        ],
        BATCH,
    )
    assert failed.outcome == records.Outcome("error", "failed")
    assert failed.metadata == {"/actual": None, "/missing": False}
    assert missing.outcome == records.Outcome("missing")
    assert missing.metadata == {"/actual": None, "/error": False}


@pytest.mark.parametrize(
    "first",
    [
        b'\n  \n{"resourceSpans":[{"scopeSpans":[]}]}\n',
        b'{\n "resourceLogs": [\n  {"scopeLogs": []}\n ]\n}\n',
    ],
)
def test_streaming_probe_recognizes_the_first_document_and_replays_every_line(first: bytes) -> None:
    tail = b'{"resourceLogs":[]}\n'
    lines = iter([*first.splitlines(keepends=True), tail])
    otlp, stream = inspect_stream(lines)
    assert otlp
    assert list(stream) == [*first.splitlines(keepends=True), tail]


def test_preview_bounds_field_details_and_counts_all_new_paths() -> None:
    raw = json.dumps({"q": "q", "actual": False, "extra": [0] * 1000}).encode()
    batch = replace(BATCH, file_fingerprint=hashlib.sha256(raw).hexdigest())
    preview = preview_jsonl([raw], batch, sample_line=1, expose=lambda _, _loc: True)
    assert preview["new_fields"] == 1001
    assert preview.get("fields_truncated") is True
    for name in ("fields", "changes"):
        details = preview[name]
        assert isinstance(details, list) and 0 < len(details) <= 256
    assert len(list(read_jsonl([raw], batch))) == 1


@pytest.mark.parametrize(
    ("extra", "kind"),
    [
        (b'"' + b"x" * 1_048_576 + b'"', "row_too_large"),
        (b"[" + b"0," * 70_000 + b"0]", "too_many_values"),
        (b"[" * 70 + b"0" + b"]" * 70, "too_deep"),
    ],
)
def test_large_unmapped_values_reject_the_whole_snapshot(
    tmp_path: Path, extra: bytes, kind: str
) -> None:
    from faultbook.ingest.jsonl.reader import file_reader

    source = tmp_path / "large.jsonl"
    source.write_bytes(b'{"q":"q","actual":0,"other":' + extra + b"}\n")
    with pytest.raises(JsonlError) as caught:
        list(file_reader(BATCH)(source))
    assert caught.value.report["errors"] == {kind: 1}


def test_failed_probe_does_not_turn_a_read_error_into_a_valid_prefix() -> None:
    def interrupted() -> Iterator[bytes]:
        yield b"{\n"
        raise OSError("private-file")

    with pytest.raises(JsonlError) as caught:
        inspect_stream(interrupted())
    assert caught.value.report["errors"] == {"read_error": 1}
    assert "private-file" not in repr(format_exception(caught.value))


def test_long_pointer_rejected_before_selecting_private_details() -> None:
    raw = json.dumps({"q": "q", "actual": False, "/": {"~" * 2050: "private"}}).encode()
    report = preview_jsonl([raw], BATCH)
    assert report["errors"] == {"pointer_too_long": 1}
    assert "private" not in records.canonical(report)


@pytest.mark.parametrize(
    ("key", "count"),
    [("🧪" * 1024, 2048), ("\ud800" * 1024, 1500)],
    ids=["utf8", "escaped-surrogate"],
)
def test_expanded_evidence_paths_keep_small_arrays_and_reject_large_ones(
    key: str, count: int
) -> None:
    template: dict[str, records.Json] = {"q": "q", "actual": "a", key: [0]}
    mapping = confirm_mapping(template, {**OPTIONS, "evidence": "/" + key})
    batch = replace(BATCH, mapping=mapping.to_dict())
    (row,) = read_jsonl([json.dumps(template).encode()], batch)
    assert row.parts == (records.Part(f"/{key}/0", "evidence", 0),)

    large = json.dumps({**template, key: [0] * count}).encode()
    with pytest.raises(JsonlError) as caught:
        list(read_jsonl([large], batch))
    assert caught.value.report["errors"] == {"evidence_paths_too_large": 1}


def test_failed_rewind_never_returns_a_truncated_stream() -> None:
    from io import BytesIO

    class BrokenRewind(BytesIO):
        def seek(self, pos: int, whence: int = 0, /) -> int:
            raise OSError("private-path")

    with pytest.raises(JsonlError) as caught:
        inspect_stream(BrokenRewind(b'{"q":"first"}\n{"q":"last"}\n'))
    assert caught.value.report["errors"] == {"read_error": 1}
    assert "private-path" not in repr(format_exception(caught.value))


def test_oversized_line_preserves_later_errors_and_verified_line_numbers() -> None:
    from io import BytesIO

    data = b"{}\n" + b"x" * 2_500_000 + b'\n{"q":"next"}\n'
    batch = replace(BATCH, file_fingerprint=hashlib.sha256(data).hexdigest())
    with pytest.raises(JsonlError) as caught:
        list(read_jsonl(BytesIO(data), batch, expose=lambda _, loc: loc.line != 1))
    report = caught.value.report
    assert report["rows"] == 3
    assert report["errors"] == {"missing_input": 1, "row_too_large": 1, "missing_outcome": 1}
    assert report["issues"] == [
        {"line": 2, "kind": "row_too_large", "path": ""},
        {"line": 3, "kind": "missing_outcome", "path": "/actual"},
    ]
    changed = preview_jsonl(BytesIO(data + b"{}"), batch, expose=lambda _, _loc: True)
    assert "issues" not in changed
    reserved = preview_jsonl(
        BytesIO(data), replace(batch, split="audit"), expose=lambda _, _loc: True
    )
    assert "issues" not in reserved and reserved["errors"] == report["errors"]


def test_closed_source_cannot_be_routed_as_a_partial_file() -> None:
    def interrupted() -> Iterator[bytes]:
        yield b"\n"
        raise ValueError("private-path")

    with pytest.raises(JsonlError) as caught:
        inspect_stream(interrupted())
    assert caught.value.report["errors"] == {"read_error": 1}
    assert "private-path" not in repr(format_exception(caught.value))


@pytest.mark.parametrize("seekable", [False, True])
def test_routed_oversized_row_counts_as_one_physical_line(seekable: bool) -> None:
    from io import BytesIO

    class Source(BytesIO):
        def seekable(self) -> bool:
            return seekable

    data = b'{"q":"first","actual":0}\n' + b"x" * (17 * 1024**2) + b"\n{}\n"
    otlp, stream = inspect_stream(Source(data))
    assert not otlp
    with pytest.raises(JsonlError) as caught:
        list(read_jsonl(stream, BATCH))
    assert caught.value.report["rows"] == 3
    assert caught.value.report["errors"] == {"row_too_large": 1, "missing_input": 1}
