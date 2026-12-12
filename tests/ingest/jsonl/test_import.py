import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from itertools import islice
from pathlib import Path

import pytest

from faultbook.ingest import project, records, storage
from faultbook.ingest.jsonl.mapping import ADAPTER, confirm_mapping, load_mapping
from faultbook.ingest.jsonl.reader import JsonlError, file_reader, preview_jsonl, read_jsonl

_FAILURES = {100, 146, 182, 232, 319, 401}


def _row(line: int, nested: bool) -> dict[str, records.Json]:
    prompt = f"Meter {(line - 1) % 200}?"
    row: dict[str, records.Json] = {"output": "reference", "run": 2**64 + line}
    row["input"] = [{"role": "user", "content": prompt}] if nested else prompt
    if line in _FAILURES:
        row["error"] = "timeout"
    else:
        row["result"] = {"text": "reading"} if nested else "reading"
    return row


def _lines(nested: bool, *, broken: bool = False) -> Iterator[bytes]:
    for line in range(1, 404):
        row = _row(line, nested)
        if broken and line == 403:
            row["renamed"] = row.pop("input")
        yield (json.dumps(row) + "\n").encode()


def _batch(nested: bool) -> records.Batch:
    choices: dict[str, records.Json] = {
        "input": "/input",
        "execution_id": "/run",
        "response": "/result/text" if nested else "/result",
        "response_confirmed": True,
        "error": "/error",
        "reference": "/output",
    }
    return records.Batch(
        "meter",
        ADAPTER,
        confirm_mapping(_row(1, nested), choices).to_dict(),
        origin="synthetic",
        selection={"method": "challenge"},
    )


@pytest.mark.parametrize("nested", [False, True])
def test_whole_stream_retains_failures_beyond_preview_and_rejects_bad_last_row(
    nested: bool,
) -> None:
    batch = _batch(nested)
    preview = preview_jsonl(islice(_lines(nested, broken=True), 20), batch)
    assert preview["rows"] == 20 and preview["errors"] == {}
    assert all(
        record.outcome and record.outcome.state == "response"
        for record in read_jsonl(islice(_lines(nested), 20), batch)
    )
    staged = 0
    digest = hashlib.sha256()
    for raw in _lines(nested, broken=True):
        digest.update(raw)
    broken_batch = replace(batch, file_fingerprint=digest.hexdigest())
    with pytest.raises(JsonlError) as caught:
        for _ in read_jsonl(
            _lines(nested, broken=True), broken_batch, expose=lambda _, loc: loc.line == 403
        ):
            staged += 1
    assert staged == 402
    assert caught.value.report["issues"] == [
        {"line": 403, "kind": "missing_input", "path": "/input"}
    ]
    inputs: set[str] = set()
    outcomes: Counter[str] = Counter()
    for line, record in enumerate(read_jsonl(_lines(nested), batch), 1):
        assert record.location.line == line and record.execution_id == 2**64 + line
        assert record.input is not records.ABSENT and record.outcome is not None
        inputs.add(records.canonical(record.input))
        assert record.outcome.state == ("error" if line in _FAILURES else "response")
        outcomes[record.outcome.state] += 1
    assert len(inputs) == 200 and outcomes == {"response": 397, "error": 6}


