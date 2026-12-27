import hashlib
import os
import sqlite3
import stat
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest

from faultbook import _windows
from faultbook.ingest.database import ProjectChanged
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Part, Record, Step
from faultbook.ingest.storage import ImportRejected

BATCH = Batch("app", "reader")
ROW = Record(Location(1), "run", "id", "input", Outcome("response", "answer"))


@pytest.mark.parametrize("name", ["C:other", "x:stream", "NUL.txt", "COM1", "x.", ".. ", "a\\b"])
def test_windows_names_cannot_redirect_project_or_upload_paths(name: str) -> None:
    assert not _windows.valid_name(name)


def test_windows_names_preserve_unicode_and_spaces() -> None:
    assert _windows.valid_name("medición final.jsonl")


@pytest.mark.parametrize("field", ["line", "boolean line", "flag", "part flag", "state"])
def test_malformed_reader_values_are_rejected(project: Project, source: Path, field: str) -> None:
    invalid: Any = {
        "line": 1.5,
        "boolean line": True,
        "flag": "no",
        "part flag": 1,
        "state": "bad",
    }[field]

    def read(_: Path) -> list[Record]:
        if "line" in field:
            return [replace(ROW, location=Location(invalid))]
        if field == "part flag":
            return [replace(ROW, parts=(Part("body", "text", "x", invalid),))]
        if field == "state":
            return [replace(ROW, outcome=Outcome(invalid, "answer"))]
        return [replace(ROW, outcome=Outcome("response", "answer", invalid))]

    with pytest.raises(ImportRejected):
        project.import_file(BATCH, source, read)
    assert project.development_ids() == ()


def test_unknown_policy_target_is_an_explicit_failure(project: Project) -> None:
    with pytest.raises(LookupError, match="unavailable"):
        project.reserve(42, "test", "holdout")
    with pytest.raises(LookupError, match="unavailable"):
        project.retire(42, "seen")


@pytest.mark.parametrize("existing", [False, True])
def test_changed_snapshot_is_rejected_before_publication(
    project: Project, source: Path, existing: bool
) -> None:
    if existing:
        project.import_file(BATCH, source, lambda _: [ROW])

    def read(snapshot: Path) -> list[Record]:
        snapshot.chmod(0o600)
        snapshot.write_bytes(b"changed")
        return [replace(ROW, execution_id="other")]

    with pytest.raises(ImportRejected):
        project.import_file(replace(BATCH, mapping="new"), source, read)
    assert project.development_ids() == ((1,) if existing else ())
    raw = list((project.directory / "raw").iterdir())
    assert [file.read_bytes() for file in raw] == ([source.read_bytes()] if existing else [])


@pytest.mark.parametrize("problem", ["linked", "public", "symlink"])
def test_existing_database_must_stay_private(project: Project, source: Path, problem: str) -> None:
    db = project.directory / "faultbook.db"
    external = source.parent / "other"
    if problem == "linked":
        external.hardlink_to(db)
    elif problem == "public":
        db.chmod(0o644)
    else:
        db.rename(external)
        db.symlink_to(external)
    with pytest.raises(ValueError):
        Project("sample", home=source.parent)
    with pytest.raises(ValueError):
        project.import_file(BATCH, source, lambda _: [ROW])


def test_worker_ends_each_read_and_rolls_back_a_failed_write(
    project: Project, source: Path
) -> None:
    with project.ui_database.worker() as worker:
        with worker.read_connection() as db:
            assert db.execute("SELECT id FROM items").fetchall() == []
            project.import_file(BATCH, source, lambda _: [ROW])
            assert db.execute("SELECT id FROM items").fetchall() == []
        with (
            pytest.raises(sqlite3.OperationalError, match="readonly"),
            worker.read_connection() as db,
        ):
            db.execute("UPDATE items SET source='invalid'")
        with pytest.raises(RuntimeError, match="interrupted"), worker.transaction() as db:
            db.execute("UPDATE items SET source='unfinished'")
            raise RuntimeError("interrupted")
        with worker.read_connection() as db:
            assert db.execute("SELECT source FROM items").fetchall() == [(BATCH.source,)]
        with worker.transaction() as db:
            db.execute("UPDATE items SET source='complete'")
        with project.ui_database.read_connection() as db:
            assert db.execute("SELECT source FROM items").fetchall() == [("complete",)]


