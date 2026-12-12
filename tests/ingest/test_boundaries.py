import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest

from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Part, Record, Step
from faultbook.ingest.storage import ImportRejected

BATCH = Batch("app", "reader")
ROW = Record(Location(1), "run", "id", "input", Outcome("response", "answer"))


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

    def read(_: Path) -> list[Record]:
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
                return [ROW, invalid]
        return [ROW, replace(bad, location=Location(2))]

    with pytest.raises(ImportRejected):
        project.import_file(BATCH, source, read)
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
