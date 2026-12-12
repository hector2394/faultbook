import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from importlib.resources import files
from pathlib import Path

import pytest

from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Record, Step
from faultbook.ingest.storage import Summary

BATCH = Batch("app", "reader/1")
ROW = Record(Location(1, "/item"), "a", "a", "one", Outcome("response", False))
OTHER = Record(Location(2, "/item"), "b", "b", "two", Outcome("response", True))
MOVED = Record(Location(1, "/item/value"), "c", "c", "three", Outcome("response", False))


@pytest.mark.parametrize("role", ["test", "audit"])
@pytest.mark.parametrize("mixed", [False, True])
def test_restricted_status_cannot_distinguish_responses(
    project: Project, source: Path, role: str, mixed: bool
) -> None:
    reserved = replace(BATCH, split=role)
    first = project.import_file(reserved, source, lambda _: [ROW])
    assert first == Summary(0, 0, 0, 0, 0, 1, False)
    for n, hidden in enumerate(
        [ROW, replace(ROW, reference="enriched"), replace(ROW, outcome=Outcome("response", True))]
    ):
        source.write_bytes(f"synthetic {n}".encode())
        visible = replace(OTHER, execution_id=f"visible-{n}")
        rows = [hidden, visible] if mixed else [hidden]
        report = project.import_file(
            BATCH if mixed else reserved, source, lambda _, rows=rows: rows
        )
        assert report == Summary(int(mixed), 0, 0, 0, 0, 1, False)
        assert project.read(1) is None
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT conflicting FROM item_state WHERE id=1").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM fragments WHERE item_id=1").fetchone() == (4,)


def test_remapped_group_records_inherited_retirement_once(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    project.retire(1, "initial reason")
    for mapping in ("changed", "changed", "again"):
        project.import_file(replace(BATCH, mapping=mapping), source, lambda _: [MOVED])
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT id,retired FROM input_groups ORDER BY id").fetchall() == [
            (1, 1),
            (2, 1),
        ]
        assert db.execute(
            "SELECT group_id,detail FROM group_events WHERE kind='retirement' ORDER BY id"
        ).fetchall() == [(1, "initial reason"), (2, "linked input")]


def test_upgrade_records_missing_retirement_without_rewriting_history(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir(mode=0o700)
    database = folder / "faultbook.db"
    database.touch(mode=0o600)
    migrations = files("faultbook.ingest").joinpath("migrations")
    with closing(sqlite3.connect(database)) as db:
        for name in ("001_evidence.sql", "002_history.sql", "003_protection.sql"):
            db.executescript(migrations.joinpath(name).read_text(encoding="utf-8"))
        db.executescript("""
            INSERT INTO group_ids(id) VALUES (1),(2),(3);
            INSERT INTO input_groups(id,split,retired,policy_id)
            VALUES (1,'test',1,1),(2,'test',1,1),(3,'development',0,3);
            INSERT INTO group_events(group_id, kind, detail) VALUES (1,'retirement','original');
            PRAGMA user_version=3;
        """)
    for _ in range(2):
        Project("old", home=tmp_path)
    with closing(sqlite3.connect(database)) as db:
        assert db.execute(
            "SELECT group_id,detail FROM group_events WHERE kind='retirement' ORDER BY id"
        ).fetchall() == [(1, "original"), (2, "retired before migration")]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("pointer", ["/item/value", "/alternate"])
def test_independent_lines_keep_repeated_paths_separate(
    project: Project, source: Path, reverse: bool, pointer: str
) -> None:
    source.write_bytes(b'{"item":{"value":"a"},"alternate":"a"}\n{"item":{"value":"b"}}\n')
    batch = replace(BATCH, line_delimited=True)
    moved = replace(MOVED, location=Location(1, pointer))
    pairs = [(batch, ROW), (replace(batch, mapping="new"), moved)]
    if reverse:
        pairs.reverse()
    for i, (spec, first) in enumerate(pairs):
        project.import_file(spec, source, lambda _, first=first: [first, OTHER])
        if i == 0:
            project.reserve(1, "test", "holdout")
    assert project.read(1) is None and project.read(3) is None
    assert project.development_ids() == (2,)
    visible = project.read(2)
    assert visible is not None and not visible.ambiguous


@pytest.mark.parametrize("reverse", [False, True])
def test_changing_line_scope_rechecks_with_conservative_protection(
    project: Project, source: Path, reverse: bool
) -> None:
    independent = replace(BATCH, line_delimited=True)
    assert independent.mapping_fingerprint != BATCH.mapping_fingerprint
    imports = [(BATCH, ROW), (independent, replace(MOVED, location=Location(2, "/item/value")))]
    if reverse:
        imports.reverse()
    for i, (spec, item) in enumerate(imports):
        report = project.import_file(spec, source, lambda _, item=item: [item])
        assert not report.replay
        if i == 0:
            project.reserve(1, "test", "holdout")
    assert project.development_ids() == ()


def test_restricted_replay_only_reports_the_file_and_restricted_count(
    project: Project, source: Path
) -> None:
    batch = replace(BATCH, split="test", line_delimited=True)
    project.import_file(batch, source, lambda _: [ROW])
    replay = project.import_file(batch, source, lambda _: pytest.fail("reader called on replay"))
    assert replay == Summary(0, 0, 0, 0, 0, 1, True)


def test_possible_anonymous_match_stays_out_of_reserved_diagnostics(
    project: Project, source: Path
) -> None:
    anonymous = replace(ROW, execution_id=None, input_id=None)
    project.import_file(replace(BATCH, split="test"), source, lambda _: [anonymous])
    source.write_bytes(b"overlapping file")
    result = project.import_file(BATCH, source, lambda _: [anonymous])
    assert result == Summary(0, 0, 0, 0, 0, 1, False)
    assert project.development_ids() == ()


def test_same_input_across_independent_lines_still_shares_reservation(
    project: Project, source: Path
) -> None:
    batch = replace(BATCH, line_delimited=True)
    project.import_file(batch, source, lambda _: [ROW, OTHER])
    project.reserve(1, "test", "holdout")
    related = replace(MOVED, location=Location(2, "/item/value"), input_id=ROW.input_id)
    project.import_file(replace(batch, mapping="new"), source, lambda _: [ROW, related])
    assert project.read(3) is None
    assert project.development_ids() == ()


def test_submission_does_not_disclose_membership_or_replay(project: Project, source: Path) -> None:
    project.import_file(replace(BATCH, split="test"), source, lambda _: [ROW])
    for n, row in enumerate((ROW, OTHER, OTHER)):
        source.write_text("visible" if n else "restricted")
        assert project.submit_file(BATCH, source, lambda _, row=row: [row]) is None
    assert project.development_ids() == (2,)
    assert project.read(1) is None


def test_submission_acknowledges_partial_records_uniformly(project: Project, source: Path) -> None:
    project.import_file(replace(BATCH, split="test"), source, lambda _: [ROW])
    for key in ("a", "missing"):
        source.write_text(key)
        partial = replace(ROW, execution_id=key, outcome=None)
        assert project.submit_file(BATCH, source, lambda _, row=partial: [row]) is None
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT count(*) FROM fragments").fetchone() == (1,)


def test_submission_cannot_bridge_or_extend_prior_groups(project: Project, source: Path) -> None:
    project.import_file(replace(BATCH, split="audit"), source, lambda _: [ROW])
    source.write_text("visible")
    project.import_file(BATCH, source, lambda _: [OTHER])
    for index, row in enumerate(
        (
            replace(OTHER, execution_id="a"),
            replace(MOVED, input_id="a"),
            replace(MOVED, input="one"),
        )
    ):
        source.write_text(str(index))
        assert project.submit_file(BATCH, source, lambda _, row=row: [row]) is None
    assert project.development_ids() == (2,)
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT count(*) FROM fragments").fetchone() == (2,)
        assert db.execute("SELECT count(*) FROM input_groups").fetchone() == (2,)


def test_submission_keeps_new_fragments_atomic_and_outcomes_private(
    project: Project, source: Path
) -> None:
    partial = replace(ROW, outcome=None)
    answer = Record(Location(2), ROW.execution_id, outcome=ROW.outcome)
    assert project.submit_file(BATCH, source, lambda _: [partial, answer]) is None
    assert project.development_ids() == (1,)
    assert project.submit_file(replace(BATCH, mapping="changed"), source, lambda _: [OTHER]) is None
    source.write_text("late collision")
    assert project.submit_file(BATCH, source, lambda _: [OTHER, ROW]) is None
    assert project.development_ids() == (1,)
    assert project.submit_file(BATCH, source, lambda _: []) is None
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT accepted FROM submissions ORDER BY id").fetchall() == [
            (1,),
            (0,),
            (0,),
            (0,),
        ]
        assert db.execute("SELECT count(*) FROM fragments").fetchone() == (2,)
    assert project.import_file(BATCH, source, lambda _: [OTHER, ROW]).new == 1