@pytest.mark.parametrize("change", ["public", "scope", "replacement"])
def test_worker_rechecks_project_before_each_access(project: Project, change: str) -> None:
    with project.ui_database.worker() as worker:
        with worker.read_connection() as db:
            assert db.execute("SELECT scope FROM ui_scope").fetchone() == (worker.scope,)
        if change == "public":
            worker.path.chmod(0o644)
        elif change == "scope":
            with project.ui_database.transaction() as db:
                db.execute("UPDATE ui_scope SET scope=?", ("a" * 32,))
        else:
            project.directory.rename(project.directory.with_name("previous"))
            Project("sample", home=project.directory.parent)
        error = ValueError if change == "public" else ProjectChanged
        with pytest.raises(error), worker.read_connection():
            pytest.fail("Read a changed project")
        with pytest.raises(error), worker.transaction():
            pytest.fail("Wrote to a changed project")


@pytest.mark.parametrize("replacement", ["gone", "public", "linked"])
def test_sidecar_unlinked_during_a_check_is_looked_up_again(
    project: Project, monkeypatch: pytest.MonkeyPatch, replacement: str
) -> None:
    from faultbook.ingest.database import check_project

    database = project.ui_database.path
    wal = project.directory / "faultbook.db-wal"
    if replacement != "gone":
        wal.touch(mode=0o600)
        if replacement == "public":
            wal.chmod(0o644)
        else:
            (project.directory / "other").hardlink_to(wal)
    original = Path.lstat
    unlinked = list(original(database))
    unlinked[stat.ST_NLINK] = 0
    first = True

    def during_close(path: Path) -> os.stat_result:
        nonlocal first
        if first and path == wal:
            first = False
            return os.stat_result(unlinked)
        return original(path)

    monkeypatch.setattr(Path, "lstat", during_close)
    if replacement == "gone":
        check_project(database)
    else:
        with pytest.raises(ValueError, match="private"):
            check_project(database)


