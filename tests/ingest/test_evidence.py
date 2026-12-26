import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from faultbook.ingest import project as ingest_project
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.project import Item, Project
from faultbook.ingest.records import (
    ABSENT,
    Batch,
    Json,
    Location,
    Outcome,
    Part,
    Record,
    Step,
    canonical,
)

BATCH = Batch("app", "synthetic/1")
ROW = Record(Location(1), "run", "input", "q", Outcome("response", "a"))


def _read(project: Project, item: int = 1) -> Item:
    result = project.read(item)
    assert result is not None
    return result


def test_replay_does_not_read_again_and_mapping_is_rechecked(
    project: Project, source: Path
) -> None:
    assert project.import_file(BATCH, source, lambda _: [ROW]).new == 1
    renamed = source.rename(source.with_name("renamed"))
    replay = project.import_file(BATCH, renamed, lambda _: pytest.fail("reader called"))
    assert replay.replay and replay.unchanged == 1
    remap = replace(BATCH, mapping={"answer": "/other"})
    same = project.import_file(remap, renamed, lambda _: [ROW])
    assert not same.replay and same.unchanged == 1
    assert _read(project).revision == 1
    changed = replace(ROW, outcome=Outcome("response", "b"))
    conflict = project.import_file(
        replace(remap, adapter="synthetic/2"), renamed, lambda _: [changed]
    )
    assert conflict.conflicting == conflict.unresolved == 1
    assert project.development_ids() == (1,)
    assert len(list((project.directory / "raw").iterdir())) == 1
    answers = [f for f in _read(project).facts if f.field == ("outcome",)]
    assert {f.batches for f in answers} == {(1, 2), (3,)}


@pytest.mark.parametrize("reverse", [False, True])
def test_overlap_preserves_links_and_counts_once(
    project: Project, source: Path, reverse: bool
) -> None:
    first = (
        replace(ROW, location=Location(1, "/0"), steps=(Step("a", attributes={"n": 0}),)),
        replace(ROW, location=Location(1, "/1"), execution_id="shared"),
        replace(ROW, location=Location(2), execution_id="left"),
    )
    second = (
        Record(Location(1), "run", steps=(Step("a", parts=(Part("message", "text", "x"),)),)),
        Record(Location(2), "run", steps=(Step("b", parent_id="a", status="ok"),)),
        replace(ROW, location=Location(3), execution_id="shared"),
        replace(ROW, location=Location(4), execution_id="right"),
    )
    start, end = (second, first) if reverse else (first, second)
    initial = project.import_file(BATCH, source, lambda _: start)
    assert initial.new == 3
    before = _read(project)
    source.write_bytes(b"overlap")
    imported = project.import_file(BATCH, source, lambda _: end)
    assert (imported.new, imported.enriched, imported.unchanged, imported.conflicting) == (
        1,
        1,
        1,
        0,
    )
    assert len(project.development_ids()) == 4
    after = _read(project)
    assert after.revision > before.revision
    assert {
        (f.field, canonical(f.value)) for f in after.facts if f.first_batch <= before.revision
    } == {(f.field, canonical(f.value)) for f in before.facts}
    assert {f.field for f in after.facts if f.field[0] == "steps"} == {
        ("steps", "a"),
        ("steps", "a", "attributes", "n"),
        ("steps", "a", "parts", "message"),
        ("steps", "b"),
        ("steps", "b", "parent_id"),
        ("steps", "b", "status"),
    }
    assert all(f.batches == (1, 2) for f in _read(project, 2).facts)
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT count(*) FROM fragments").fetchone() == (7,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("reverse", [False, True])
def test_contradictory_tool_results_keep_both_originals_in_either_order(
    project: Project, source: Path, reverse: bool
) -> None:
    values: list[Json] = [False, 0]
    if reverse:
        values.reverse()
    for index, value in enumerate(values, 1):
        source.write_bytes(canonical(value).encode())
        row = replace(ROW, steps=(Step("s", outcome=Outcome("response", value)),))
        result = project.import_file(BATCH, source, lambda _, row=row: [row])
        if index == 2:
            assert result.conflicting == 1 and result.unresolved == 1
    item = _read(project)
    assert item.conflicting
    evidence = [f for f in item.facts if f.field == ("steps", "s", "outcome")]
    assert len(evidence) == 2
    for fact in evidence:
        (batch,) = fact.batches
        assert isinstance(fact.value, dict)
        assert fact.value["value"] is values[batch - 1]
    assert len(list((project.directory / "raw").iterdir())) == 2


