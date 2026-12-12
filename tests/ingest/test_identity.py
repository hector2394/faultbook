import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from faultbook.ingest.matches import Decision
from faultbook.ingest.project import Item, Project
from faultbook.ingest.records import Batch, Json, Location, Outcome, Record

BATCH = Batch("app", "synthetic/1", selection={"method": "challenge"})
ROW = Record(
    Location(1), "run", "id", {"text": "q", "context": [0, False]}, Outcome("response", "a")
)


def _items(project: Project) -> list[Item]:
    items: list[Item] = []
    for key in project.development_ids():
        item = project.read(key)
        assert item is not None
        items.append(item)
    return items


def test_source_scope_and_reruns_keep_separate_evidence(project: Project, source: Path) -> None:
    rerun = replace(ROW, location=Location(2), execution_id="again", metadata={"model": "new"})
    project.import_file(BATCH, source, lambda _: [ROW, rerun])
    other = project.import_file(replace(BATCH, source="other"), source, lambda _: [ROW])
    assert other.new == 1
    items = _items(project)
    assert [(i.source, i.execution_id) for i in items] == [
        ("app", "run"),
        ("app", "again"),
        ("other", "run"),
    ]
    assert len({i.group_id for i in items}) == 1
    assert all(not (i.ambiguous or i.provisional or i.conflicting) for i in items)
    assert [i.execution_id for i in items if any(f.field[0] == "metadata" for f in i.facts)] == [
        "again"
    ]


def test_provisional_groups_compare_all_context_and_types(project: Project, source: Path) -> None:
    inputs: list[Json] = [
        {"text": "q", "context": [0, False]},
        {"context": [0, False], "text": "q"},
        {"text": "q", "context": [False, 0]},
        {"text": "q", "context": [0, 0]},
        {"text": "q ", "context": [0, False]},
        {"text": "q"},
        "q",
        ["q"],
    ]
    rows = [
        replace(ROW, location=Location(i), input_id=None, input=value, execution_id=i)
        for i, value in enumerate(inputs, 1)
    ]
    report = project.import_file(BATCH, source, lambda _: rows)
    assert report.unresolved == len(inputs)
    items = _items(project)
    assert items[0].group_id == items[1].group_id
    assert len({item.group_id for item in items}) == len(inputs) - 1
    assert all(item.provisional for item in items)


def test_anonymous_duplicates_and_reordered_export_remain_separate(
    project: Project, source: Path
) -> None:
    anonymous = replace(ROW, execution_id=None, input_id=None)
    rows = [
        anonymous,
        replace(anonymous, location=Location(2)),
        replace(anonymous, location=Location(3), input="different"),
    ]
    report = project.import_file(BATCH, source, lambda _: rows)
    assert report.new == report.unresolved == 3
    assert not any(i.ambiguous for i in _items(project))
    assert project.import_file(replace(BATCH, mapping="new"), source, lambda _: rows).unchanged == 3
    assert not any(i.ambiguous for i in _items(project))
    source.write_bytes(b"reversed")
    reverse = [replace(row, location=Location(i)) for i, row in enumerate(reversed(rows), 1)]
    report = project.import_file(BATCH, source, lambda _: reverse)
    assert report.unresolved == 3
    assert report.new == report.unchanged == report.enriched == report.conflicting == 0
    items = _items(project)
    assert len(items) == 6 and all(item.ambiguous for item in items)
    assert items[0].group_id == items[-1].group_id != items[2].group_id
    assert all(i.execution_id is None and i.provisional for i in items)


@pytest.mark.parametrize("input_id", [None, "id"])
def test_possible_anonymous_replay_keeps_evidence_without_counting_a_run(
    project: Project, source: Path, input_id: str | None
) -> None:
    anonymous = replace(ROW, execution_id=None, input_id=input_id)
    batch = replace(BATCH, line_delimited=True)
    assert project.import_file(batch, source, lambda _: [anonymous]).new == 1
    source.write_bytes(b"overlapping file")
    distinct = replace(ROW, location=Location(2), input_id="other", input="different")
    result = project.import_file(batch, source, lambda _: [anonymous, distinct])
    assert result.new == result.unresolved == 1
    assert result.unchanged == result.enriched == result.conflicting == result.restricted == 0
    first, possible, other = _items(project)
    assert first.ambiguous and possible.ambiguous and not other.ambiguous
    assert first.id != possible.id and first.group_id == possible.group_id
    assert {fact.batches for fact in first.facts} == {(1,)}
    assert {fact.batches for fact in possible.facts} == {(2,)}
    replay = project.import_file(batch, source, lambda _: pytest.fail("reader called"))
    assert replay.replay and replay.new == 0 and replay.unchanged == 2
    assert replay.unresolved == 1


