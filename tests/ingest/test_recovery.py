import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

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
