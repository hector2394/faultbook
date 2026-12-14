import asyncio
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from subprocess import run
from threading import Event

from fastapi import Request
from pytest import MonkeyPatch, mark

from faultbook.api import upload
from faultbook.api.models import StartImport
from faultbook.api.server import HOST
from faultbook.api.staging import stage_jobs
from faultbook.ingest.project import Project
from faultbook.ingest.ui_jobs import ImportLedger, JobStatus, Receipt
from tests.api.test_ingest import ROW, client, put, start


def test_busy_port_leaves_current_draft_usable_and_prints_no_access_link(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui, socket.create_server((HOST, 0)) as busy:
        job = start(ui)
        assert put(ui, job, ROW).json()["status"] == "ready"
        port = str(busy.getsockname()[1])
        result = run(
            [
                sys.executable,
                "-m",
                "faultbook.api",
                "--home",
                str(tmp_path),
                "--project",
                "trial",
                "--port",
                port,
            ],
            capture_output=True,
            timeout=10,
        )
        assert result.returncode != 0
        assert f"Could not listen on http://{HOST}:{port}".encode() in result.stderr
        assert ui.get(job).json()["status"] == "ready"
        assert ui.post(job + "/confirm").json()["summary"]["new"] == 1
        assert b"#access=" not in result.stdout + result.stderr


@mark.parametrize("status", ["receiving", "rejected"])
def test_other_requests_progress_while_upload_waits_for_ledger(
    tmp_path: Path, monkeypatch: MonkeyPatch, status: JobStatus
) -> None:
    waiting, resume = Event(), Event()
    advance = ImportLedger.advance

    def delayed(ledger: ImportLedger, receipt: Receipt, *, previous: JobStatus) -> None:
        if receipt.status == status:
            waiting.set()
            assert resume.wait(timeout=5), "The upload blocked an unrelated request"
        advance(ledger, receipt, previous=previous)

    monkeypatch.setattr(ImportLedger, "advance", delayed)
    monkeypatch.setattr(upload, "MAX_UPLOAD_BYTES", 1)
    with client(Project("trial", home=tmp_path)) as ui, ThreadPoolExecutor(1) as pool:
        job = start(ui)
        uploading = pool.submit(put, ui, job, ROW)
        try:
            assert waiting.wait(timeout=5)
            assert ui.get("/api/items").json() == {"items": []}
        finally:
            resume.set()
        assert uploading.result(timeout=5).json()["errors"] == {"upload_too_large": 1}
        assert ui.get(job).json()["status"] == "rejected"


def test_cancelled_claim_settles_receipt(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    with stage_jobs(Project("trial", home=tmp_path)) as jobs:
        key = jobs.start(StartImport(source="synthetic")).id
        request = Request(
            {"type": "http", "headers": [(b"content-type", b"application/octet-stream")]}
        )
        claim = jobs.claim

        async def cancel_claim() -> Receipt:
            loop = asyncio.get_running_loop()
            task = asyncio.create_task(upload.receive_file(request, jobs, key))

            def claimed(job: str, filename: str) -> Path:
                path = claim(job, filename)
                loop.call_soon_threadsafe(task.cancel)
                return path

            monkeypatch.setattr(jobs, "claim", claimed)
            return await task

        receipt = asyncio.run(cancel_claim())
        assert receipt.errors == {"upload_interrupted": 1}
        assert jobs.status(key).status == "rejected"