@pytest.mark.parametrize("reverse", [False, True])
def test_ambiguous_input_ids_in_one_file_still_count_both_anonymous_rows(
    project: Project, source: Path, reverse: bool
) -> None:
    batch = replace(BATCH, line_delimited=True)
    keys = ("two", "one") if reverse else ("one", "two")
    rows = [
        replace(ROW, location=Location(i), execution_id=None, input_id=key)
        for i, key in enumerate(keys, 1)
    ]
    first = project.import_file(batch, source, lambda _: rows)
    assert first.new == first.unresolved == 2
    left, right = _items(project)
    assert left.id != right.id and left.group_id == right.group_id
    assert left.ambiguous and right.ambiguous
    remap = project.import_file(replace(batch, mapping="other"), source, lambda _: rows)
    assert remap.new == 0 and remap.unchanged == remap.unresolved == 2
    source.write_bytes(b"second file")
    overlap = project.import_file(batch, source, lambda _: rows)
    assert overlap.new == 0 and overlap.unresolved == 2
    assert len(project.development_ids()) == 4


@pytest.mark.parametrize("line_delimited", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("new_input", [False, True])
def test_remapping_an_anonymous_fragment_does_not_count_another_execution(
    project: Project, source: Path, line_delimited: bool, reverse: bool, new_input: bool
) -> None:
    batch = replace(BATCH, line_delimited=line_delimited)
    first = replace(ROW, location=Location(1, "/entry"), execution_id=None)
    moved = replace(first, location=Location(1, "/entry/answer"))
    if new_input:
        moved = replace(moved, input_id=None, input="mapped differently")
    if reverse:
        first, moved = moved, first
    assert project.import_file(batch, source, lambda _: [first]).new == 1
    remap = replace(batch, mapping="changed")
    result = project.import_file(remap, source, lambda _: [moved])
    assert result.new == 0 and result.unresolved == 1
    assert result.unchanged == result.enriched == result.conflicting == 0
    older, newer = _items(project)
    assert older.ambiguous and newer.ambiguous and older.id != newer.id
    assert {fact.batches for fact in older.facts} == {(1,)}
    assert {fact.batches for fact in newer.facts} == {(2,)}
    replay = project.import_file(remap, source, lambda _: pytest.fail("reader called"))
    assert replay.replay and replay.unchanged == 1 and replay.new == 0


def test_independent_new_lines_still_count_on_remap(project: Project, source: Path) -> None:
    batch = replace(BATCH, line_delimited=True)
    original = replace(ROW, execution_id=None)
    project.import_file(batch, source, lambda _: [original])
    moved = replace(original, location=Location(1, "/answer"))
    fresh = replace(original, location=Location(2), input_id="other", input="different")
    other = replace(fresh, location=Location(3), input_id="third")
    result = project.import_file(
        replace(batch, mapping="more"), source, lambda _: [moved, fresh, other]
    )
    assert result.new == 2 and result.unresolved == 3


def test_remap_can_reveal_a_new_independent_line_with_the_same_input(
    project: Project, source: Path
) -> None:
    batch = replace(BATCH, line_delimited=True)
    original = replace(ROW, execution_id=None)
    extra = replace(original, location=Location(2), input_id="different")
    project.import_file(batch, source, lambda _: [original])
    result = project.import_file(replace(batch, mapping="two"), source, lambda _: [original, extra])
    assert result.new == result.unchanged == 1
    assert result.unresolved == 2
    assert all(item.ambiguous for item in _items(project))


def test_only_cross_file_matches_are_pending_in_a_mixed_anonymous_batch(
    project: Project, source: Path
) -> None:
    known = replace(ROW, execution_id=None)
    project.import_file(BATCH, source, lambda _: [known])
    source.write_bytes(b"mixed file")
    fresh = replace(known, location=Location(2), input_id="different", input="first value")
    conflict = replace(fresh, location=Location(3), input="second value")
    result = project.import_file(BATCH, source, lambda _: [known, fresh, conflict])
    assert result.new == 2 and result.unresolved == 3
    assert len(project.development_ids()) == 4
    assert all(item.ambiguous for item in _items(project))


def test_identified_rerun_still_counts_in_group_with_anonymous_match(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    source.write_bytes(b"overlap and rerun")
    anonymous = replace(ROW, execution_id=None)
    rerun = replace(ROW, location=Location(2), execution_id="again")
    result = project.import_file(BATCH, source, lambda _: [anonymous, rerun])
    assert result.new == 1 and result.unresolved == 2
    assert [item.execution_id for item in _items(project)] == ["run", None, "again"]


@pytest.mark.parametrize("reverse", [False, True])
def test_conflicting_input_ids_or_content_are_never_resolved_by_arrival_order(
    project: Project, source: Path, reverse: bool
) -> None:
    rows = [ROW, replace(ROW, input_id="other", input="changed")]
    if reverse:
        rows.reverse()
    for i, row in enumerate(rows):
        source.write_bytes(str(i).encode())
        project.import_file(BATCH, source, lambda _, row=row: [row])
    (item,) = _items(project)
    assert item.ambiguous and item.conflicting
    ids = [f.value for f in item.facts if f.field == ("input_id",)]
    assert len(ids) == 2 and "id" in ids and "other" in ids
    project.reserve(item.id, "test", "holdout")
    source.write_bytes(b"matches conflicting content")
    match = replace(ROW, execution_id="another", input_id=None, input="changed")
    assert project.import_file(BATCH, source, lambda _: [match]).restricted == 1
    assert project.development_ids() == ()


@pytest.mark.parametrize("reverse", [False, True])
def test_late_link_applies_strictest_split_and_retires_development_exposure(
    project: Project, source: Path, reverse: bool
) -> None:
    reserved = replace(BATCH, source="other", split="audit", selection={"method": "random"})
    hidden = replace(ROW, execution_id="private-id", input_id="private-key", input="protected")
    pair = [(BATCH, ROW), (reserved, hidden)]
    if reverse:
        pair.reverse()
    for batch, row in pair:
        project.import_file(batch, source, lambda _, row=row: [row])
    (visible,) = _items(project)
    assert visible.execution_id == "run"
    bridge = replace(ROW, input_id="private-key", execution_id="third")
    source.write_bytes(b"bridge")
    summary = project.import_file(replace(BATCH, split="test"), source, lambda _: [bridge])
    assert summary.restricted == 1 and summary.unresolved == 0
    assert "private" not in repr(summary)
    reopened = Project("sample", home=source.parent)
    assert reopened.development_ids() == ()
    assert all(reopened.read(i) is None for i in (1, 2, 3, 99))
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT split, exposed, retired FROM input_groups").fetchall() == [
            ("audit", 1, 1)
        ]
        assert db.execute("SELECT ambiguous FROM input_groups").fetchall() == [(1,)]
        events = db.execute("SELECT kind, detail FROM group_events").fetchall()
        assert ("selection", '{"method":"random"}') in events
        assert ("selection", '{"method":"challenge"}') in events
        assert sum(kind == "exposure" for kind, _ in events) == 1
        assert ("retirement", "development exposure") in events


def test_replay_can_strengthen_but_cannot_relax_a_reservation(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    restricted = project.import_file(replace(BATCH, split="test"), source, lambda _: [])
    assert restricted.replay and restricted.restricted == 1
    again = project.import_file(BATCH, source, lambda _: [])
    assert again.restricted == 1 and project.read(1) is None
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT exposed, retired FROM input_groups").fetchone() == (0, 0)


def test_changed_mapping_cannot_expose_an_unrecognized_row(project: Project, source: Path) -> None:
    project.import_file(replace(BATCH, split="test"), source, lambda _: [ROW])
    remapped = replace(ROW, execution_id="changed", input_id="changed", input="new")
    report = project.import_file(replace(BATCH, mapping="changed"), source, lambda _: [remapped])
    assert report.restricted == 1 and report.unresolved == 0
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT ambiguous FROM item_state").fetchall() == [(1,), (1,)]
    assert project.development_ids() == ()


def test_retirement_survives_reopen_and_rerun(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    project.retire(1, "influenced development")
    source.write_bytes(b"rerun")
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id="new")])
    items = _items(Project("sample", home=source.parent))
    assert len(items) == 2 and all(i.retired for i in items)


