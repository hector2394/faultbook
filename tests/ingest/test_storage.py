import hashlib
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from importlib.resources import files
from pathlib import Path

import pytest

from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Record
from faultbook.ingest.storage import ImportRejected

BATCH = Batch(
    "app",
    "synthetic/1",
    {"response": "/actual"},
    origin="synthetic",
    versions={"model": None},
    selection={"method": "challenge"},
)
ROW = Record(Location(1, "/item"), "execution", "input", "q", Outcome("response", "a"))


def test_workspace_defaults_are_resolved_at_open_and_allow_an_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("FAULTBOOK_HOME", raising=False)
    assert Project("default").directory == tmp_path / "faultbook/default"
    monkeypatch.setenv("FAULTBOOK_HOME", "~/custom")
    assert Project("configured").directory == tmp_path / "custom/configured"
    explicit = tmp_path / "explicit"
    assert Project("override", home=explicit).directory == explicit / "override"
    assert not (tmp_path / "custom/override").exists()


def test_private_project_paths_and_reopen(
    tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAULTBOOK_HOME", str(tmp_path / "workspace"))
    project = Project("one")
    assert project.directory == tmp_path / "workspace/one"
    digest = hashlib.sha256(source.read_bytes()).hexdigest()

    def read(snapshot: Path) -> Iterator[Record]:
        assert snapshot != source
        source.write_bytes(b"replacement")
        assert snapshot.read_bytes() == b"synthetic file"
        yield ROW

    project.import_file(replace(BATCH, file_fingerprint=digest), source, read)
    copy = project.directory / "raw" / digest
    database = project.directory / "faultbook.db"
    assert copy.read_bytes() == b"synthetic file"
    assert all(p.stat().st_mode & 0o077 == 0 for p in (copy, copy.parent, database))
    assert Project("one").development_ids() == (1,)
    assert Project("two").development_ids() == ()
    assert Project("one", home=tmp_path).development_ids() == ()
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (21,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute(
            """SELECT source, filename, file_fingerprint, adapter, mapping, mapping_fingerprint,
                      origin, versions, selection FROM batches"""
        ).fetchone() == (
            "app",
            "synthetic",
            digest,
            "synthetic/1",
            '{"response":"/actual"}',
            BATCH.mapping_fingerprint,
            "synthetic",
            '{"model":null}',
            '{"method":"challenge"}',
        )
        assert db.execute("SELECT line, pointer FROM fragments").fetchall() == [(1, "/item")]


def test_upgrade_preserves_reservation_and_selection(tmp_path: Path) -> None:
    directory = tmp_path / "old"
    directory.mkdir(mode=0o700)
    database = directory / "faultbook.db"
    database.touch(mode=0o600)
    migration = files("faultbook.ingest").joinpath("migrations", "001_evidence.sql")
    with closing(sqlite3.connect(database)) as db:
        db.executescript(migration.read_text(encoding="utf-8"))
        db.executescript("""
            INSERT INTO batches VALUES (1,'app','file','hash','v1','{}','mapping',NULL,
                                        '{}','"challenge"','audit');
            INSERT INTO input_groups VALUES (1,'audit',0);
            INSERT INTO items VALUES (1,1,'app','"id"',NULL);
            INSERT INTO fragments VALUES (1,1,1,1,'');
            PRAGMA user_version = 1;
        """)
    assert Project("old", home=tmp_path).read(1) is None
    assert Project("old", home=tmp_path).development_ids() == ()
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT kind, detail FROM group_events ORDER BY id").fetchall() == [
            ("selection", '"challenge"'),
            ("audit", "import"),
        ]
        db.execute("PRAGMA user_version = 99")
    with pytest.raises(ValueError, match="version"):
        Project("old", home=tmp_path)


@pytest.mark.parametrize("legacy", ["v4", "v5", "uncertain"])
@pytest.mark.parametrize("reverse", [True, False])
def test_upgrade_reclassifies_partial_errors_without_rewriting_history(
    tmp_path: Path, reverse: bool, legacy: str
) -> None:
    directory = tmp_path / "existing"
    directory.mkdir(mode=0o700)
    database = directory / "faultbook.db"
    database.touch(mode=0o600)
    migrations = files("faultbook.ingest").joinpath("migrations")
    with closing(sqlite3.connect(database)) as db:
        for name in (
            "001_evidence.sql",
            "002_history.sql",
            "003_protection.sql",
            "004_line_scope.sql",
        ):
            db.executescript(migrations.joinpath(name).read_text(encoding="utf-8"))
        db.executescript("""
            INSERT INTO batches(id,source,filename,file_fingerprint,adapter,mapping,
                                mapping_fingerprint,versions,selection,split)
            VALUES (1,'app','a','a','v1','{}','m','{}','null','development'),
                   (2,'app','b','b','v1','{}','m','{}','null','development');
            INSERT INTO group_ids(id) VALUES (1);
            INSERT INTO input_groups(id,split,policy_id) VALUES (1,'development',1);
            INSERT INTO items VALUES (1,1,'app','"run"',NULL);
            INSERT INTO fragments VALUES (1,1,1,1,''),(2,2,1,1,'');
            INSERT INTO facts VALUES
                (1,1,'["outcome"]','{"state":"error","truncated":false}','a',1),
                (2,1,'["outcome"]','{"state":"error","truncated":false,"value":null}','b',2);
            INSERT INTO contributions VALUES (1,1),(2,2);
            PRAGMA user_version = 4;
        """)
        assert db.execute("SELECT conflicting FROM item_state").fetchone() == (1,)
        if reverse:
            db.execute("UPDATE facts SET first_batch = 3 - first_batch")
            db.execute("UPDATE contributions SET fragment_id = 3 - fragment_id")
            db.commit()
        assert db.execute("SELECT revision FROM item_state").fetchone() == (2,)
        before = db.execute("SELECT * FROM facts ORDER BY id").fetchall()
        if legacy != "v4":
            db.executescript(migrations.joinpath("005_partial_errors.sql").read_text())
            if legacy == "uncertain":
                db.executescript("""
                    INSERT INTO group_events(group_id, batch_id, item_id, kind, detail)
                    VALUES (1,1,1,'exposure','development');
                    PRAGMA user_version = 5;
                """)
            else:
                db.executescript("""
                INSERT INTO group_events(group_id, batch_id, item_id, kind, detail)
                VALUES (1,1,1,'exposure','development'),
                       (1,2,NULL,'selection','null'),
                       (1,1,1,'exposure','development');
                PRAGMA user_version = 5;
            """)
    project = Project("existing", home=tmp_path)
    item = project.read(1)
    assert item is not None and not item.conflicting and item.revision == 2
    assert {fact.batches for fact in item.facts} == {(1,), (2,)}
    if legacy == "uncertain":
        unknown, current = project.exposures(1)
        assert unknown.legacy and unknown.uncertain and unknown.revision == 1
        assert not current.uncertain and current.revision == 2
    if legacy == "v5":
        early, late, current = project.exposures(1)
        assert early.revision == 1 and early.legacy
        assert late.revision == 2 and late.recorded_revision == 1 and late.legacy
        assert current.revision == 2 and not current.legacy
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT * FROM facts ORDER BY id").fetchall() == before
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_failed_migration_rolls_back_ddl(tmp_path: Path) -> None:
    directory = tmp_path / "incomplete"
    directory.mkdir(mode=0o700)
    database = directory / "faultbook.db"
    database.touch(mode=0o600)
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE group_events(dummy)")
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        Project("incomplete", home=tmp_path)
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert db.execute("SELECT name FROM sqlite_master").fetchall() == [("group_events",)]


@pytest.mark.parametrize("interrupt", [False, True])
def test_late_failure_is_invisible_and_retry_is_atomic(
    project: Project, source: Path, interrupt: bool
) -> None:
    def read(_: Path) -> Iterator[Record]:
        for index in range(1, 403):
            yield replace(ROW, location=Location(index), execution_id=index)
        with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
            assert db.execute("SELECT count(*) FROM items").fetchone() == (0,)
        if interrupt:
            raise KeyboardInterrupt
        yield Record(Location(403), "last", input="question only")

    with pytest.raises(KeyboardInterrupt if interrupt else ImportRejected):
        project.import_file(BATCH, source, read)
    assert project.development_ids() == ()
    assert list((project.directory / "raw").iterdir()) == []
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        for table in (
            "batches",
            "fragments",
            "facts",
            "input_groups",
            "input_keys",
            "group_events",
        ):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
    reopened = Project("sample", home=source.parent)
    assert reopened.import_file(BATCH, source, lambda _: [ROW]).new == 1
    assert reopened.import_file(BATCH, source, lambda _: []).unchanged == 1
    assert reopened.development_ids() == (1,)


def test_private_errors_and_fingerprint_mismatch(project: Project, source: Path) -> None:
    def read(_: Path) -> Iterator[Record]:
        yield ROW
        raise ValueError("private-key/private-id/private-value")

    with pytest.raises(ImportRejected, match="Reader") as error:
        project.import_file(replace(BATCH, split="test"), source, read)
    assert "private" not in repr(error.value)
    with pytest.raises(ImportRejected, match="fingerprint"):
        project.import_file(replace(BATCH, file_fingerprint="wrong"), source, read)
    assert project.development_ids() == ()


def test_reject_unsafe_paths_or_corrupt_raw_copy(project: Project, source: Path) -> None:
    with pytest.raises(ValueError):
        Project("../escape", home=source.parent)
    (source.parent / "alias").symlink_to(project.directory)
    with pytest.raises(ValueError):
        Project("alias", home=source.parent)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    (project.directory / "raw" / digest).write_bytes(b"changed")
    with pytest.raises(ImportRejected, match="verification"):
        project.import_file(BATCH, source, lambda _: [ROW])
    assert project.development_ids() == ()


@pytest.mark.parametrize(
    "row",
    [
        replace(ROW, execution_id=" "),
        replace(ROW, input=float("nan")),
        Record(Location(1)),
        replace(ROW, input_id=False),
    ],
)
def test_bad_row_cannot_leave_evidence(project: Project, source: Path, row: Record) -> None:
    with pytest.raises(ImportRejected):
        project.import_file(BATCH, source, lambda _: [row])
    assert project.development_ids() == ()


@pytest.mark.parametrize("version", [7, 8])
def test_upgrade_withdraws_same_export_replay_chains_and_allows_review(
    tmp_path: Path, version: int
) -> None:
    from faultbook.ingest.database import MIGRATIONS

    directory = tmp_path / "legacy"
    directory.mkdir(mode=0o700)
    database = directory / "faultbook.db"
    database.touch(mode=0o600)
    migrations = files("faultbook.ingest").joinpath("migrations")
    with closing(sqlite3.connect(database)) as db:
        for name in MIGRATIONS[:7]:
            db.executescript(migrations.joinpath(name).read_text(encoding="utf-8"))
        db.executescript("""
            INSERT INTO batches VALUES
                (1,'app','file','first','v1','{}','mapping',NULL,'{}','null','development',1),
                (2,'app','more','other','v1','{}','mapping',NULL,'{}','null','development',1);
            INSERT INTO group_ids VALUES (1,NULL);
            INSERT INTO input_groups VALUES (1,'development',1,1,0,1);
            INSERT INTO items VALUES (1,1,'app',NULL,'a'),(2,1,'app',NULL,'b'),(3,1,'app',NULL,'c');
            INSERT INTO fragments VALUES (1,1,1,1,''),(2,1,2,2,''),(3,2,3,1,'');
            INSERT INTO facts VALUES (1,1,'["input"]','1','a',1),
                (2,2,'["input"]','1','a',1),(3,3,'["input"]','1','a',2);
            INSERT INTO match_decisions VALUES
                (1,1,3,1,2,'replay','first link'),(2,2,3,1,2,'replay','second link');
            PRAGMA user_version=7;
        """)
        if version == 8:
            db.executescript(migrations.joinpath(MIGRATIONS[7]).read_text(encoding="utf-8"))
            # Reproduce a later remap that invalidated an existing v8 chain.
            db.executescript("UPDATE match_decisions SET withdrawn=0; PRAGMA user_version=8;")
            assert db.execute("SELECT count(*) FROM current_matches").fetchone() == (2,)
    project = Project("legacy", home=tmp_path)
    assert project.execution_groups() == ()
    first, second, third = (project.read(i) for i in (1, 2, 3))
    assert first and second and third
    assert [m.reason for m in third.match_history] == ["first link", "second link"]
    assert not third.matches
    project.confirm_match(first, third, "replay", "verified")
    project.confirm_match(second, third, "separate", "independent")
    assert project.execution_groups() == ((1, 3), (2,))
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
