from dataclasses import replace

import pytest

from faultbook.ingest.records import (
    ABSENT,
    Batch,
    ExternalGrade,
    Json,
    Location,
    Outcome,
    Record,
    Step,
    canonical,
    fingerprint,
)


def test_batch_preserves_provenance_and_rechecks_mapping() -> None:
    batch = Batch(
        "service",
        "jsonl/1",
        {"input": "/q", "response": "/a"},
        origin="synthetic",
        versions={"model": None},
        selection={"method": "challenge"},
        split="test",
        file_fingerprint="a" * 64,
    )
    reordered = replace(batch, mapping={"response": "/a", "input": "/q"})
    assert reordered.mapping_fingerprint == batch.mapping_fingerprint
    assert (
        replace(batch, mapping={"response": "/b"}).mapping_fingerprint != batch.mapping_fingerprint
    )
    assert replace(batch, adapter="jsonl/2").mapping_fingerprint != batch.mapping_fingerprint
    assert reordered.versions["model"] is None
    assert reordered.file_fingerprint == batch.file_fingerprint


def test_external_grade_rejects_invalid_unicode_even_without_a_jsonl_mapping() -> None:
    with pytest.raises(ValueError, match="Invalid external version"):
        ExternalGrade(True, None, "release\ud800")


def test_partial_evidence_distinguishes_unobserved_and_explicit_null() -> None:
    partial = Record(Location(1, "/0"), "aa", steps=(Step("bb"),))
    completed = replace(partial, input=None, reference=None, outcome=Outcome("response", None))
    assert partial.input is partial.reference is ABSENT
    assert partial.outcome is None
    assert completed.input is completed.reference is None
    assert completed.outcome is not None and completed.outcome.value is None


def test_anonymous_rows_and_explicit_outcomes() -> None:
    values: list[Json] = [None, "", [], {}, 0, False, "0"]
    rows = [
        Record(Location(n), input="q", outcome=Outcome("response", v), reference=None)
        for n, v in enumerate(values, 1)
    ]
    assert len(
        {fingerprint(r.outcome.value) for r in rows if r.outcome and r.outcome.value is not ABSENT}
    ) == len(values)
    assert all(r.execution_id is None and r.reference is None for r in rows)
    assert Outcome("missing").value is ABSENT
    assert Outcome("error", "timeout") != Outcome("response", "timeout")
    assert Outcome("response", [], truncated=True) != Outcome("response", [])
    assert canonical([0, False]) != canonical([False, 0])


def test_reject_ambiguous_outcomes_and_invalid_locations() -> None:
    with pytest.raises(ValueError):
        Outcome("response")
    with pytest.raises(ValueError):
        Outcome("missing", None)
    with pytest.raises(ValueError):
        Location(0)
    with pytest.raises(ValueError):
        Location(1, "invalid")


@pytest.mark.parametrize("pointer", ["", "/", "/item~1key/~0", "/~01/", "/0/~0/x"])
def test_valid_pointer_keeps_escaped_tokens(pointer: str) -> None:
    assert Location(1, pointer).pointer == pointer


def test_line_scope_requires_explicit_opt_in_and_preserves_legacy_replays() -> None:
    batch = Batch("app", "reader/1", mapping={"answer": "/response"})
    legacy = fingerprint([batch.adapter, batch.mapping])
    assert batch.mapping_fingerprint == legacy
    assert replace(batch, line_delimited=True).mapping_fingerprint != legacy
    with pytest.raises(ValueError, match="boolean"):
        replace(batch, line_delimited="false")
