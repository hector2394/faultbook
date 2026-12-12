import hashlib
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Record


def test_process_exit_mid_reader_then_retry(source: Path) -> None:
    script = """
import os
from pathlib import Path
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Record

def read(snapshot):
    yield Record(Location(1), "run", "id", "q", Outcome("response", "a"))
    os._exit(37)

Project("sample", home=Path.cwd()).import_file(Batch("app", "reader"), Path("synthetic"), read)
"""
    child = subprocess.run([sys.executable, "-I", "-c", script], cwd=source.parent, check=False)
    assert child.returncode == 37
    project = Project("sample", home=source.parent)
    assert project.development_ids() == ()
    row = Record(Location(1), "run", "id", "q", Outcome("response", "a"))
    assert project.import_file(Batch("app", "reader"), source, lambda _: [row]).new == 1
    assert project.development_ids() == (1,)
    assert len(list((project.directory / "raw").iterdir())) == 1
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("SELECT count(*) FROM fragments").fetchone() == (1,)


@pytest.mark.parametrize("delegated", [True, False])
def test_exit_after_delegated_publication_allows_retry(source: Path, delegated: bool) -> None:
    script = """
import os
import sys
from pathlib import Path
from faultbook.ingest import raw
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Record

def interrupt(frame,event,arg):
    if event=="return" and frame.f_code is raw.publish.__code__:
        os._exit(37)

sys.setprofile(interrupt)
project=Project("sample", home=Path.cwd())
row=Record(Location(1),"exec","id","q",Outcome("response",False))
project.submit_file(Batch("app","v"),Path("synthetic"),lambda _: [row])
"""
    child = subprocess.run([sys.executable, "-I", "-c", script], cwd=source.parent, check=False)
    assert child.returncode == 37
    project = Project("sample", home=source.parent)
    directory = project.directory / "raw"
    target = directory / hashlib.sha256(source.read_bytes()).hexdigest()
    assert target.read_bytes() == source.read_bytes()
    assert project.development_ids() == ()
    batch = Batch("app", "v")
    row = Record(Location(1), "exec", "id", "q", Outcome("response", False))
    if delegated:
        project.submit_file(batch, source, lambda _: [row])
    else:
        assert project.import_file(batch, source, lambda _: [row]).new == 1
    assert project.development_ids() == (1,)
    assert target.stat().st_nlink == 1
    assert list(directory.iterdir()) == [target]
    assert project.import_file(batch, source, lambda _: [row]).unchanged == 1
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT count(*) FROM fragments").fetchone() == (1,)


def test_submission_does_not_reclaim_an_unrelated_hard_link(project: Project, source: Path) -> None:
    target = project.directory / "raw" / hashlib.sha256(source.read_bytes()).hexdigest()
    target.hardlink_to(source)
    row = Record(Location(1), "exec", "id", "q", Outcome("response", False))
    project.submit_file(Batch("app", "v"), source, lambda _: [row])
    assert project.development_ids() == ()
    assert target.samefile(source) and target.stat().st_nlink == 2
