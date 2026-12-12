import json
from pathlib import Path

import pytest

from faultbook.ingest import records
from faultbook.ingest.otlp.adapter import reader
from faultbook.ingest.otlp.values import INPUT
from faultbook.ingest.project import Project


def _export(
    trace: str,
    instruction: str,
    *,
    inline: bool = False,
    log: bool = False,
    history: bool = False,
    scalar: bool = False,
) -> bytes:
    parts: list[records.Json] = [{"type": "text", "content": instruction}]
    messages: list[records.Json] = [{"role": "user", "content": "Which meter?"}]
    if inline:
        messages.insert(0, {"role": "system", "parts": parts})
    if history:
        messages.append({"role": "assistant", "content": "Checking."})
        messages.append({"role": "tool", "content": "Meter 2"})
    fields = {INPUT: json.dumps(messages)}
    if not inline:
        fields["gen_ai.system_instructions"] = instruction if scalar else json.dumps(parts)
    row = {
        "traceId": trace * 16,
        "spanId": "cd" * 8,
        "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in fields.items()],
    }
    if log:
        return json.dumps({"resourceLogs": [{"scopeLogs": [{"logRecords": [row]}]}]}).encode()
    return json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": [row]}]}]}).encode()


@pytest.mark.parametrize("scalar", [False, True])
@pytest.mark.parametrize("audit_first", [False, True])
@pytest.mark.parametrize("log", [False, True])
@pytest.mark.parametrize("history", [False, True])
def test_system_context_protects_the_same_request(
    project: Project, source: Path, audit_first: bool, log: bool, history: bool, scalar: bool
) -> None:
    audit = records.Batch("api", "otlp", split="audit"), _export("ab", "North", inline=True)
    dev = (
        records.Batch("api", "otlp"),
        _export("ef", "North", log=log, history=history, scalar=scalar),
    )
    for batch, data in (audit, dev) if audit_first else (dev, audit):
        source.write_bytes(data)
        project.import_file(batch, source, reader(records, source="api"))
    assert project.development_ids() == ()
    assert project.read(1) is None and project.read(2) is None


def test_different_system_context_keeps_requests_independent(
    project: Project, source: Path
) -> None:
    source.write_bytes(_export("ab", "North"))
    project.import_file(
        records.Batch("api", "otlp", split="audit"), source, reader(records, source="api")
    )
    source.write_bytes(_export("ef", "South"))
    project.import_file(records.Batch("api", "otlp"), source, reader(records, source="api"))
    assert project.development_ids() == (2,)


@pytest.mark.parametrize(
    "instructions",
    ["North", {"role": "system", "content": "North"}, [{"role": "system", "content": "North"}]],
)
def test_system_context_preserves_original_attributes(
    source: Path, instructions: records.Json
) -> None:
    raw = json.loads(_export("ab", "North"))
    span = raw["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    span["attributes"][1]["value"]["stringValue"] = (
        instructions if isinstance(instructions, str) else json.dumps(instructions)
    )
    source.write_bytes(json.dumps(raw).encode())
    (record,) = reader(records, source="api")(source)
    assert record.input == [
        {"role": "system", "content": "North"},
        {"role": "user", "content": "Which meter?"},
    ]
    original = next(iter(record.steps[0].attributes.values()))
    assert isinstance(original, dict) and original["span"] == span


def test_system_text_with_extra_context_is_not_flattened(source: Path) -> None:
    raw = json.loads(_export("ab", "North"))
    span = raw["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    parts = [{"type": "text", "content": "North", "site": "pier"}]
    span["attributes"][1]["value"]["stringValue"] = json.dumps(parts)
    source.write_bytes(json.dumps(raw).encode())
    (record,) = reader(records, source="api")(source)
    assert isinstance(record.input, list)
    assert record.input[0] == {"role": "system", "parts": parts}
