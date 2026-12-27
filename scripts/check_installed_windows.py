"""Exercise a Windows installation from a disposable workspace outside the checkout."""

import os
import secrets
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from faultbook.api.items import list_items
from faultbook.api.models import StartImport
from faultbook.api.staging import stage_jobs
from faultbook.ingest.jsonl.mapping import ADAPTER, confirm_mapping
from faultbook.ingest.jsonl.reader import file_reader
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch
from faultbook.runner import process

if sys.platform == "win32":
    from collections.abc import Generator
    from contextlib import contextmanager

    import ntsecuritycon
    import win32api
    import win32con
    import win32event
    import win32file
    import win32net
    import win32netcon
    import win32security


def account_check_requested(args: list[str]) -> bool:
    if not args:
        return False
    if args != ["--check-second-account"]:
        raise SystemExit("Expected --check-second-account or no arguments")
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        raise RuntimeError("The account test requires a disposable GitHub runner")
    return True


def check_reopen(home: Path, *, check_account: bool = False) -> None:
    os.environ["HOME"] = str(home)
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
    if sys.platform == "win32" and check_account:
        check_other_account(reopened, copies)
    check_rerun(reopened, samples / "meter.py")
    for copy in copies:
        copy.chmod(stat.S_IWRITE)
        copy.write_bytes(b"damaged")
    _must_reject(lambda: reopened.import_file(batch, sources[0], file_reader(batch)))


def check_rerun(project: Project, program: Path) -> None:
    key = list_items(project).items[0].id
    executable = Path(sys.executable).with_name(
        "faultbook.exe" if sys.platform == "win32" else "faultbook"
    )
    args = [
        "run",
        "--project",
        "demo",
        "--home",
        str(project.directory.parent),
        "--item",
        key,
        "--",
        sys.executable,
        "-I",
    ]
    result = subprocess.run(
        [executable, *args, program], input=b"RUN\n", stdout=subprocess.PIPE, timeout=30, check=True
    )
    assert b"Saved run-" in result.stdout and len(project.development_ids()) == 7
    if sys.platform == "win32":
        for mode in ("timeout", "forced"):
            check_shutdown(project.directory, args, mode)
            assert len(project.development_ids()) == 7


if sys.platform == "win32":

    def check_shutdown(home: Path, args: list[str], mode: str) -> None:
        # Exit the Python runner itself to bypass normal cleanup.
        runner = """
import io, os, sys, threading
from faultbook.cli import main
from faultbook.runner import process
def stop():
    os.read(0, 1)
    os._exit(51)
if sys.argv[1] == 'forced':
    threading.Thread(target=stop, daemon=True).start()
else:
    process.TIMEOUT = 5
sys.stdin = io.StringIO('RUN\\n')
main(sys.argv[2:])
"""
        tree = """
import os, subprocess, sys
from pathlib import Path
child = subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(25)'])
marker = Path(sys.argv[1])
draft = marker.with_suffix('.tmp')
draft.write_text(f'{os.getpid()} {child.pid}', encoding='ascii')
draft.rename(marker)
child.wait()
"""
        marker = home / mode
        command = [sys.executable, "-I", "-c", runner, mode, *args, "-c", tree, str(marker)]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as parent:
            deadline = monotonic() + 15
            while not marker.is_file() and parent.poll() is None and monotonic() < deadline:
                sleep(0.05)
            handles = [
                win32api.OpenProcess(win32con.SYNCHRONIZE, False, int(pid))
                for pid in marker.read_text(encoding="ascii").split()
            ]
            _, error = parent.communicate(b"x", timeout=12)
            if mode == "forced":
                assert parent.returncode == 51
            else:
                assert parent.returncode == 2 and b"timed out" in error
            assert len(handles) == 2
            for handle in handles:
                assert win32event.WaitForSingleObject(handle, 3000) == win32event.WAIT_OBJECT_0

    def check_other_account(project: Project, copies: list[Path]) -> None:
        with stage_jobs(project) as jobs:
            staged = jobs.claim(jobs.start(StartImport(source="meter")).id, "upload.jsonl")
            staged.write_bytes(b"synthetic upload")
            control = project.directory.parent / "control.txt"
            control.write_bytes(b"public fixture")
            grant(control, "R")
            with temporary_user():
                assert control.read_bytes() == b"public fixture"
                for path in (project.directory / "faultbook.db", *copies, staged):
                    check_denied(path)
        print("Second account denied read and replacement of private files")

    def check_denied(path: Path) -> None:
        share = win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE
        for access in (
            ntsecuritycon.FILE_READ_DATA,
            ntsecuritycon.FILE_WRITE_DATA,
            ntsecuritycon.FILE_APPEND_DATA,
            win32con.DELETE,
        ):
            try:
                handle = win32file.CreateFile(
                    str(path), access, share, None, win32con.OPEN_EXISTING, 0, None
                )
            except win32file.error as exc:
                assert exc.winerror == 5
            else:
                handle.Close()
                raise AssertionError("A second user could open a private file")

    @contextmanager
    def temporary_user() -> Generator[None]:
        name = "fb" + secrets.token_hex(7)
        password = secrets.token_urlsafe(32) + "aA1!"
        user = {
            "name": name,
            "password": password,
            "priv": win32netcon.USER_PRIV_USER,
            "flags": win32netcon.UF_SCRIPT | win32netcon.UF_NORMAL_ACCOUNT,
        }
        win32net.NetUserAdd(None, 1, user)  # pyright: ignore[reportUnknownMemberType, reportArgumentType]
        try:
            token = win32security.LogonUser(
                name,
                ".",
                password,
                win32con.LOGON32_LOGON_INTERACTIVE,
                win32con.LOGON32_PROVIDER_DEFAULT,
            )
            win32security.ImpersonateLoggedOnUser(int(token))
            try:
                yield
            finally:
                win32security.RevertToSelf()
                token.Close()
        finally:
            win32net.NetUserDel(None, name)  # pyright: ignore[reportArgumentType]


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
    ):
        if expected == "timed out":
            process.TIMEOUT = 1.5
        try:
            process.attempt([*command, code], b"")
        except process.RunError as error:
            assert expected in str(error)
        else:
            raise AssertionError("An invalid command result was accepted")


def grant(path: Path, rights: str) -> None:
    icacls = Path(os.environ["SYSTEMROOT"]) / "System32/icacls.exe"
    subprocess.run(
        [icacls, path, "/grant", f"*S-1-1-0:{rights}"], check=True, stdout=subprocess.PIPE
    )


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
    grant(database, "R")
    grant(shared, "R")
    grant(parent, "(DC)")
    _must_reject(project.development_ids)
    _must_reject(lambda: Project("private", home=home))
    _must_reject(lambda: Project("new", home=shared))
    assert not (shared / "new").exists()
    _must_reject(lambda: Project("new", home=parent / "nested"))
    assert not (parent / "nested").exists()


if __name__ == "__main__":
    check_account = account_check_requested(sys.argv[1:])
    with TemporaryDirectory(dir=Path.cwd()) as folder:
        root = Path(folder)
        check_reopen(root, check_account=check_account)
        check_permissions(root)
        check_command()
    print("Windows private storage, replay and local command checks passed")
