import logging
import sqlite3
from dataclasses import replace
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from faultbook.api.formats import reader_for
from faultbook.api.import_validation import ImportValidation, Job, new_batch, validate_mapping
from faultbook.api.import_validation import JobBusy as JobBusy
from faultbook.api.import_validation import JobStateUnavailable as JobStateUnavailable
from faultbook.api.models import MapImport, Receipt, ReuseMapping, StartImport
from faultbook.ingest.database import ProjectChanged
from faultbook.ingest.storage import ImportRejected
from faultbook.ingest.ui_jobs import ImportLedger, SamplingSelectionConflict, StaleJob
from faultbook.ingest.ui_mappings import SavedMappingStale

_logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 125 * 1024 * 1024
MAX_STAGED_IMPORTS = 4
_IDLE_SECONDS = 15 * 60
_IDLE = ("awaiting_file", "needs_mapping", "ready")


class UnknownJob(ValueError):
    pass


class Jobs:
    def __init__(self, ledger: ImportLedger, staging: Path) -> None:
        self._ledger = ledger
        self._validation = ImportValidation(ledger)
        self._staging = staging
        self._jobs: dict[str, Job] = {}
        self._uncertain: set[str] = set()
        self._ended_workers: set[str] = set()
        self._lock = Lock()

    def start(self, request: StartImport) -> Receipt:
        batch = new_batch(request)
        key = uuid4().hex
        with self._lock:
            for job in tuple(self._jobs.values()):
                if job.receipt.id in self._ended_workers:
                    self._reconcile_worker(job)
                else:
                    self._expire(job)
            if len(self._jobs) >= MAX_STAGED_IMPORTS:
                raise JobBusy
            receipt = Receipt(id=key, status="awaiting_file", split=batch.split)
            path = self._staging / key
            path.mkdir(mode=0o700)
            job = Job(path, batch, receipt, monotonic())
            try:
                self._ledger.start(receipt)
            except (ProjectChanged, StaleJob, sqlite3.Error, OSError):
                self._remove_files(job)
                raise
            self._jobs[key] = job
        return receipt

    def _expire(self, job: Job) -> bool:
        if job.receipt.status not in _IDLE or monotonic() - job.updated_at < _IDLE_SECONDS:
            return False
        expired = replace(job.receipt, status="expired")
        try:
            self._ledger.advance(expired, previous=job.receipt.status)
        except StaleJob:
            return False
        self._drop(job)
        return True

    def _drop(self, job: Job) -> None:
        key = job.receipt.id
        if self._jobs.pop(key, None) is not None:
            self._remove_files(job)
        self._uncertain.discard(key)
        self._ended_workers.discard(key)

    def _remove_files(self, job: Job) -> None:
        try:
            if job.receipt.status == "awaiting_file":
                job.path.rmdir()
            else:
                job.path.unlink(missing_ok=True)
                job.path.parent.rmdir()
        except OSError:
            _logger.warning("Could not remove private import staging")

    def _saved(self, key: str) -> Receipt:
        receipt = self._ledger.get(key)
        if receipt is None:
            raise UnknownJob
        return receipt

    def _get(self, key: str) -> Job:
        job = self._jobs.get(key)
        if job is not None and not self._expire(job):
            return job
        self._saved(key)
        raise JobBusy

    def status(self, key: str) -> Receipt:
        with self._lock:
            job = self._jobs.get(key)
            if job is not None:
                if key in self._ended_workers:
                    return self._reconcile_worker(job)
                self._expire(job)
            uncertain = key in self._uncertain
        if job is not None and uncertain:
            return self._recover(job, rejected=False)
        receipt = self._saved(key)
        return self._validation.restore_details(job, receipt) if job else receipt

    def _advance(self, job: Job, updated: Job) -> Receipt:
        receipt = updated.receipt
        if receipt.issues:
            receipt = self._ledger.record_issues(
                receipt, job.receipt.status, updated.batch, updated.identities
            )
            updated = replace(updated, receipt=receipt)
        else:
            self._ledger.advance(receipt, previous=job.receipt.status)
        if receipt.status == "rejected":
            self._drop(job)
        else:
            self._jobs[receipt.id] = replace(updated, updated_at=monotonic())
        if receipt.status == "ready":
            return self._validation.restore_details(updated, receipt)
        return receipt

    def claim(self, key: str, filename: str) -> Path:
        with self._lock:
            job = self._get(key)
            if job.receipt.status != "awaiting_file":
                raise JobBusy
            path = job.path / filename
            self._advance(
                job, replace(job, path=path, receipt=replace(job.receipt, status="receiving"))
            )
            return path

    def finish_upload(self, key: str, digest: str) -> Receipt:
        with self._lock:
            job = self._get(key)
        try:
            updated = self._validation.upload(job, digest)
        except JobStateUnavailable:
            with self._lock:
                return self._reconcile_worker(job)
        except Exception:
            with self._lock:
                self._abort_worker(job)
            raise
        return self._record_scan(updated)

    def apply_mapping(self, key: str, request: MapImport) -> Receipt:
        with self._lock:
            job = self._get(key)
            batch = job.mapped(request)
            check = self._validation.manual_check(batch)
            validating = replace(job.receipt, status="validating_mapping", issues=())
            self._advance(job, replace(job, receipt=validating))
        try:
            updated = validate_mapping(job, batch, check)
        except Exception:
            with self._lock:
                self._abort_worker(job)
            raise
        return self._record_scan(updated)

    def reuse_mapping(self, key: str, request: ReuseMapping) -> Receipt:
        with self._lock:
            job = self._get(key)
            return self._advance(job, self._validation.reuse(job, request))

    def _record_scan(self, updated: Job) -> Receipt:
        try:
            updated = self._validation.check_rows(updated)
        except JobStateUnavailable:
            with self._lock:
                return self._reconcile_worker(updated)
        with self._lock:
            job = self._get(updated.receipt.id)
            try:
                return self._finish_worker(job, updated)
            except JobStateUnavailable:
                raise
            except Exception:
                self._abort_worker(job)
                raise

    def _abort_worker(self, job: Job) -> None:
        try:
            self._reconcile_worker(job)
        except JobStateUnavailable:
            # Keep the job registered in _ended_workers so the next status/start reconciles it.
            pass
        except (ProjectChanged, StaleJob, sqlite3.Error, OSError):
            self._drop(job)

    def reject_upload(self, key: str, errors: dict[str, int]) -> Receipt:
        with self._lock:
            job = self._get(key)
            receipt = Receipt(id=key, status="rejected", split=job.batch.split, errors=errors)
            return self._finish_worker(job, replace(job, receipt=receipt))

    def _finish_worker(self, job: Job, updated: Job) -> Receipt:
        try:
            return self._advance(job, updated)
        except (OSError, sqlite3.OperationalError):
            return self._reconcile_worker(job)

    def _reconcile_worker(self, job: Job) -> Receipt:
        key = job.receipt.id
        self._ended_workers.add(key)
        try:
            settled = self._ledger.interrupt_worker(key)
        except (OSError, sqlite3.OperationalError):
            raise JobStateUnavailable from None
        if settled.status == "committing":
            self._ended_workers.discard(key)
        else:
            self._drop(job)
        return settled

    def confirm(self, key: str) -> Receipt:
        existing = self.status(key)
        if existing.status in ("complete", "unconfirmed"):
            return existing
        with self._lock:
            job = self._get(key)
            if job.receipt.status != "ready":
                raise JobBusy
            committing = replace(job.receipt, status="committing")
            self._advance(job, replace(job, receipt=committing))
        try:
            complete = self._commit(committing, job)
        except ProjectChanged:
            raise
        except SavedMappingStale:
            self._recover(job, rejected=True, reason="saved_mapping_stale")
            raise
        except SamplingSelectionConflict:
            self._recover(job, rejected=True, reason="sampling_selection_conflict")
            raise
        except Exception as error:
            # The committed receipt is authoritative even if the request lost its response.
            _logger.error("Import confirmation was unavailable (%s)", type(error).__name__)
            return self._recover(job, rejected=isinstance(error, ImportRejected))
        with self._lock:
            self._drop(job)
        return complete

    def _commit(self, receipt: Receipt, job: Job) -> Receipt:
        read = reader_for(job.batch)
        return self._ledger.commit(
            replace(receipt, row_summary=job.row_summary),
            job.batch,
            job.path,
            read,
            mapping_check=job.mapping_check,
        )

    def _recover(self, job: Job, *, rejected: bool, reason: str = "import_rejected") -> Receipt:
        key = job.receipt.id
        try:
            saved = self._saved(key)
            if saved.status == "committing":
                settled = replace(
                    saved,
                    status="rejected" if rejected else "interrupted",
                    errors={reason: 1} if rejected else {},
                )
                self._ledger.advance(settled, previous="committing")
                saved = settled
        except (OSError, sqlite3.Error, StaleJob, UnknownJob):
            with self._lock:
                self._uncertain.add(key)
            return replace(job.receipt, status="unconfirmed")
        with self._lock:
            self._drop(job)
        return saved

    def cancel(self, key: str) -> None:
        with self._lock:
            job = self._jobs.get(key)
            if job is None or self._expire(job):
                if self._saved(key).status in ("expired", "interrupted", "rejected"):
                    return
                raise JobBusy
            if job.receipt.status not in _IDLE:
                raise JobBusy
            self._ledger.cancel(key, previous=job.receipt.status)
            self._drop(job)
