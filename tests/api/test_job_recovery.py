import json
import os
import sqlite3
import stat
import sys
from contextlib import closing
from pathlib import Path
from subprocess import PIPE, Popen
from time import monotonic, sleep

from pytest import MonkeyPatch, mark

from faultbook.api import jobs, staging
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch
from faultbook.ingest.storage import Reader
from faultbook.ingest.ui_jobs import ImportLedger, JobStatus, Receipt, StageStamp
from faultbook.ingest.ui_mappings import MappingCheck
from tests.api.test_ingest import MAPPING, ROW, client, put, start


def test_staging_accepts_unsigned_windows_volume_and_file_ids(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    project = Project("trial", home=tmp_path)
    original = Path.lstat

    def large_identifiers(path: Path) -> os.stat_result:
        info = original(path)
        if not path.name.startswith(".ui-imports-"):
            return info
        fields = list(info)
        fields[stat.ST_DEV] = 2**64 - 1
        fields[stat.ST_INO] = 2**63
        return os.stat_result(fields)

    monkeypatch.setattr(Path, "lstat", large_identifiers)
    with staging.stage_jobs(project), project.ui_database.read_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM ui_import_staging").fetchone() == (1,)
    with project.ui_database.read_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM ui_import_staging").fetchone() == (0,)


def test_completed_receipt_is_exact_after_restart_and_replay_is_safe(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as before:
        job = start(before)
        assert put(before, job, ROW).json()["status"] == "ready"
        confirmed = before.post(job + "/confirm").json()
        assert confirmed["status"] == "complete" and confirmed["summary"]["new"] == 1

    with client(Project("trial", home=tmp_path)) as after:
        assert after.get(job).json() == confirmed
        assert after.post(job + "/confirm").json() == confirmed
        assert len(after.get("/api/items").json()["items"]) == 1
        duplicate = start(after)
        assert put(after, duplicate, ROW, name="renamed.jsonl").json()["status"] == "ready"
        assert after.post(duplicate + "/confirm").json()["summary"]["replay"] is True
        assert len(after.get("/api/items").json()["items"]) == 1


def test_restart_interruption_cannot_confirm_or_reveal_a_staged_draft(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as before:
        job = start(before)
        assert (
            put(before, job, dict(ROW, result="Withheld synthetic value")).json()["status"]
            == "ready"
        )

    project = Project("trial", home=tmp_path)
    with client(project) as after:
        receipt = after.get(job).json()
        assert receipt["status"] == "interrupted" and receipt["summary"] is None
        assert "Withheld synthetic value" not in json.dumps(receipt)
        assert after.post(job + "/confirm").status_code == 409
        assert after.get("/api/items").json() == {"items": []}
        assert list((project.directory / "raw").iterdir()) == []


def test_new_launch_fences_live_old_launch_without_removing_staged_file(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as previous:
        job = start(previous)
        assert put(previous, job, ROW).json()["status"] == "ready"
        (staged,) = project.directory.glob(".ui-imports-*/*/sample.jsonl")
        with client(Project("trial", home=tmp_path)) as fresh:
            assert fresh.get(job).json()["status"] == "interrupted"
            assert previous.post(job + "/confirm").status_code == 409
            assert staged.is_file()
            assert fresh.get("/api/items").json() == {"items": []}


def test_expired_draft_differs_from_interrupted_and_unknown(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    seconds = [0.0]
    monkeypatch.setattr(jobs, "monotonic", lambda: seconds[0])
    with client(Project("trial", home=tmp_path)) as ui:
        expiring = start(ui)
        assert put(ui, expiring, ROW).json()["status"] == "ready"
        seconds[0] += 3600
        assert ui.get(expiring).json()["status"] == "expired"
        assert ui.get("/api/imports/" + "f" * 32).status_code == 404
        assert ui.post(expiring + "/confirm").status_code == 409
        assert ui.get("/api/items").json() == {"items": []}
    with client(Project("trial", home=tmp_path)) as after:
        assert after.get(expiring).json()["status"] == "expired"


def test_data_and_receipt_roll_back_together_on_failed_receipt_write(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    database = project.directory / "faultbook.db"
    with client(project) as before:
        job = start(before)
        assert put(before, job, ROW).json()["status"] == "ready"
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("""
                CREATE TRIGGER synthetic_receipt_fault BEFORE UPDATE ON ui_import_receipts
                WHEN NEW.status='complete'
                BEGIN SELECT RAISE(ABORT,'Synthetic receipt write failure'); END
            """)
        rejected = before.post(job + "/confirm").json()
        assert rejected["status"] == "rejected" and rejected["summary"] is None
        assert before.get("/api/items").json() == {"items": []}
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DROP TRIGGER synthetic_receipt_fault")
    with client(Project("trial", home=tmp_path)) as after:
        assert after.get(job).json() == rejected
        fresh = start(after)
        assert put(after, fresh, ROW).json()["status"] == "ready"
        assert after.post(fresh + "/confirm").json()["summary"]["new"] == 1
        assert len(after.get("/api/items").json()["items"]) == 1


def test_unconfirmed_reply_recovers_to_exact_durable_commit(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    project = Project("trial", home=tmp_path)
    commit = ImportLedger.commit
    get = ImportLedger.get
    committed = False

    def commit_then_lose(
        ledger: ImportLedger,
        receipt: Receipt,
        batch: Batch,
        path: Path,
        read: Reader,
        *,
        mapping_check: MappingCheck | None = None,
    ) -> Receipt:
        nonlocal committed
        commit(ledger, receipt, batch, path, read, mapping_check=mapping_check)
        committed = True
        raise RuntimeError("Synthetic lost reply")

    def get_while_unavailable(ledger: ImportLedger, key: str) -> Receipt | None:
        if committed:
            raise sqlite3.OperationalError("Synthetic status read unavailable")
        return get(ledger, key)

    with client(project) as before:
        job = start(before)
        assert put(before, job, ROW).json()["status"] == "ready"
        with monkeypatch.context() as patch:
            patch.setattr(ImportLedger, "commit", commit_then_lose)
            patch.setattr(ImportLedger, "get", get_while_unavailable)
            uncertain = before.post(job + "/confirm").json()
            assert uncertain["status"] == "unconfirmed" and uncertain["summary"] is None
            assert before.get(job).json()["status"] == "unconfirmed"
        exact = before.get(job).json()
        assert exact["status"] == "complete" and exact["summary"]["new"] == 1
        assert before.post(job + "/confirm").json() == exact
        assert len(before.get("/api/items").json()["items"]) == 1
    with client(Project("trial", home=tmp_path)) as after:
        assert after.get(job).json() == exact


def test_status_is_readable_while_an_unrelated_writer_owns_the_lock(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        job = start(ui)
        assert put(ui, job, ROW).json()["status"] == "ready"
        with closing(sqlite3.connect(project.directory / "faultbook.db")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            assert ui.get(job).json()["status"] == "ready"


@mark.parametrize("during_mapping", [False, True])
def test_finished_worker_releases_slot_after_transient_receipt_lock(
    tmp_path: Path, monkeypatch: MonkeyPatch, during_mapping: bool
) -> None:
    project = Project("trial", home=tmp_path)
    original_advance = ImportLedger.advance
    with client(project) as ui:
        if during_mapping:
            result = ui.post("/api/imports", json={"source": "synthetic"}).json()
            job = f"/api/imports/{result['id']}"
            assert put(ui, job, ROW).json()["status"] == "needs_mapping"
        else:
            job = start(ui)

        def locked_ready(ledger: ImportLedger, receipt: Receipt, **kwargs: JobStatus) -> None:
            if receipt.status == "ready":
                raise sqlite3.OperationalError("Synthetic temporary write lock")
            original_advance(ledger, receipt, previous=kwargs["previous"])

        def locked_interruption(ledger: ImportLedger, key: str) -> Receipt:
            raise sqlite3.OperationalError("Synthetic transient reconciliation lock")

        with monkeypatch.context() as patch:
            patch.setattr(ImportLedger, "advance", locked_ready)
            patch.setattr(ImportLedger, "interrupt_worker", locked_interruption, raising=False)
            result = (
                ui.post(job + "/mapping", json={"template": ROW, "mapping": MAPPING})
                if during_mapping
                else put(ui, job, ROW)
            )
            assert result.status_code == 503
        assert ui.get(job).json()["status"] == "interrupted"
        assert ui.get("/api/items").json() == {"items": []}
        available = [start(ui) for _ in range(4)]
        assert len(set(available)) == 4


def test_abrupt_exit_reclaims_only_registered_inactive_staging(tmp_path: Path) -> None:
    code = """
import sys
from pathlib import Path
from subprocess import PIPE, Popen
from time import monotonic, sleep

from tests.api.test_ingest import MAPPING, ROW, client, put, start
from faultbook.ingest.project import Project

home = Path(sys.argv[1])
with client(Project("trial", home=home)) as ui:
    job = start(ui)
    assert put(ui, job, ROW).json()["status"] == "ready"
    (home / "worker-ready").write_text(job, encoding="utf-8")
    sys.stdin.buffer.read()
"""
    with Popen([sys.executable, "-c", code, str(tmp_path)], stdin=PIPE) as worker:
        marker = tmp_path / "worker-ready"
        try:
            deadline = monotonic() + 8
            while not marker.is_file() and worker.poll() is None and monotonic() < deadline:
                sleep(0.025)
            assert marker.is_file()
            job = marker.read_text(encoding="utf-8")
            (orphan,) = (tmp_path / "trial").glob(".ui-imports-*/*/sample.jsonl")
        finally:
            if worker.poll() is None:
                worker.kill()
            worker.wait(timeout=5)
    assert orphan.is_file()
    project = Project("trial", home=tmp_path)
    unmanaged = project.directory / ".ui-imports-untested"
    unmanaged.mkdir()
    witness = unmanaged / "Keep this.txt"
    witness.write_text("unregistered synthetic data", encoding="utf-8")
    with client(project) as fresh:
        assert fresh.get(job).json()["status"] == "interrupted"
        assert not orphan.parent.parent.exists()
        assert witness.read_text(encoding="utf-8") == "unregistered synthetic data"
        assert fresh.get("/api/items").json() == {"items": []}


def test_reclaim_skips_expected_directory_when_lease_identity_disagrees(tmp_path: Path) -> None:
    root = tmp_path / "synthetic-project"
    root.mkdir(mode=0o700)
    stage = root / ".ui-imports-untested"
    stage.mkdir(mode=0o700)
    (stage / ".lease").touch(mode=0o600)
    job = stage / ("a" * 32)
    job.mkdir(mode=0o700)
    witness = job / "synthetic.jsonl"
    witness.write_text("synthetic staged bytes", encoding="utf-8")
    info = stage.lstat()
    lease = (stage / ".lease").lstat()
    stamp = StageStamp(
        name=stage.name,
        device=info.st_dev,
        inode=info.st_ino,
        lease_device=lease.st_dev,
        lease_inode=lease.st_ino + 1,
    )
    assert staging.reclaim_owned_stage(root, stamp) is False
    assert witness.read_text(encoding="utf-8") == "synthetic staged bytes"


def test_apply_mapping_exception_releases_staging_slot(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    def boom(*_: object) -> object:
        raise RecursionError("nested mapping failure")

    monkeypatch.setattr(jobs, "validate_mapping", boom)
    with client(Project("trial", home=tmp_path)) as ui:
        for _ in range(jobs.MAX_STAGED_IMPORTS + 1):
            created = ui.post("/api/imports", json={"source": "synthetic"})
            assert created.status_code == 201
            job = f"/api/imports/{created.json()['id']}"
            assert put(ui, job, ROW).json()["status"] == "needs_mapping"
            response = ui.post(job + "/mapping", json={"template": ROW, "mapping": MAPPING})
            assert response.status_code == 422
            assert ui.get(job).json()["status"] == "interrupted"


def test_finish_upload_unexpected_exception_releases_staging_slot(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    from pytest import raises

    def boom(*_: object) -> object:
        raise RuntimeError("unexpected scan error")

    monkeypatch.setattr(jobs.ImportValidation, "upload", boom)
    with client(Project("trial", home=tmp_path)) as ui:
        for _ in range(jobs.MAX_STAGED_IMPORTS + 1):
            job = start(ui)
            with raises(RuntimeError, match="unexpected scan error"):
                put(ui, job, ROW)
            assert ui.get(job).json()["status"] == "interrupted"