def test_delegated_reader_does_not_hold_writer_lock(project: Project, source: Path) -> None:
    def read(_: Path) -> list[Record]:
        with closing(sqlite3.connect(project.directory / "faultbook.db", timeout=0)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.rollback()
        return [ROW]

    project.submit_file(BATCH, source, read)
    assert project.development_ids() == (1,)


def test_oversized_submission_rejected_before_reader(project: Project, source: Path) -> None:
    calls: list[Path] = []

    def read(path: Path) -> list[Record]:
        calls.append(path)
        return [ROW]

    with source.open("wb") as stream:
        stream.truncate(125 * 1024 * 1024 + 1)
    project.submit_file(BATCH, source, read)
    assert not calls and not project.development_ids()
    assert not list((project.directory / "raw").iterdir())


def test_over_budget_fragments_roll_back_submission(project: Project, source: Path) -> None:
    project.submit_file(
        BATCH, source, lambda _: (replace(ROW, location=Location(i)) for i in range(1, 10_002))
    )
    assert not project.development_ids()
    assert not list((project.directory / "raw").iterdir())


def test_interrupted_submission_retries_without_changing_types(
    project: Project, source: Path
) -> None:
    row = replace(
        ROW,
        input=[None, 0, False, "absent", []],
        steps=(
            Step("missing", outcome=Outcome("missing")),
            Step("bare", outcome=Outcome("error")),
            Step("detail", outcome=Outcome("error", None, True)),
        ),
    )

    def interrupted(_: Path) -> Iterator[Record]:
        yield row
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        project.submit_file(BATCH, source, interrupted)
    assert not list((project.directory / "raw").iterdir())
    assert not project.development_ids()
    project.submit_file(BATCH, source, lambda _: [row])
    owner = Project("owner", home=source.parent)
    owner.import_file(BATCH, source, lambda _: [row])
    submitted, original = project.read(1), owner.read(1)
    assert submitted and original
    assert [f.key for f in submitted.facts] == [f.key for f in original.facts]


def test_submission_rejects_excessive_fact_expansion(project: Project, source: Path) -> None:
    project.submit_file(
        BATCH,
        source,
        lambda _: [replace(ROW, metadata=dict.fromkeys(map(str, range(100_001)), None))],
    )
    assert not project.development_ids()
    assert not list((project.directory / "raw").iterdir())