def test_storage_rolls_back_retries_once_and_reuses_the_saved_mapping(tmp_path: Path) -> None:
    workspace = project.Project("batch", home=tmp_path)
    batch = _batch(True)
    source = tmp_path / "synthetic.jsonl"
    with source.open("wb") as file:
        file.writelines(_lines(True, broken=True))
    with pytest.raises(storage.ImportRejected):
        workspace.import_file(batch, source, file_reader(batch))
    assert not workspace.development_ids()
    assert not list((workspace.directory / "raw").iterdir())
    with source.open("wb") as file:
        file.writelines(_lines(True))
    summary = workspace.import_file(batch, source, file_reader(batch))
    assert summary.new == 403 and not summary.replay
    reopened = project.Project("batch", home=tmp_path)
    with closing(sqlite3.connect(reopened.directory / "faultbook.db")) as db:
        [(saved, filename, origin, selection)] = db.execute(
            "SELECT mapping, filename, origin, selection FROM batches WHERE source = ?",
            (batch.source,),
        )
        assert (filename, origin, json.loads(selection)) == (
            source.name,
            "synthetic",
            batch.selection,
        )
        assert db.execute("SELECT COUNT(DISTINCT group_id) FROM items").fetchone() == (200,)
        assert db.execute("SELECT COUNT(DISTINCT line) FROM fragments").fetchone() == (403,)
        outcomes = Counter(
            json.loads(value)["state"]
            for (value,) in db.execute("SELECT value FROM facts WHERE field = ?", ('["outcome"]',))
        )
        assert outcomes == {"response": 397, "error": 6}
    restored = replace(batch, mapping=load_mapping(json.loads(saved)).to_dict())
    renamed = source.rename(tmp_path / "replay.jsonl")
    replay = reopened.import_file(restored, renamed, file_reader(restored))
    assert replay.replay and replay.unchanged == 403 and replay.new == 0
    assert len(reopened.development_ids()) == 403
    source.write_bytes(b'{"input":"changed type","result":{"text":"reading"}}')
    with pytest.raises(storage.ImportRejected):
        reopened.import_file(restored, source, file_reader(restored))
    with source.open("wb") as file:
        file.writelines(islice(_lines(True), 2))
    match = reopened.import_file(restored, source, file_reader(restored))
    assert not match.replay and match.unchanged == 2 and match.new == 0
    assert len(reopened.development_ids()) == 403


def test_identical_anonymous_rows_are_separate_and_cross_file_matches_stay_provisional(
    tmp_path: Path,
) -> None:
    workspace = project.Project("anonymous", home=tmp_path)
    batch = _batch(False)
    source = tmp_path / "anonymous.jsonl"
    row = b'{"input":"q","result":"same"}\n'
    source.write_bytes(row * 2)
    assert workspace.import_file(batch, source, file_reader(batch)).new == 2
    source.write_bytes(row)
    summary = workspace.import_file(batch, source, file_reader(batch))
    assert summary.unresolved == 1
    assert len(workspace.development_ids()) == 3
    for item_id in workspace.development_ids():
        item = workspace.read(item_id)
        assert item is not None and item.provisional and item.ambiguous


def test_cancelled_development_preview_still_records_exposure_and_respects_later_reservation(
    tmp_path: Path,
) -> None:
    workspace = project.Project("cancelled", home=tmp_path)
    batch = _batch(False)
    source = tmp_path / "view.jsonl"
    raw = next(_lines(False))
    source.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    batch = replace(batch, file_fingerprint=digest)
    workspace.import_file(batch, source, file_reader(batch))
    (item,) = workspace.development_ids()

    def expose(verified: records.Batch, location: records.Location) -> bool:
        assert verified == batch and location == records.Location(1)
        return workspace.read(item) is not None

    source.write_bytes(b'{"input":"changed","result":"a","private-key":1}')
    with source.open("rb") as stream:
        assert "fields" not in preview_jsonl(stream, batch, sample_line=1, expose=expose)
    with closing(sqlite3.connect(workspace.directory / "faultbook.db")) as db:
        assert db.execute("SELECT exposed FROM input_groups").fetchall() == [(0,)]
    snapshot = workspace.directory / "raw" / digest
    with snapshot.open("rb") as stream:
        assert "fields" in preview_jsonl(stream, batch, sample_line=1, expose=expose)
    reopened = project.Project("cancelled", home=tmp_path)
    reopened.reserve(item, "test", "synthetic")
    with snapshot.open("rb") as stream:
        assert "fields" not in preview_jsonl(stream, batch, sample_line=1, expose=expose)
    with closing(sqlite3.connect(reopened.directory / "faultbook.db")) as db:
        assert db.execute("SELECT exposed, retired FROM input_groups").fetchall() == [(1, 1)]