@pytest.mark.parametrize("before,after", [(None, "run"), ("run", None), ("run", "changed")])
def test_same_row_remapped_id_needs_confirmation(
    project: Project, source: Path, before: str | None, after: str | None
) -> None:
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id=before)])
    summary = project.import_file(
        replace(BATCH, mapping="new"), source, lambda _: [replace(ROW, execution_id=after)]
    )
    assert (summary.new, summary.unresolved) == (0, 1)
    assert [item.execution_id for item in _items(project)] == [before, after]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("decision", ["replay", "separate"])
def test_mixed_id_matches_need_confirmation_in_both_orders(
    project: Project, source: Path, reverse: bool, decision: Decision
) -> None:
    rows = [ROW, replace(ROW, execution_id=None)]
    if reverse:
        rows.reverse()
    first, second = rows
    project.import_file(BATCH, source, lambda _: [first])
    source.write_bytes(b"second export")
    report = project.import_file(BATCH, source, lambda _: [second])
    assert (report.new, report.unresolved) == (0, 1)
    left, right = _items(project)
    assert left.ambiguous and right.ambiguous
    with pytest.raises(ValueError):
        project.confirm_match(left, right, decision, " ")
    project.confirm_match(left, right, decision, "reviewed original")
    reopened = Project("sample", home=source.parent)
    a, b = _items(reopened)
    assert not a.ambiguous and not b.ambiguous
    assert a.facts == left.facts and b.facts == right.facts
    assert a.matches[0].reason == "reviewed original" and a.matches == b.matches
    assert a.matches[0].decision == decision
    assert reopened.execution_groups() == (((1, 2),) if decision == "replay" else ((1,), (2,)))
    with pytest.raises(ValueError):
        reopened.confirm_match(right, left, decision, "duplicate")
    reopened.reserve(a.id, "audit", "restricted")
    assert reopened.execution_groups() == ()
    with pytest.raises(LookupError):
        reopened.confirm_match(left, right, decision, "restricted")


