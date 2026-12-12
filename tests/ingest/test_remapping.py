import sqlite3
from contextlib import closing
from dataclasses import replace
from importlib.resources import files
from pathlib import Path

import pytest

from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Record

BATCH = Batch("app", "reader/1", mapping="original")
ROW = Record(Location(1, "/one"), "first", "id", "q", Outcome("response", "a"))
SIBLING = Record(Location(1, "/two"), "second", "id2", "q2", Outcome("response", "b"))
CHANGED = Record(Location(1, "/one/value"), input="other", outcome=Outcome("response", "a"))


@pytest.mark.parametrize("reverse", [False, True])
def test_new_pointer_cannot_bypass_a_reservation(
    project: Project, source: Path, reverse: bool
) -> None:
    imports = [
        (replace(BATCH, split="test"), ROW),
        (replace(BATCH, mapping="changed"), CHANGED),
    ]
    if reverse:
        imports.reverse()
    report = None
    for batch, row in imports:
        report = project.import_file(batch, source, lambda _, row=row: [row])
        if reverse and batch.split == "development":
            assert project.read(1) is not None
    assert report is not None and report.restricted == 1 and report.unresolved == 0
    assert project.development_ids() == ()
    assert project.read(1) is None and project.read(2) is None
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT ambiguous FROM item_state").fetchall() == [(1,), (1,)]
        assert db.execute("SELECT DISTINCT retired FROM item_state").fetchall() == [(int(reverse),)]


def test_several_fragments_keep_distinct_groups_with_an_uncertain_remap(
    project: Project, source: Path
) -> None:
    other_line = replace(
        SIBLING, location=Location(2), execution_id="third", input_id="3", input="z"
    )
    project.import_file(BATCH, source, lambda _: [ROW, SIBLING, other_line])
    project.reserve(1, "audit", "held back")
    remap = replace(BATCH, mapping="new")
    report = project.import_file(remap, source, lambda _: [CHANGED, SIBLING, other_line])
    assert report.restricted == 1
    assert project.read(4) is None
    assert project.development_ids() == (2, 3)
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT count(DISTINCT group_id) FROM items").fetchone() == (4,)


def test_late_reservation_applies_across_changed_paths(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    project.import_file(replace(BATCH, mapping="new"), source, lambda _: [CHANGED])
    project.reserve(2, "test", "possible match")
    assert project.development_ids() == ()


def test_replay_preserves_changed_provenance_without_reclassifying_original(
    project: Project, source: Path
) -> None:
    original = replace(BATCH, selection="challenge", origin="unknown")
    project.import_file(original, source, lambda _: [ROW])
    changed = replace(
        original, selection="random", origin="synthetic", versions={"model": "v2"}, split="test"
    )
    for _ in range(2):
        report = project.import_file(changed, source, lambda _: pytest.fail("reader called"))
        assert report.replay and report.restricted == 1 and report.unchanged == 0
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT origin,selection FROM batches").fetchall() == [
            ("unknown", '"challenge"')
        ]
        assert db.execute(
            "SELECT detail FROM group_events WHERE kind='selection' ORDER BY id"
        ).fetchall() == [('"challenge"',), ('"random"',)]
        assert db.execute(
            "SELECT origin,versions,selection,split FROM batch_history ORDER BY id"
        ).fetchall() == [
            ("unknown", "{}", '"challenge"', "development"),
            ("synthetic", '{"model":"v2"}', '"random"', "test"),
        ]
        assert db.execute("SELECT count(*) FROM fragments").fetchone() == (1,)
        assert db.execute("SELECT revision,conflicting FROM item_state").fetchall() == [(1, 0)]


def test_merged_group_id_never_points_to_a_new_input(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [ROW, SIBLING])
    before = project.read(2)
    assert before is not None
    source.write_bytes(b"bridge")
    bridge = replace(ROW, execution_id="bridge", input=SIBLING.input)
    project.import_file(BATCH, source, lambda _: [bridge])
    source.write_bytes(b"unrelated")
    reopened = Project("sample", home=source.parent)
    unrelated = replace(ROW, execution_id="another", input="zz", input_id="zz")
    reopened.import_file(BATCH, source, lambda _: [unrelated])
    linked, new = reopened.read(2), reopened.read(4)
    assert linked is not None and new is not None
    assert new.group_id not in (before.group_id, linked.group_id)


def test_swapped_execution_keys_cannot_expose_another_fragment(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [ROW, SIBLING])
    project.reserve(1, "test", "holdout")
    swapped = [
        replace(SIBLING, location=ROW.location, outcome=Outcome("response", "private")),
        replace(ROW, location=SIBLING.location),
    ]
    report = project.import_file(replace(BATCH, mapping="swapped"), source, lambda _: swapped)
    assert report.restricted == 2
    assert project.read(2) is None