def test_failed_access_check_only_allows_a_vanished_sidecar(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    from faultbook._workspace import WorkspaceError
    from faultbook.ingest import database

    path = project.ui_database.path
    sidecar = project.directory / "faultbook.db-shm"
    sidecar.touch(mode=0o600)
    check = database.check_access_list

    def failed_access(file: Path) -> None:
        if file == sidecar:
            if vanished:
                file.rename(project.directory / "previous")
            raise WorkspaceError("Cannot verify access")
        check(file)

    monkeypatch.setattr(database, "check_access_list", failed_access)
    vanished = False
    with pytest.raises(WorkspaceError):
        database.check_project(path)
    vanished = True
    database.check_project(path)


def test_database_wal_sidecar_must_stay_private(project: Project, source: Path) -> None:
    wal = project.directory / "faultbook.db-wal"
    wal.touch(mode=0o600)
    wal.chmod(0o644)
    with pytest.raises(ValueError, match="private"):
        Project("sample", home=source.parent)
    with pytest.raises(ValueError):
        project.import_file(BATCH, source, lambda _: [ROW])


@pytest.mark.parametrize("kind", ["file", "parent", "shared ancestor"])
def test_redirectable_source_is_rejected_before_copy(
    project: Project, source: Path, kind: str
) -> None:
    alias = source.parent / "incoming"
    if kind == "file":
        alias.symlink_to(source)
    elif kind == "parent":
        alias.symlink_to(source.parent, target_is_directory=True)
        alias = alias / source.name
    else:
        alias.mkdir()
        alias.chmod(0o777)
        alias = source.rename(alias / source.name)
    with pytest.raises(ImportRejected):
        project.import_file(BATCH, alias, lambda _: pytest.fail("reader called"))
    assert not list((project.directory / "raw").iterdir())
    assert project.development_ids() == ()


def test_source_swapped_for_link_after_inspection_is_rejected(
    project: Project, source: Path
) -> None:
    target = source.with_name("another")
    target.write_bytes(b"synthetic alternative")

    class SwappedPath(Path):
        def lstat(self) -> os.stat_result:
            info = super().lstat()
            if self == source:
                self.rename(source.with_name("original"))
                self.symlink_to(target)
            return info

    with pytest.raises(ImportRejected):
        project.import_file(BATCH, SwappedPath(source), lambda _: pytest.fail("reader called"))
    assert source.is_symlink()
    assert not list((project.directory / "raw").iterdir())
    assert project.development_ids() == ()


@pytest.mark.parametrize("component", ["workspace", "project", "database", "raw"])
def test_extra_grants_block_reopening_existing_project(
    project: Project, source: Path, component: str
) -> None:
    paths = {
        "workspace": project.directory.parent,
        "project": project.directory,
        "database": project.directory / "faultbook.db",
        "raw": project.directory / "raw",
    }
    path = paths[component]
    if sys.platform == "darwin":
        before = path.stat().st_mode
        access = "read" if path.is_file() else "list,search"
        subprocess.run(["/bin/chmod", "+a", f"everyone allow {access}", path], check=True)
        assert path.stat().st_mode == before
    else:
        path.chmod(0o770 if path.is_dir() else 0o660)
    with pytest.raises(ValueError):
        project.development_ids()
    with pytest.raises(ValueError):
        Project("sample", home=source.parent)


def test_nonregular_source_rejected_before_copy(project: Project, source: Path) -> None:
    pipe = source.parent / "fifo"
    os.mkfifo(pipe)
    # Keep the old implementation from waiting for a writer on this pipe.
    with pytest.raises(ImportRejected, match="regular"):
        project.import_file(BATCH, Path(os.devnull), lambda _: [ROW])
    with pytest.raises(ImportRejected, match="regular"):
        project.import_file(BATCH, pipe, lambda _: [ROW])


@pytest.mark.parametrize(
    "field", ["start", "end", "name", "input", "metadata", "attributes", "part", "record"]
)
def test_malformed_fragment_rolls_back_prior_work(
    project: Project, source: Path, field: str
) -> None:
    invalid: Any = 1
    text: Any = "11"
    flag: Any = False

    resumed = False

    def read(_: Path) -> Iterator[Record]:
        nonlocal resumed
        yield ROW
        resumed = True
        bad: Any
        match field:
            case "start":
                bad = replace(ROW, steps=(Step("s", start_ns=text),))
            case "end":
                bad = replace(ROW, steps=(Step("s", end_ns=flag),))
            case "name":
                bad = replace(ROW, steps=(Step("s", name=invalid),))
            case "input":
                bad = replace(ROW, input=[{invalid: "a"}])
            case "metadata":
                bad = replace(ROW, metadata={invalid: "a"})
            case "attributes":
                bad = replace(ROW, steps=(Step("s", attributes={invalid: "a"}),))
            case "part":
                bad = replace(ROW, parts=(Part(invalid, "text", "a"),))
            case _:
                yield invalid
                return
        yield replace(bad, location=Location(2))

    with pytest.raises(ImportRejected):
        project.import_file(BATCH, source, read)
    assert resumed
    assert project.development_ids() == ()


@pytest.mark.parametrize("field", ["source", "versions", "origin"])
def test_invalid_provenance_cannot_be_coerced(project: Project, source: Path, field: str) -> None:
    invalid: Any = 23
    kwargs: dict[str, Any] = {field: invalid}
    with pytest.raises(ImportRejected):
        project.import_file(replace(BATCH, **kwargs), source, lambda _: [ROW])
    assert project.development_ids() == ()


def test_concurrent_first_open_shares_one_database(tmp_path: Path) -> None:
    barrier = Barrier(2, timeout=5)

    class ConcurrentPath(Path):
        def touch(self, mode: int = 0o666, exist_ok: bool = True) -> None:
            barrier.wait()
            super().touch(mode, exist_ok)

    with ThreadPoolExecutor(max_workers=2) as pool:
        opens = [pool.submit(Project, "new", home=ConcurrentPath(tmp_path)) for _ in range(2)]
        first, second = (future.result() for future in opens)
    source = tmp_path / "synthetic"
    source.write_bytes(b"synthetic file")
    first.import_file(BATCH, source, lambda _: [ROW])
    assert second.development_ids() == (1,)


def test_failed_raw_directory_sync_prevents_commit_and_retry_reuses_file(
    tmp_path: Path, source: Path
) -> None:
    directory = tmp_path / "new" / "raw"
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    published = directory / digest

    class UnavailableDirectory(Path):
        def __fspath__(self) -> str:
            if self.name == "raw" and published.exists():
                raise OSError("cannot open raw directory for sync")
            return super().__fspath__()

    project = Project("new", home=UnavailableDirectory(tmp_path))
    with pytest.raises(ImportRejected):
        project.import_file(BATCH, source, lambda _: [ROW])
    assert published.read_bytes() == source.read_bytes()
    reopened = Project("new", home=tmp_path)
    assert reopened.development_ids() == ()
    assert reopened.import_file(BATCH, source, lambda _: [ROW]).new == 1
    assert list(directory.iterdir()) == [published]


@pytest.mark.parametrize("pointer", ["/item~2", "/~", "/ok~0/bad~/end", "/a~~0"])
def test_malformed_pointer_after_good_fragment_rolls_back(
    project: Project, source: Path, pointer: str
) -> None:
    def read(_: Path) -> Iterator[Record]:
        yield ROW
        yield replace(ROW, location=Location(2, pointer))

    with pytest.raises(ImportRejected):
        project.import_file(BATCH, source, read)
    assert project.development_ids() == ()
    assert not list((project.directory / "raw").iterdir())


@pytest.mark.parametrize("mode", [0o770, 0o707])
@pytest.mark.parametrize("level", ["home", "ancestor"])
def test_shared_writable_path_is_rejected_before_use_and_on_reopen(
    tmp_path: Path, source: Path, mode: int, level: str
) -> None:
    parent = tmp_path / "outer"
    home = parent / "workspace"
    path = home if level == "home" else parent
    home.mkdir(parents=True)
    path.chmod(mode)
    with pytest.raises(ValueError, match="workspace"):
        Project("unsafe", home=home)
    assert not (home / "unsafe").exists()
    path.chmod(0o700)
    project = Project("safe", home=home)
    project.import_file(BATCH, source, lambda _: [ROW])
    path.chmod(mode)
    with pytest.raises(ValueError, match="workspace"):
        project.read(1)
    with pytest.raises(ImportRejected):
        project.import_file(BATCH, source, lambda _: [ROW])
    with pytest.raises(ValueError, match="workspace"):
        Project("safe", home=home)


def test_private_workspace_below_sticky_temp_directory(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o1777)
    project = Project("safe", home=shared / "workspace")
    assert project.development_ids() == ()
    assert project.directory.parent.stat().st_mode & 0o077 == 0


def test_workspace_alias_cannot_bypass_shared_parent_check(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "alias").symlink_to(tmp_path, target_is_directory=True)
    shared.chmod(0o777)
    with pytest.raises(ValueError, match="workspace"):
        Project("unsafe", home=shared / "alias")
    assert not (tmp_path / "unsafe").exists()


def test_system_alias_is_pinned_before_database_and_raw_access(
    tmp_path: Path, source: Path
) -> None:
    target = tmp_path / "workspace"
    target.mkdir(mode=0o700)
    alias = tmp_path / "system-alias"
    alias.symlink_to(target, target_is_directory=True)

    class SystemPath(Path):
        def lstat(self) -> os.stat_result:
            info = super().lstat()
            if self == alias:
                values = list(info)
                values[stat.ST_UID] = 0  # Simulate the owner of the system temp alias.
                return os.stat_result(values)
            return info

    project = Project("sample", home=SystemPath(alias))
    assert project.directory == target / "sample"
    alias.rename(tmp_path / "earlier-alias")
    alias.symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    project.import_file(BATCH, source, lambda _: [ROW])
    assert Project("sample", home=target).development_ids() == (1,)


def test_replay_revalidates_nested_batch_metadata(project: Project, source: Path) -> None:
    project.import_file(BATCH, source, lambda _: [ROW])
    invalid: Any = {1: "not a JSON key"}
    with pytest.raises(ImportRejected):
        project.import_file(replace(BATCH, versions=invalid), source, lambda _: [ROW])


@pytest.mark.parametrize("value", [(1,), float("nan"), {1: "not a string"}])
def test_bad_provenance_rejected_before_reader(project: Project, source: Path, value: Any) -> None:
    calls: list[Path] = []

    def read(path: Path) -> list[Record]:
        calls.append(path)
        return [ROW]

    with pytest.raises(ImportRejected):
        project.import_file(replace(BATCH, selection={"nested": value}), source, read)
    assert not calls and not project.development_ids()
