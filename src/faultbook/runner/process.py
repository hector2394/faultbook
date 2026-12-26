import os
import signal
import subprocess
from contextlib import suppress
from selectors import EVENT_READ, DefaultSelector
from tempfile import TemporaryFile
from time import monotonic

from faultbook.ingest.jsonl.reader import MAX_ROW_BYTES, decode_object
from faultbook.ingest.records import Json

TIMEOUT = 60.0


class RunError(RuntimeError):
    """A safe diagnostic with no command, output or workspace details."""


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