@pytest.mark.parametrize("line", [1, 2])
def test_upgrading_a_v2_remap_protects_prior_exposure(tmp_path: Path, line: int) -> None:
    directory = tmp_path / "prior"
    directory.mkdir(mode=0o700)
    database = directory / "faultbook.db"
    database.touch(mode=0o600)
    migrations = files("faultbook.ingest").joinpath("migrations")
    with closing(sqlite3.connect(database)) as db:
        for name in ("001_evidence.sql", "002_history.sql"):
            db.executescript(migrations.joinpath(name).read_text(encoding="utf-8"))
        db.executescript("""
            INSERT INTO batches VALUES (1,'app','file','hash','v1','{}','m1',NULL,
                                        '{}','"challenge"','audit');
            INSERT INTO batches VALUES (2,'app','file','hash','v1','{}','m2',NULL,
                                        '{}','"random"','development');
            INSERT INTO input_groups VALUES (1,'audit',0,0,0),(2,'development',0,1,0);
            INSERT INTO items VALUES (1,1,'app','"id"',NULL),(2,2,'app','"other"',NULL);
            INSERT INTO fragments VALUES (1,1,1,1,'/one'),(2,2,2,1,'/other');
            PRAGMA user_version = 2;
        """)
        db.execute("UPDATE fragments SET line = ? WHERE id = 2", (line,))
        db.commit()
    assert Project("prior", home=tmp_path).development_ids() == ()
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT DISTINCT split,retired FROM item_state").fetchall() == [
            ("audit", 1)
        ]
        assert db.execute("SELECT count(*) FROM batch_history").fetchone() == (2,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("location", [Location(1, "/one/value"), Location(2, "/other")])
def test_split_off_evidence_keeps_parent_reservation(
    project: Project, source: Path, location: Location, reverse: bool
) -> None:
    source.write_bytes(b'{\n"one": {"value": "a"}, "two": "b"}')
    changed = replace(CHANGED, location=location)
    imports = [(BATCH, [ROW, SIBLING]), (replace(BATCH, mapping="new"), [ROW, changed])]
    if reverse:
        imports.reverse()
    for index, (batch, rows) in enumerate(imports):
        project.import_file(batch, source, lambda _, rows=rows: rows)
        if index == 0:
            project.reserve(1, "audit", "holdout")
    assert project.read(2 if reverse else 3) is None
    assert project.read(1) is None


def test_new_parent_inherits_protection_from_a_kept_child(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [SIBLING, CHANGED])
    project.reserve(2, "test", "holdout")
    project.import_file(replace(BATCH, mapping="new"), source, lambda _: [ROW, CHANGED])
    assert project.read(3) is None


def test_unplaced_fragment_cannot_hide_a_line_change_behind_stable_rows(
    project: Project, source: Path
) -> None:
    source.write_bytes(b'{\n"one": {"value": "a"}, "two": "b"}')
    sibling = replace(SIBLING, location=Location(2, "/two"))
    moved = replace(CHANGED, location=Location(2, "/value"))
    project.import_file(BATCH, source, lambda _: [ROW, sibling])
    project.reserve(1, "audit", "holdout")
    project.import_file(replace(BATCH, mapping="new"), source, lambda _: [ROW, sibling, moved])
    assert project.read(3) is None


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("keep_child", [False, True])
def test_local_match_does_not_override_a_reserved_ancestor_on_another_line(
    project: Project, source: Path, reverse: bool, keep_child: bool
) -> None:
    source.write_bytes(b'{"one": {\n"value": {"public": "b", "answer": "a"}}}')
    child = replace(SIBLING, location=Location(2, "/one/value/public"))
    moved = replace(CHANGED, location=Location(2, "/one/value"))
    remapped = [ROW, child, moved] if keep_child else [ROW, moved]
    imports = [(BATCH, [ROW, child]), (replace(BATCH, mapping="new"), remapped)]
    if reverse:
        imports.reverse()
    for index, (batch, rows) in enumerate(imports):
        project.import_file(batch, source, lambda _, rows=rows: rows)
        if index == 0:
            project.reserve(1, "audit", "holdout")
    assert project.read(2 if reverse and not keep_child else 3) is None


def test_independent_remapped_subtrees_keep_distinct_reservations(
    project: Project, source: Path
) -> None:
    project.import_file(BATCH, source, lambda _: [ROW, SIBLING])
    project.reserve(1, "audit", "holdout")
    separate = replace(SIBLING, location=Location(1, "/two/value"), execution_id="again")
    project.import_file(replace(BATCH, mapping="new"), source, lambda _: [CHANGED, separate])
    assert project.read(3) is None
    assert project.development_ids() == (2, 4)