def test_null_response_on_error_survives_storage_and_reload(tmp_path: Path) -> None:
    workspace = project.Project("presence", home=tmp_path)
    source = tmp_path / "synthetic.jsonl"
    source.write_bytes(
        b'{"input":"q","run":1,"error":"failed"}\n'
        b'{"input":"q","run":2,"error":"failed","result":null}\n'
    )
    batch = _batch(False)
    assert workspace.import_file(batch, source, file_reader(batch)).new == 2

    reopened = project.Project("presence", home=tmp_path)
    first, second = reopened.development_ids()
    absent, explicit = reopened.read(first), reopened.read(second)
    assert absent and explicit and (absent.execution_id, explicit.execution_id) == (1, 2)
    field = ("metadata", "/result")
    assert not any(fact.field == field for fact in absent.facts)
    assert [fact.value for fact in explicit.facts if fact.field == field] == [None]


def test_inactive_markers_remain_distinct_after_sqlite_reload(tmp_path: Path) -> None:
    workspace = project.Project("markers", home=tmp_path)
    source = tmp_path / "synthetic.jsonl"
    row: dict[str, records.Json] = {"input": "q", "result": False}
    markers: list[dict[str, records.Json]] = [
        {},
        {"error": None},
        {"error": False},
        {"missing": False},
    ]
    with source.open("wb") as file:
        for i, marker in enumerate(markers):
            file.write((json.dumps({**row, "run": i, **marker}) + "\n").encode())
    options: dict[str, records.Json] = {
        "input": "/input",
        "execution_id": "/run",
        "response": "/result",
        "response_confirmed": True,
        "error": "/error",
        "missing": "/missing",
    }
    batch = records.Batch("markers", ADAPTER, confirm_mapping(row, options).to_dict())
    assert workspace.import_file(batch, source, file_reader(batch)).new == len(markers)

    reopened = project.Project("markers", home=tmp_path)
    for item_id, expected in zip(reopened.development_ids(), markers, strict=True):
        item = reopened.read(item_id)
        assert item is not None
        metadata = {fact.field: fact.value for fact in item.facts if fact.field[0] == "metadata"}
        assert len(metadata) == len(expected)
        for name, value in expected.items():
            assert metadata[("metadata", "/" + name)] is value