def _error_row(outcome: Outcome, step: bool) -> Record:
    if step:
        return replace(ROW, steps=(Step("tool", outcome=outcome),))
    return replace(ROW, outcome=outcome)


@pytest.mark.parametrize("step", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("value", ["timeout", None, False, 0])
def test_partial_errors_are_compatible_and_keep_their_own_sources(
    project: Project, source: Path, step: bool, reverse: bool, value: Json
) -> None:
    bare = _error_row(Outcome("error"), step)
    detailed = _error_row(Outcome("error", value), step)
    first, second = (detailed, bare) if reverse else (bare, detailed)
    project.import_file(BATCH, source, lambda _: [first])
    source.write_bytes(b"second observation")
    result = project.import_file(BATCH, source, lambda _: [second])
    assert result.conflicting == result.unresolved == 0
    assert (result.enriched, result.unchanged) == ((0, 1) if reverse else (1, 0))
    item = _read(Project("sample", home=source.parent))
    assert not item.conflicting
    assert item.revision == 2
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        comparison = db.execute("SELECT effective_revision FROM item_state").fetchone()
        assert comparison == (1 if reverse else 2,)
    field = ("steps", "tool", "outcome") if step else ("outcome",)
    facts = {canonical(f.value): f.batches for f in item.facts if f.field == field}
    assert facts == {
        canonical({"state": "error", "truncated": False}): (2 if reverse else 1,),
        canonical({"state": "error", "truncated": False, "value": value}): (1 if reverse else 2,),
    }


@pytest.mark.parametrize("step", [False, True])
@pytest.mark.parametrize(
    "other", [Outcome("error", 0), Outcome("error", False, True), Outcome("response", False)]
)
def test_partial_error_cannot_hide_conflicts(
    project: Project, source: Path, step: bool, other: Outcome
) -> None:
    for index, value in enumerate([Outcome("error"), Outcome("error", False), other]):
        source.write_bytes(str(index).encode())
        row = _error_row(value, step)
        project.import_file(BATCH, source, lambda _, row=row: [row])
    assert _read(project).conflicting


def test_error_shaped_attributes_still_conflict(project: Project, source: Path) -> None:
    for index in range(2):
        source.write_bytes(str(index).encode())
        payload: dict[str, Json] = {"state": "error", "truncated": False}
        if index:
            payload["value"] = "timeout"
        row = replace(ROW, steps=(Step("s", attributes={"outcome": payload}),))
        project.import_file(BATCH, source, lambda _, row=row: [row])
    assert _read(project).conflicting


def test_round_trip_distinct_states_and_large_ids(project: Project, source: Path) -> None:
    values: list[Json] = [None, "", [], {}, 0, False]
    outcomes = [Outcome("response", x) for x in values] + [
        Outcome("error", "failed"),
        Outcome("missing"),
        Outcome("response", [], truncated=True),
    ]
    rows = [
        replace(ROW, location=Location(i), execution_id=2**80 + i, outcome=outcome)
        for i, outcome in enumerate(outcomes, 1)
    ]
    assert project.import_file(BATCH, source, lambda _: rows).new == len(outcomes)
    evidence: set[str] = set()
    for item_id in project.development_ids():
        item = _read(project, item_id)
        assert item.execution_id == 2**80 + item_id
        (answer,) = (f for f in item.facts if f.field == ("outcome",))
        evidence.add(canonical(answer.value))
    assert len(evidence) == len(outcomes)
    assert canonical({"state": "missing", "truncated": False}) in evidence
    assert canonical({"state": "response", "value": [], "truncated": True}) in evidence


def test_partial_fragments_and_anonymous_steps(project: Project, source: Path) -> None:
    rows = [
        Record(Location(1), "run", input=None),
        Record(
            Location(2),
            "run",
            outcome=Outcome("missing"),
            reference="expected",
            steps=(Step(None), Step(None)),
        ),
    ]
    assert project.import_file(BATCH, source, lambda _: rows).new == 1
    facts = _read(project).facts
    assert sum(f.field[0] == "steps" for f in facts) == 2
    assert any(f.field == ("input",) and f.value is None for f in facts)
    assert any(f.field == ("reference",) and f.value == "expected" for f in facts)


def test_unidentified_steps_are_flagged_even_with_stable_item_ids(
    project: Project, source: Path
) -> None:
    row = replace(ROW, steps=(Step(None), Step(None)))
    report = project.import_file(BATCH, source, lambda _: [row])
    assert report.unresolved == 1
    assert _read(project).provisional


@pytest.mark.parametrize("unit", ["x", "水\0"])
def test_display_checks_the_budget_before_decoding_an_oversized_source(
    project: Project, source: Path, monkeypatch: pytest.MonkeyPatch, unit: str
) -> None:
    limit = 4096
    monkeypatch.setattr(ingest_project, "_VIEW_MAX_BYTES", limit)
    batch = replace(BATCH, source=unit * (limit // len(unit.encode()) + 1))
    project.import_file(batch, source, lambda _: [ROW])

    def decode(value: bytes) -> str:
        assert len(value) <= limit
        return value.decode()

    with project.ui_database.read_connection() as db:
        db.text_factory = decode
        with pytest.raises(DetailUnavailable):
            ingest_project.read_development_item(db, 1, bounded=True)


def test_repeated_values_link_once_to_each_contributing_fragment(
    project: Project, source: Path
) -> None:
    first = Step("one", name="lookup")
    second = Step("two", name="read")
    rows = [
        replace(ROW, location=Location(1), steps=(first, first)),
        replace(ROW, location=Location(2), steps=(second, first)),
        replace(ROW, location=Location(3), steps=(second,)),
    ]
    assert project.import_file(BATCH, source, lambda _: rows).new == 1
    with project.ui_database.read_connection() as db:
        links = db.execute(
            """SELECT f.line, t.value FROM fragments f
               JOIN contributions c ON c.fragment_id = f.id
               JOIN facts t ON t.id = c.fact_id
               WHERE t.field LIKE '["steps",%,"name"]' ORDER BY f.line, t.value"""
        ).fetchall()
    assert links == [(1, '"lookup"'), (2, '"lookup"'), (2, '"read"'), (3, '"read"')]


def test_fragments_can_share_a_line_and_enrich_a_step_later(project: Project, source: Path) -> None:
    def read() -> Iterator[Record]:
        yield Record(
            Location(1, "/0"),
            "aa",
            "q",
            {"context": [0, False]},
            conversation_id="session",
            steps=(Step("bb", name="call", start_ns=0),),
        )
        yield Record(Location(1, "/1"), "cc", steps=(Step(None, status="error"),))
        yield Record(
            Location(2),
            "aa",
            steps=(
                Step(
                    "bb",
                    attributes={"raw": "1"},
                    parts=(Part("args", "tool_call", {"n": 1}),),
                    outcome=Outcome("response", []),
                ),
            ),
        )

    fragments = read()
    first = next(fragments)
    assert first.outcome is None and first.reference is ABSENT
    other = next(fragments)
    assert other.location != first.location and other.steps[0].step_id is None
    last = next(fragments)
    assert last.execution_id == first.execution_id != other.execution_id
    assert last.steps[0].step_id == first.steps[0].step_id
    assert last.input is ABSENT and last.steps[0].parts[0].value == {"n": 1}
    assert project.import_file(BATCH, source, lambda _: read()).new == 2
    stored = _read(project)
    assert stored.execution_id == "aa" and not stored.conflicting
    fields = {tuple(str(k) for k in f.field): f.value for f in stored.facts}
    assert fields["steps", "bb", "start_ns"] == 0
    assert fields["steps", "bb", "parts", "args"] == {
        "kind": "tool_call",
        "value": {"n": 1},
        "truncated": False,
    }
    assert fields["steps", "bb", "outcome"] == {
        "state": "response",
        "value": [],
        "truncated": False,
    }
    assert _read(project, 2).execution_id == "cc"


def test_resolve_conflict_preserves_sources_and_reopens_on_new_evidence(
    project: Project, source: Path
) -> None:
    for value in (False, 0):
        source.write_text(str(value))
        row = replace(ROW, outcome=Outcome("response", value))
        project.import_file(BATCH, source, lambda _, row=row: [row])
    item = _read(project)
    selected = next(f for f in item.facts if f.field == ("outcome",) and f.first_batch == 1)
    with pytest.raises(ValueError):
        project.resolve(item.id, item.revision, selected, " ")
    with pytest.raises(ValueError):
        project.resolve(item.id, item.revision, replace(selected, value="wrong"), "unseen")
    project.resolve(item.id, item.revision, selected, "validated against source")
    with pytest.raises(ValueError):
        project.resolve(item.id, item.revision, selected, "duplicate")
    reopened = Project("sample", home=source.parent)
    decided = _read(reopened)
    assert not decided.conflicting and decided.facts == item.facts
    assert decided.resolutions == ((selected, "validated against source"),)
    assert decided.resolutions[0][0].value == {
        "state": "response",
        "value": False,
        "truncated": False,
    }
    replay = reopened.import_file(BATCH, source, lambda _: pytest.fail("reader called"))
    assert replay.unchanged == 1 and replay.unresolved == 0
    source.write_text("third")
    assert reopened.import_file(BATCH, source, lambda _: [ROW]).conflicting == 1
    assert not _read(reopened).resolutions
    with pytest.raises(ValueError):
        reopened.resolve(item.id, item.revision, selected, "stale")
    reopened.reserve(item.id, "audit", "restricted")
    with pytest.raises(LookupError):
        reopened.resolve(item.id, 3, selected, "blocked")
    assert reopened.read(item.id) is None
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT reason FROM resolutions").fetchall() == [
            ("validated against source",)
        ]


def test_unrelated_metadata_keeps_decision_and_distinguishes_exposures(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    source.write_text("second")
    other = replace(ROW, outcome=Outcome("response", "b"))
    project.import_file(BATCH, source, lambda _: [other])
    item = _read(project)
    choice = next(f for f in item.facts if f.field == ("outcome",) and f.first_batch == 1)
    project.resolve(item.id, item.revision, choice, "checked original")
    assert not _read(project).conflicting
    source.write_text("third")
    report = project.import_file(BATCH, source, lambda _: [replace(ROW, metadata={"extra": 0})])
    assert report.enriched == 1 and not report.conflicting
    current = _read(project)
    assert not current.conflicting and current.resolutions[0][1] == "checked original"
    history = project.exposures(1)
    assert history[0].revision == history[1].revision == 2
    assert history[0].decisions == () and history[1].decisions
    source.write_text("fourth")
    project.import_file(BATCH, source, lambda _: [replace(ROW, outcome=Outcome("response", "c"))])
    changed = _read(project)
    assert changed.conflicting and not changed.resolutions
    assert changed.resolution_history[0].reason == "checked original"
    assert changed.resolution_history[0].revision == 2
    project.reserve(1, "test", "hidden")
    with pytest.raises(LookupError):
        project.exposures(1)
