"""Limit SQL execution and conversion independently of the batch process."""

import json
import os
import subprocess
import sys
from pathlib import Path
from time import monotonic
from typing import Any

_SOURCE = Path(__file__).resolve().parents[1]
_START = "import sys; sys.path.insert(0,sys.argv[1]); from dataset.query_worker import main; main()"
_SAMPLE_SECONDS = 0.05


class WorkerError(Exception):
    """The worker was interrupted or could not return a result."""


def execute_query(
    database: Path, sql: str, max_rows: int, seconds: float, memory_bytes: int
) -> dict[str, Any]:
    request = json.dumps([str(database), sql, max_rows]).encode()
    deadline = monotonic() + seconds
    with subprocess.Popen(
        [sys.executable, "-I", "-c", _START, str(_SOURCE)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={"OPENBLAS_NUM_THREADS": "1"},
    ) as worker:
        try:
            output = _receive(worker, request, deadline, memory_bytes)
        finally:
            if worker.poll() is None:
                worker.kill()
                worker.wait()
        if worker.returncode:
            raise WorkerError("Query failed")
        return json.loads(output)


def _receive(
    worker: subprocess.Popen[bytes], request: bytes | None, deadline: float, memory_bytes: int
) -> bytes:
    while (remaining := deadline - monotonic()) > 0:
        if _resident_bytes(worker.pid) > memory_bytes:
            raise WorkerError("Query exceeded memory budget")
        try:
            output, _ = worker.communicate(request, timeout=min(remaining, _SAMPLE_SECONDS))
        except subprocess.TimeoutExpired:
            request = None
        else:
            if monotonic() <= deadline:
                return output
            break
    raise WorkerError("Query exceeded deadline")


def _resident_bytes(pid: int) -> int:
    try:
        if sys.platform == "linux":
            pages = Path(f"/proc/{pid}/statm").read_text().split()
            return int(pages[1]) * os.sysconf("SC_PAGE_SIZE")
        result = subprocess.run(
            ["/bin/ps", "-o", "rss=", "-p", str(pid)], capture_output=True, timeout=0.5
        )
        if result.returncode == 1 and not result.stdout.strip():
            return 0
        result.check_returncode()
        return int(result.stdout) * 1024
    except FileNotFoundError:
        # A query may finish just before its process is sampled.
        if sys.platform == "linux" and not Path(f"/proc/{pid}").exists():
            return 0
        raise WorkerError("Cannot check query memory") from None
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        raise WorkerError("Cannot check query memory") from None