@pytest.mark.parametrize("history", [False, True])
@pytest.mark.parametrize("logs_first", [False, True])
def test_an_audit_row_protects_the_matching_trace_even_if_only_a_log_has_input(
    tmp_path: Path, logs_first: bool, history: bool
) -> None:
    from faultbook.ingest.otlp.adapter import reader

    workspace = project.Project("combined", home=tmp_path)
    messages: list[records.Json] = [{"role": "user", "content": "Which meter?"}]
    row: dict[str, records.Json] = {"q": messages, "a": "South"}
    mapping = confirm_mapping(row, {"input": "/q", "response": "/a", "response_confirmed": True})
    batch = records.Batch("sample", ADAPTER, mapping.to_dict(), split="audit")
    source = tmp_path / "input.jsonl"
    source.write_text(json.dumps(row), encoding="utf-8")
    workspace.import_file(batch, source, file_reader(batch))

    ids = {"traceId": "ab" * 16, "spanId": "cd" * 8}
    span = {**ids, "name": "generate_content demo"}
    if history:
        messages = [*messages, {"role": "assistant", "content": "Checking."}]
    attribute = {"key": "gen_ai.input.messages", "value": {"stringValue": json.dumps(messages)}}
    log = {**ids, "attributes": [attribute]}
    exports = [
        {"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]},
        {"resourceLogs": [{"scopeLogs": [{"logRecords": [log]}]}]},
    ]
    if logs_first:
        exports.reverse()
    otlp = records.Batch("second", "otlp")
    for export in exports:
        source.write_text(json.dumps(export), encoding="utf-8")
        workspace.import_file(otlp, source, reader(records, source=otlp.source))
        if "resourceLogs" in export:
            assert not workspace.development_ids()
    reopened = project.Project("combined", home=tmp_path)
    assert not reopened.development_ids() and reopened.read(2) is None


@pytest.mark.parametrize("audit_first", [False, True])
@pytest.mark.parametrize("instruction", ["North", "South"])
@pytest.mark.parametrize("history", [False, True])
def test_system_text_across_formats(
    tmp_path: Path, audit_first: bool, instruction: str, history: bool
) -> None:
    from faultbook.ingest.otlp.adapter import reader

    workspace = project.Project("combined", home=tmp_path)
    source = tmp_path / "synthetic.jsonl"
    user: records.Json = {"role": "user", "content": "Which meter?"}
    system: records.Json = {"role": "system", "parts": [{"type": "text", "content": "North"}]}
    messages: list[records.Json] = [system, user]
    if history:
        messages.append({"role": "assistant", "content": "Looking."})
    row: dict[str, records.Json] = {"q": messages, "a": "South"}
    mapping = confirm_mapping(row, {"input": "/q", "response": "/a", "response_confirmed": True})
    batch = records.Batch("sample", ADAPTER, mapping.to_dict(), split="audit")
    log = {
        "traceId": "ab" * 16,
        "spanId": "cd" * 8,
        "attributes": [
            {"key": "gen_ai.system_instructions", "value": {"stringValue": instruction}},
            {"key": "gen_ai.input.messages", "value": {"stringValue": json.dumps([user])}},
        ],
    }
    export = {"resourceLogs": [{"scopeLogs": [{"logRecords": [log]}]}]}
    audit = batch, json.dumps(row), file_reader(batch)
    dev = records.Batch("api", "otlp"), json.dumps(export), reader(records, source="api")
    for plan, content, read in (audit, dev) if audit_first else (dev, audit):
        source.write_text(content, encoding="utf-8")
        workspace.import_file(plan, source, read)
    reopened = project.Project("combined", home=tmp_path)
    assert len(reopened.development_ids()) == int(instruction != "North")
    if instruction == "North":
        assert reopened.read(1) is None and reopened.read(2) is None


def test_delegated_import_preserves_escaped_characters(tmp_path: Path) -> None:
    workspace = project.Project("delegated", home=tmp_path)
    source = tmp_path / "synthetic.jsonl"
    row = _row(1, False)
    row["input"] = "meter-\ud800"
    row["result"] = "reply-\udfff"
    source.write_text(json.dumps(row), encoding="utf-8")
    batch = _batch(False)
    workspace.submit_file(batch, source, file_reader(batch))
    assert workspace.development_ids() == (1,)
    item = workspace.read(1)
    assert item is not None
    assert any(fact.field == ("input",) and fact.value == row["input"] for fact in item.facts)


def test_remapping_cannot_link_independent_jsonl_rows(tmp_path: Path) -> None:
    workspace = project.Project("remap", home=tmp_path)
    source = tmp_path / "synthetic.jsonl"
    first: dict[str, records.Json] = {"q": "x", "alt": "y", "a": "ok", "run": 0}
    second = {**first, "q": "y", "alt": "x", "run": 1}
    source.write_text(json.dumps(first) + "\n" + json.dumps(second), encoding="utf-8")
    choices: list[dict[str, records.Json]] = [
        {"input": "/q", "execution_id": "/run"},
        {"input": "/alt"},
    ]
    for choice in choices:
        mapping = confirm_mapping(first, {**choice, "response": "/a", "response_confirmed": True})
        batch = records.Batch("sample", ADAPTER, mapping.to_dict())
        workspace.import_file(batch, source, file_reader(batch))
    left, right = workspace.read(1), workspace.read(4)
    assert left and right
    with pytest.raises(ValueError):
        workspace.confirm_match(left, right, "replay", "same question on different rows")