def test_match_rejects_unrelated_or_stale_observations(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    source.write_bytes(b"next export")
    other = replace(ROW, location=Location(2), input_id="other", input="other", execution_id="x")
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id=None), other])
    first, second, unrelated = _items(project)
    with pytest.raises(ValueError):
        project.confirm_match(first, unrelated, "separate", "unrelated")
    source.write_bytes(b"new observation")
    project.import_file(BATCH, source, lambda _: [replace(ROW, reference="changed")])
    with pytest.raises(ValueError):
        project.confirm_match(first, second, "replay", "old versions")


def test_anonymous_matches_do_not_cross_sources(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id=None)])
    source.write_bytes(b"other system")
    report = project.import_file(replace(BATCH, source="another"), source, lambda _: [ROW])
    assert report.new == 1 and not report.unresolved
    assert project.execution_groups() == ((1,), (2,))
    a, b = _items(project)
    with pytest.raises(ValueError):
        project.confirm_match(a, b, "replay", "different source")
    project.reserve(a.id, "test", "same input")
    assert project.development_ids() == ()


def test_confirmed_replay_does_not_hide_a_distinct_identified_rerun(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id=None)])
    source.write_bytes(b"known")
    project.import_file(BATCH, source, lambda _: [ROW])
    a, b = _items(project)
    project.confirm_match(a, b, "replay", "same run")
    source.write_bytes(b"rerun")
    result = project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id="again")])
    assert result.new == 1 and not result.unresolved
    assert project.execution_groups() == ((1, 2), (3,))


def test_contradictory_matches_roll_back_with_all_observations_intact(
    project: Project, source: Path
) -> None:
    for n in range(3):
        source.write_text(str(n))
        project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id=None)])
    a, b, c = _items(project)
    project.confirm_match(a, b, "replay", "same")
    project.confirm_match(b, c, "separate", "different")
    with pytest.raises(ValueError, match="Contradictory"):
        project.confirm_match(c, a, "replay", "wrong")
    project.confirm_match(a, c, "separate", "different")
    assert project.execution_groups() == ((1, 2), (3,))
    assert len(_items(project)) == 3


def test_third_source_cannot_confirm_or_inherit_another_sources_match(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id=None)])
    source.write_bytes(b"known")
    project.import_file(BATCH, source, lambda _: [ROW])
    report = project.import_file(replace(BATCH, source="other"), source, lambda _: [ROW])
    assert report.new == 1 and report.unresolved == 0
    a, b, independent = _items(project)
    assert a.ambiguous and b.ambiguous and not independent.ambiguous
    project.confirm_match(a, b, "replay", "same")
    assert project.execution_groups() == ((1, 2), (3,))


