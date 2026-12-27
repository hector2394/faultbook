import asyncio
import hashlib
import sys
from collections.abc import Generator
from contextlib import contextmanager
from io import BufferedWriter
from pathlib import Path
from urllib.parse import unquote

from fastapi import HTTPException, Request
from fastapi.concurrency import contextmanager_in_threadpool
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from faultbook import _windows
from faultbook.api.jobs import MAX_UPLOAD_BYTES, Jobs
from faultbook.api.models import Receipt
from faultbook.ingest.jsonl.reader import JsonlError

_UPLOAD_TIMEOUT_SECONDS = 120
_FALLBACK_FILENAME = "upload.jsonl"


async def receive_file(request: Request, jobs: Jobs, key: str) -> Receipt:
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "expected_binary_upload")
    filename = _filename(request.headers.get("x-filename", ""))
    claim = asyncio.create_task(run_in_threadpool(jobs.claim, key, filename))
    try:
        path = await asyncio.shield(claim)
        async with asyncio.timeout(_UPLOAD_TIMEOUT_SECONDS):
            digest = await _save_stream(request, path)
        return await run_in_threadpool(jobs.finish_upload, key, digest)
    except _OversizedUpload:
        reason = "upload_too_large"
    except (TimeoutError, ClientDisconnect, asyncio.CancelledError):
        reason = "upload_interrupted"
    except (OSError, JsonlError):
        reason = "file_unavailable"
    # Cancellation can race with the worker. Reject only a claim that succeeded.
    await claim
    return await asyncio.shield(run_in_threadpool(jobs.reject_upload, key, {reason: 1}))


def _filename(header: str) -> str:
    try:
        name = unquote(header, errors="strict")
    except UnicodeError:
        return _FALLBACK_FILENAME
    if (
        0 < len(name.encode("utf-8")) <= 255
        and name not in {".", ".."}
        and "/" not in name
        and "\\" not in name
        and (sys.platform != "win32" or _windows.valid_name(name))
        and name.isprintable()
    ):
        return name
    return _FALLBACK_FILENAME


class _OversizedUpload(ValueError):
    pass


@contextmanager
def _upload_file(path: Path) -> Generator[BufferedWriter]:
    with path.open("xb") as file:
        yield file


async def _save_stream(request: Request, path: Path) -> str:
    digest = hashlib.sha256()
    remaining = MAX_UPLOAD_BYTES
    async with contextmanager_in_threadpool(_upload_file(path)) as file:
        async for part in request.stream():
            remaining -= len(part)
            if remaining < 0:
                raise _OversizedUpload
            digest.update(part)
            await run_in_threadpool(file.write, part)
    return digest.hexdigest()
