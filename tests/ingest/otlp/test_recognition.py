import json
from io import BytesIO

import pytest

from faultbook.ingest.otlp.reader import OtlpError, read_fragments
from faultbook.ingest.otlp.recognition import is_otlp, probe


@pytest.mark.parametrize(
    "raw",
    [
        b'{"resourceSpans":[{"scopeSpans":[{"spans":[{"name":"first"}]}]}]}\n',
        b'{"resourceLogs":[{"scopeLogs":[{"logRecords":[{"body":{}}]}]}]}\n',
        b'{"resourceLogs":[]}\n',
        b'{"resourceSpans":[{"scopeSpans":[]}]}\n',
    ],
)
def test_route_before_mapping_and_replay_first_line(raw: bytes) -> None:
    stream = BytesIO(raw + b"later\n")
    assert is_otlp(json.loads(raw))
    assert probe(stream)
    assert list(stream) == [raw, b"later\n"]


@pytest.mark.parametrize(
    "row",
    [
        None,
        [],
        "resourceSpans",
        {"input": "hello", "output": "world"},
        {"traceId": "a" * 32, "spanId": "b" * 16},
        {"nested": {"resourceLogs": []}},
        {"resourceLogs": "text"},
        {"resourceSpans": [{"scopeSpans": "free text"}]},
        {"resourceLogs": [{"scopeLogs": {"logRecords": ["text"]}}]},
        {"resourceSpans": [{"scopeSpans": [{"spans": "free text"}]}]},
        {"resourceLogs": [{"scopeLogs": [{"plain": "message"}]}]},
        {"resourceSpans": [{"start": 2, "end": 4}]},
    ],
)
def test_ordinary_rows_remain_available_for_mapping(row: object) -> None:
    assert not is_otlp(row)
    data = json.dumps(row).encode()
    stream = BytesIO(data)
    assert not probe(stream)
    assert stream.read() == data


def test_seekable_probe_restores_offset_and_reader_gets_first_record() -> None:
    stream = BytesIO(b'prefix\n\n{"resourceSpans":[{"scopeSpans":[{"spans":[{"name":"first"}]}]}]}')
    stream.seek(7)
    assert probe(stream) and stream.tell() == 7
    (first,) = read_fragments(stream, source="api")
    assert first.name == "first" and first.line == 2


def test_invalid_probe_restores_offset_without_disclosing_the_row() -> None:
    stream = BytesIO(b'prefix\n{"private":}')
    stream.seek(7)
    with pytest.raises(OtlpError) as failure:
        probe(stream)
    assert stream.tell() == 7 and "private" not in str(failure.value)