def test_confirmed_identity_is_consistent_across_three_records(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    source.write_bytes(b"anonymous")
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id=None)])
    source.write_bytes(b"distinct")
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id="again")])
    a, b, c = _items(project)
    project.confirm_match(a, b, "replay", "same")
    with pytest.raises(ValueError):
        project.confirm_match(b, c, "replay", "cannot join distinct known runs")
    assert project.execution_groups() == ((1, 2), (3,))


def test_replay_chain_keeps_two_known_executions_distinct(project: Project, source: Path) -> None:
    for n, key in enumerate([None, None, "first", "second"]):
        source.write_text(str(n))
        row = replace(ROW, execution_id=key)
        project.import_file(BATCH, source, lambda _, row=row: [row])
    a, b, first, second = _items(project)
    project.confirm_match(a, b, "replay", "same")
    project.confirm_match(a, first, "replay", "identified")
    with pytest.raises(ValueError):
        project.confirm_match(b, second, "replay", "would join two known executions")
    assert project.execution_groups() == ((1, 2, 3), (4,))


def test_match_history_remains_inspectable_across_metadata_and_reassessment(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id=None)])
    source.write_text("identified")
    project.import_file(BATCH, source, lambda _: [ROW])
    first, second = _items(project)
    project.confirm_match(first, second, "replay", "compared original")
    source.write_text("metadata")
    project.import_file(BATCH, source, lambda _: [replace(ROW, metadata={"extra": True})])
    assert project.execution_groups() == ((1, 2),)
    source.write_text("change")
    project.import_file(BATCH, source, lambda _: [replace(ROW, reference="changed")])
    assert not project.execution_groups()
    current = _items(project)[1]
    assert not current.matches
    assert current.match_history[0].reason == "compared original"
    history = project.exposures(second.id)
    assert not history[0].matches and history[1].matches == (current.match_history[0].id,)


def test_one_file_cannot_be_collapsed_even_through_a_replay(project: Project, source: Path) -> None:
    anonymous = replace(ROW, execution_id=None)
    batch = replace(BATCH, line_delimited=True)
    project.import_file(
        batch, source, lambda _: [anonymous, replace(anonymous, location=Location(2))]
    )
    source.write_text("overlap")
    project.import_file(batch, source, lambda _: [anonymous])
    first, second, overlap = _items(project)
    with pytest.raises(ValueError):
        project.confirm_match(first, second, "replay", "same input")
    project.confirm_match(first, overlap, "replay", "verified export")
    with pytest.raises(ValueError):
        project.confirm_match(second, overlap, "replay", "indirect collapse")
    project.confirm_match(second, overlap, "separate", "different row")
    assert project.execution_groups() == ((1, 3), (2,))


