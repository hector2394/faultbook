import os
import signal
import subprocess
import sys
from contextlib import suppress
from selectors import EVENT_READ, DefaultSelector
from tempfile import TemporaryFile
from time import monotonic

from faultbook.ingest.jsonl.reader import MAX_ROW_BYTES, decode_object
from faultbook.ingest.records import Json

TIMEOUT = 60.0


class RunError(RuntimeError):
    """A safe diagnostic with no command, output or workspace details."""


if sys.platform == "win32":
    import _winapi
    import msvcrt
    from collections.abc import Callable
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import ExitStack
    from typing import cast

    import win32event
    import win32job
    import win32process

    def _start_windows(command: list[str], stdin: int, stdout: int, stderr: int) -> tuple[int, int]:
        handles = [msvcrt.get_osfhandle(fd) for fd in (stdin, stdout, stderr)]
        startup = subprocess.STARTUPINFO(
            dwFlags=subprocess.STARTF_USESTDHANDLES,
            hStdInput=handles[0],
            hStdOutput=handles[1],
            hStdError=handles[2],
            lpAttributeList={"handle_list": handles},
        )
        system = os.environ["SYSTEMROOT"]
        env = {"SystemRoot": system, "PATH": os.path.join(system, "System32")}
        with ExitStack() as inherited:
            for handle in handles:
                os.set_handle_inheritable(handle, True)
                inherited.callback(os.set_handle_inheritable, handle, False)
            # Popen closes the thread handle needed to resume a suspended command.
            process, thread, _, _ = _winapi.CreateProcess(
                command[0],
                subprocess.list2cmdline(command),
                None,
                None,
                True,
                win32process.CREATE_SUSPENDED,
                env,
                None,
                startup,
            )
            return process, thread

    def _execute_windows(command: list[str], stdin: int) -> bytes:
        # Assign the suspended process before it can create children outside the job.
        new_job = cast(Callable[[None, None], int], win32job.CreateJobObject)
        job = new_job(None, None)
        # A forced exit can bypass the cleanup after ResumeThread.
        kind = win32job.JobObjectExtendedLimitInformation
        limits = cast(
            dict[str, object],
            win32job.QueryInformationJobObject(job, kind),  # pyright: ignore[reportUnknownMemberType]
        )
        basic = cast(dict[str, int], limits["BasicLimitInformation"])
        basic["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job, kind, limits)  # pyright: ignore[reportUnknownMemberType]
        read, write = os.pipe()
        with (
            open(read, "rb") as output,
            ThreadPoolExecutor(max_workers=1) as pool,
            ExitStack() as cleanup,
        ):
            with open(write, "wb") as writer, open(os.devnull, "wb") as errors:
                process, thread = _start_windows(command, stdin, writer.fileno(), errors.fileno())
                cleanup.callback(_winapi.CloseHandle, process)
                cleanup.callback(_winapi.CloseHandle, thread)
            try:
                win32job.AssignProcessToJobObject(job, process)
            except win32job.error:
                _winapi.TerminateProcess(process, 1)
                raise
            try:
                win32process.ResumeThread(thread)  # pyright: ignore[reportUnknownMemberType]
                deadline = monotonic() + TIMEOUT
                data = pool.submit(output.read, MAX_ROW_BYTES + 1).result(timeout=TIMEOUT)
                if len(data) > MAX_ROW_BYTES:
                    raise RunError("The command returned too much data.")
                remaining = max(0, int(1000 * (deadline - monotonic())))
                if win32event.WaitForSingleObject(process, remaining) != win32event.WAIT_OBJECT_0:
                    raise RunError("The command timed out.")
                if _winapi.GetExitCodeProcess(process):
                    raise RunError("The command exited unsuccessfully.")
                return data
            except TimeoutError:
                raise RunError("The command timed out.") from None
            finally:
                win32job.TerminateJobObject(job, 1)  # pyright: ignore[reportUnknownMemberType]


def _collect(process: subprocess.Popen[bytes]) -> bytes:
    stream = process.stdout
    assert stream is not None
    deadline = monotonic() + TIMEOUT
    result = bytearray()
    with DefaultSelector() as selector:
        selector.register(stream, EVENT_READ)
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise RunError("The command timed out.")
            chunk = os.read(stream.fileno(), 65536)
            if not chunk:
                break
            result.extend(chunk)
            if len(result) > MAX_ROW_BYTES:
                raise RunError("The command returned too much data.")
    try:
        if process.wait(timeout=max(0, deadline - monotonic())):
            raise RunError("The command exited unsuccessfully.")
    except subprocess.TimeoutExpired:
        raise RunError("The command timed out.") from None
    return bytes(result)


def _execute(command: list[str], request: bytes) -> bytes:
    # A seekable input avoids deadlock if the child writes before reading.
    with TemporaryFile() as stream:
        stream.write(request)
        stream.seek(0)
        if sys.platform == "win32":
            try:
                return _execute_windows(command, stream.fileno())
            except win32process.error:
                raise RunError("Could not run the executable.") from None
        with subprocess.Popen(
            command,
            stdin=stream,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={"PATH": os.defpath},
            start_new_session=True,
        ) as process:
            try:
                return _collect(process)
            finally:
                if process.returncode is None:
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)


def attempt(command: list[str], request: bytes) -> dict[str, Json]:
    try:
        result = decode_object(_execute(command, request))
    except OSError:
        raise RunError("Could not run the executable.") from None
    except ValueError:
        raise RunError("Expected one JSON object on stdout.") from None
    outcomes = result.keys() - {"evidence"}
    if (
        outcomes not in ({"response"}, {"error"}, {"missing"})
        or ("response" in result and result["response"] is None)
        or ("missing" in result and result["missing"] is not True)
        or (
            "error" in result and not (isinstance(result["error"], str) and result["error"].strip())
        )
        or not isinstance(result.get("evidence", []), list)
    ):
        raise RunError("Return one response, error or missing result and optional evidence.")
    return result
