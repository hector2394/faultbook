"""Exercise a Windows installation from a disposable workspace outside the checkout."""

import os
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from faultbook.api.staging import stage_jobs
from faultbook.ingest.jsonl.mapping import ADAPTER, confirm_mapping
from faultbook.ingest.jsonl.reader import file_reader
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch
from faultbook.runner import process


def check_reopen(home: Path) -> None:
    os.environ["USERPROFILE"] = str(home)
    os.environ.pop("FAULTBOOK_HOME", None)
    project = Project("demo")
    assert project.directory == home / "faultbook/demo"
    mapping = confirm_mapping(
        {"input_id": "sample", "run": "one", "input": "Question", "result": "Answer"},
        {
            "input_id": "/input_id",
            "execution_id": "/run",
            "input": "/input",
            "response": "/result",
            "response_confirmed": True,
            "error": "/error",
        },
    )
    batch = Batch("meter", ADAPTER, mapping.to_dict())
    samples = Path(__file__).resolve().parents[1] / "examples/quickstart"
    sources = [home / "meter before.jsonl", home / "meter after.jsonl"]
    with stage_jobs(project):
        (active,) = project.directory.glob(".ui-imports-*/.lease")
        with stage_jobs(project):
            assert active.is_file()
        for source, name in zip(sources, ("before.jsonl", "after.jsonl"), strict=True):
            source.write_bytes(
                (samples / name).read_text(encoding="utf-8").replace("\n", "\r\n").encode()
            )
            assert project.import_file(batch, source, file_reader(batch)).new == 3
    reopened = Project("demo", home=home / "faultbook")
    for source in sources:
        assert reopened.import_file(batch, source, file_reader(batch)).unchanged == 3
    assert len(reopened.development_ids()) == 6
    copies = list((reopened.directory / "raw").iterdir())
    assert len(copies) == 2
    assert {copy.read_bytes() for copy in copies} == {source.read_bytes() for source in sources}
    for copy in copies:
        assert copy.stat().st_nlink == 1 and not os.access(copy, os.W_OK)
    assert not list(reopened.directory.glob(".ui-imports-*"))
    for copy in copies:
        copy.chmod(stat.S_IWRITE)
        copy.write_bytes(b"damaged")
    _must_reject(lambda: reopened.import_file(batch, sources[0], file_reader(batch)))


def _must_reject(action: Callable[[], object]) -> None:
    try:
        action()
    except ValueError:
        return
    raise AssertionError("An unsafe path was accepted")


def check_command() -> None:
    command = [sys.executable, "-I", "-c"]
    os.environ["FAULTBOOK_HOME"] = "private"
    echo = """
import json, os, sys
assert 'FAULTBOOK_HOME' not in os.environ
print(json.dumps({'response': json.load(sys.stdin)}))
"""
    assert process.attempt([*command, echo], b"42\n") == {"response": 42}
    if sys.platform == "win32":
        import win32event

        marker = win32event.CreateEvent(None, True, False, None)
        os.set_handle_inheritable(int(marker), True)
        probe = """
import sys, win32event
try:
    win32event.SetEvent(int(sys.argv[1]))
except win32event.error as error:
    assert error.winerror == 6
print('{"response": true}')
"""
        assert process.attempt([*command, probe, str(int(marker))], b"") == {"response": True}
        assert win32event.WaitForSingleObject(marker, 0) == win32event.WAIT_TIMEOUT
    for code, expected in (
        ("print('x' * 1100000)", "too much data"),
        ("import time; time.sleep(10)", "timed out"),
        ("import os, time; os.close(1); time.sleep(10)", "timed out"),
        (
            "import subprocess, sys; subprocess.Popen([sys.executable, '-I', '-c', "
            "'import time; time.sleep(15)'], stdout=sys.stdout)",
            "timed out",
        ),
    ):
        if expected == "timed out":
            process.TIMEOUT = 1.5
        try:
            process.attempt([*command, code], b"")
        except process.RunError as error:
            assert expected in str(error)
        else:
            raise AssertionError("An invalid command result was accepted")


def check_permissions(home: Path) -> None:
    project = Project("private", home=home)
    database = project.directory / "faultbook.db"
    system = Path(os.environ["SYSTEMROOT"]) / "System32"
    subprocess.run(
        [system / "cmd.exe", "/d", "/c", "mklink", "/J", "alias", "private"],
        cwd=home,
        stdout=subprocess.PIPE,
        check=True,
    )
    _must_reject(lambda: Project("alias", home=home))
    _must_reject(lambda: Project("nested", home=home / "alias"))
    assert not (project.directory / "nested").exists()
    _must_reject(lambda: Project(home.drive + "drive", home=home))
    _must_reject(lambda: Project("NUL.txt", home=home))
    _must_reject(lambda: Project("demo:stream", home=home))
    linked = Project("linked", home=home)
    (home / "duplicate").hardlink_to(linked.directory / "faultbook.db")
    _must_reject(linked.development_ids)
    shared = home / "shared"
    shared.mkdir(mode=0o700)
    parent = home / "replaceable"
    parent.mkdir(mode=0o700)
    for path, grant in ((database, "R"), (shared, "R"), (parent, "(DC)")):
        subprocess.run(
            [system / "icacls.exe", path, "/grant", f"*S-1-1-0:{grant}"],
            check=True,
            stdout=subprocess.PIPE,
        )
    _must_reject(project.development_ids)
    _must_reject(lambda: Project("private", home=home))
    _must_reject(lambda: Project("new", home=shared))
    assert not (shared / "new").exists()
    _must_reject(lambda: Project("new", home=parent / "nested"))
    assert not (parent / "nested").exists()


if __name__ == "__main__":
    with TemporaryDirectory(dir=Path.cwd()) as folder:
        root = Path(folder)
        check_reopen(root)
        check_permissions(root)
        check_command()
    print("Windows private storage, replay and local command checks passed")