def test_reviewed_input_reopens_only_for_new_disagreement(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    source.write_text("correction")
    project.import_file(BATCH, source, lambda _: [replace(ROW, input="correct")])
    (item,) = _items(project)
    choice = next(f for f in item.facts if f.value == "correct")
    project.resolve(item.id, item.revision, choice, "checked original")
    reopened = Project("sample", home=source.parent)
    assert reopened.execution_groups() == ((1,),)
    (reviewed,) = _items(reopened)
    assert not reviewed.ambiguous and not reviewed.conflicting
    assert reviewed.facts == item.facts
    source.write_text("third")
    reopened.import_file(BATCH, source, lambda _: [replace(ROW, input="third")])
    assert _items(reopened)[0].ambiguous and not reopened.execution_groups()


def test_remap_withdraws_replay_without_blocking_another_review(
    project: Project, source: Path
) -> None:
    batch = replace(BATCH, line_delimited=True)
    first = replace(ROW, execution_id=None)
    second = replace(ROW, location=Location(2))
    source.write_text("A")
    project.import_file(batch, source, lambda _: [first])
    source.write_text("B")
    project.import_file(batch, source, lambda _: [second])
    left, right = _items(project)
    project.confirm_match(left, right, "replay", "original")
    assert project.execution_groups() == ((1, 2),)
    source.write_text("A")
    project.import_file(replace(batch, mapping="expanded"), source, lambda _: [first, second])
    other = replace(first, input_id="other", input="different")
    for name in ("C", "D"):
        source.write_text(name)
        project.import_file(batch, source, lambda _: [other])
    left, right, third, fourth = _items(project)
    project.confirm_match(third, fourth, "separate", "independent")
    assert not left.matches and not right.matches
    assert left.match_history[0].reason == "original"
    assert project.execution_groups() == ((1,), (2,), (3,), (4,))


def test_review_different_runs_with_one_input_id(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    source.write_text("second export")
    project.import_file(
        BATCH, source, lambda _: [replace(ROW, execution_id="again", input="correct")]
    )
    pair = tuple(_items(project))
    assert not project.execution_groups()
    chosen = next(f for f in pair[1].facts if f.field == ("input",))
    with pytest.raises(ValueError):
        project.resolve_input(pair[:1], chosen, "missing run")
    project.resolve_input(pair, chosen, "original verified")
    reopened = Project("sample", home=source.parent)
    assert reopened.execution_groups() == ((1,), (2,))
    for before, after in zip(pair, _items(reopened), strict=True):
        assert not after.ambiguous and after.facts == before.facts
        assert after.input_history[-1].value == "correct"
        assert after.input_history[-1].current
        assert reopened.exposures(before.id)[-1].input_review == after.input_history[-1].id
    source.write_text("another value")
    reopened.import_file(
        BATCH, source, lambda _: [replace(ROW, execution_id="third", input="third")]
    )
    assert not reopened.execution_groups()
    assert not _items(reopened)[0].input_history[-1].current
    with pytest.raises(ValueError):
        reopened.resolve_input(pair, chosen, "stale")
    reopened.reserve(1, "audit", "locked")
    with pytest.raises(LookupError):
        reopened.resolve_input(pair, chosen, "reserved")
    assert reopened.development_ids() == ()


def test_input_choice_does_not_detach_rejected_value_from_reservations(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    source.write_text("changed")
    project.import_file(
        BATCH, source, lambda _: [replace(ROW, execution_id="other", input="changed")]
    )
    pair = tuple(_items(project))
    chosen = next(f for f in pair[0].facts if f.field == ("input",))
    with pytest.raises(ValueError):
        project.resolve_input(pair, replace(chosen, value="invented"), "invalid")
    project.resolve_input(pair, chosen, "verified")
    source.write_text("more")
    project.import_file(BATCH, source, lambda _: [replace(ROW, metadata={"version": "next"})])
    assert project.execution_groups() == ((1,), (2,))
    project.reserve(1, "test", "locked")
    source.write_text("formerly rejected input")
    report = project.import_file(
        BATCH, source, lambda _: [replace(ROW, input_id=None, input="changed", execution_id="new")]
    )
    assert report.restricted == 1 and not project.development_ids()


def test_intervening_resolution_requires_fresh_group_review(project: Project, source: Path) -> None:
    for key, value in (("A", "x"), ("B", "y"), ("B", "z")):
        source.write_text(value)
        row = replace(ROW, execution_id=key, input=value)
        project.import_file(BATCH, source, lambda _, row=row: [row])
    first, second = _items(project)
    chosen = next(f for f in first.facts if f.field == ("input",))
    other = next(f for f in second.facts if f.value == "y")
    project.resolve(second.id, second.revision, other, "individual")
    history = project.exposures(second.id)
    with pytest.raises(ValueError, match="changed"):
        project.resolve_input((first, second), chosen, "stale")
    assert project.exposures(second.id) == history
    assert project.execution_groups() == ()
    fresh = tuple(_items(project))
    assert not fresh[1].input_history
    assert fresh[1].revision == second.revision
    project.resolve_input(fresh, chosen, "verified")
    assert project.execution_groups() == ((1,), (2,))
    assert _items(project)[1].input_history[-1].reason == "verified"


def test_intervening_match_requires_fresh_group_review(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    source.write_text("second")
    project.import_file(BATCH, source, lambda _: [replace(ROW, execution_id=None, input="changed")])
    first, second = _items(project)
    chosen = next(f for f in first.facts if f.field == ("input",))
    project.confirm_match(first, second, "separate", "distinct runs")
    with pytest.raises(ValueError, match="changed"):
        project.resolve_input((first, second), chosen, "stale")
    assert project.execution_groups() == ()
    project.resolve_input(tuple(_items(project)), chosen, "reviewed")
    assert project.execution_groups() == ((1,), (2,))
