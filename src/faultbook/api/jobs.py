import logging
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from faultbook.api.formats import Scan, check_saved_mapping, reader_for, scan_jsonl, scan_upload
from faultbook.api.models import ImportFormat, MapImport, Receipt, ReuseMapping, StartImport
from faultbook.ingest.database import ProjectChanged
from faultbook.ingest.jsonl import ADAPTER
from faultbook.ingest.jsonl.diagnostics import MappingIssue
from faultbook.ingest.jsonl.mapping import confirm_mapping
from faultbook.ingest.jsonl.pointers import Problem
from faultbook.ingest.jsonl.reader import JsonlError
from faultbook.ingest.records import Batch, Json
from faultbook.ingest.storage import ImportRejected
from faultbook.ingest.ui_jobs import ImportLedger, SamplingSelectionConflict, StaleJob
from faultbook.ingest.ui_mappings import (
    MappingCheck,
    SavedMapping,
    SavedMappingStale,
    SourceMapping,
)

_logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 125 * 1024 * 1024
MAX_STAGED_IMPORTS = 4
_IDLE_SECONDS = 15 * 60
_IDLE = ("awaiting_file", "needs_mapping", "ready")


@dataclass(frozen=True)
class Job:
    path: Path
    batch: Batch
    receipt: Receipt
    updated_at: float
    mapping_check: MappingCheck | None = None


class JobBusy(ValueError):
    pass


class UnknownJob(ValueError):
    pass


class JobStateUnavailable(ValueError):
    pass


class Jobs:
    def __init__(self, ledger: ImportLedger, staging: Path) -> None:
        self._ledger = ledger
        self._staging = staging
        self._jobs: dict[str, Job] = {}
        self._uncertain: set[str] = set()
        self._ended_workers: set[str] = set()
        self._lock = Lock()

    def start(self, request: StartImport) -> Receipt:
        options = request.mapping
        if (request.template is None) != (options is None):
            raise Problem("invalid_mapping")
        mapping = (
            confirm_mapping(request.template, options.model_dump(exclude_none=True)).to_dict()
            if request.template is not None and options is not None
            else None
        )
        batch = _new_batch(request, mapping)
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
        suggestion = job.receipt.saved_mapping if job is not None else None
        if receipt.status == "needs_mapping" and job is not None and suggestion is not None:
            current = self._source_mapping(job.batch.source)
            if current is not None and current.revision == suggestion.revision:
                return replace(receipt, saved_mapping=suggestion)
        return receipt

    def _source_mapping(self, source: str) -> SourceMapping | None:
        try:
            return self._ledger.source_mapping(source)
        except (OSError, sqlite3.OperationalError):
            raise JobStateUnavailable from None

    def _manual_check(self, source: str) -> MappingCheck:
        try:
            return MappingCheck(self._ledger.source_revision(source))
        except (OSError, sqlite3.OperationalError):
            raise JobStateUnavailable from None

    def _advance(self, job: Job, receipt: Receipt, *, batch: Batch | None = None) -> None:
        self._ledger.advance(receipt, previous=job.receipt.status)
        self._jobs[receipt.id] = replace(
            job,
            batch=job.batch if batch is None else batch,
            receipt=receipt,
            updated_at=monotonic(),
        )

    def claim(self, key: str, filename: str) -> Path:
        with self._lock:
            job = self._get(key)
            if job.receipt.status != "awaiting_file":
                raise JobBusy
            path = job.path / filename
            self._advance(replace(job, path=path), replace(job.receipt, status="receiving"))
            return path

    def finish_upload(self, key: str, digest: str) -> Receipt:
        with self._lock:
            job = self._get(key)
            try:
                check = (
                    self._manual_check(job.batch.source)
                    if job.batch.mapping is not None and job.batch.split == "development"
                    else None
                )
            except JobStateUnavailable:
                return self._reconcile_worker(job)
        result = scan_upload(job.path, replace(job.batch, file_fingerprint=digest))
        if result.errors:
            return self.reject_upload(
                key, result.errors, rows=result.rows, format=result.format, issues=result.issues
            )
        try:
            suggestion = self._compare_saved_mapping(job.path, result)
        except JobStateUnavailable:
            with self._lock:
                return self._reconcile_worker(job)
        return self._record_scan(
            key, result, suggestion=suggestion, check=check if result.format == "jsonl" else None
        )

    def _compare_saved_mapping(self, path: Path, result: Scan) -> SavedMapping | None:
        if (
            result.format != "jsonl"
            or result.batch.mapping is not None
            or result.batch.split != "development"
        ):
            return None
        saved = self._source_mapping(result.batch.source)
        return check_saved_mapping(path, result.batch, saved) if saved is not None else None

    def apply_mapping(self, key: str, request: MapImport) -> Receipt:
        mapping = confirm_mapping(request.template, request.mapping.model_dump(exclude_none=True))
        with self._lock:
            job = self._get(key)
            if job.receipt.status != "needs_mapping":
                raise JobBusy
            check = (
                self._manual_check(job.batch.source) if job.batch.split == "development" else None
            )
            self._advance(job, replace(job.receipt, status="validating_mapping"))
        try:
            result = scan_jsonl(job.path, replace(job.batch, mapping=mapping.to_dict()))
        except (JsonlError, OSError):
            return self.reject_upload(key, {"file_unavailable": 1}, format="jsonl")
        if "file_changed" in result.errors:
            return self.reject_upload(key, {"file_changed": 1}, format="jsonl")
        return self._record_scan(key, result, check=check)

    def reuse_mapping(self, key: str, request: ReuseMapping) -> Receipt:
        with self._lock:
            job = self._get(key)
            if job.receipt.status != "needs_mapping" or job.batch.split != "development":
                raise JobBusy
            current = self._source_mapping(job.batch.source)
            offered = job.receipt.saved_mapping
            if (
                offered is None
                or current is None
                or request.saved_revision != offered.revision
                or request.saved_revision != current.revision
            ):
                raise SavedMappingStale
            if not offered.compatible:
                raise JobBusy
            ready = replace(job.receipt, status="ready", saved_mapping=None)
            batch = replace(job.batch, mapping=current.mapping.to_dict())
            check = MappingCheck(current.revision, reused=True)
            self._advance(replace(job, mapping_check=check), ready, batch=batch)
            return ready

    def _record_scan(
        self,
        key: str,
        result: Scan,
        *,
        suggestion: SavedMapping | None = None,
        check: MappingCheck | None = None,
    ) -> Receipt:
        needs_mapping = result.format == "jsonl" and (result.batch.mapping is None or result.errors)
        receipt = Receipt(
            id=key,
            status="needs_mapping" if needs_mapping else "ready",
            split=result.batch.split,
            rows=result.rows,
            format=result.format,
            errors=result.errors,
            saved_mapping=suggestion,
            mapping_reuse_unavailable=result.reuse_unavailable,
            issues=result.issues,
        )
        with self._lock:
            job = self._get(key)
            try:
                self._advance(replace(job, mapping_check=check), receipt, batch=result.batch)
            except (OSError, sqlite3.OperationalError):
                return self._reconcile_worker(job)
        return receipt

    def reject_upload(
        self,
        key: str,
        errors: dict[str, int],
        *,
        rows: int = 0,
        format: ImportFormat | None = None,
        issues: tuple[MappingIssue, ...] = (),
    ) -> Receipt:
        with self._lock:
            job = self._get(key)
            receipt = Receipt(
                id=key,
                status="rejected",
                split=job.batch.split,
                rows=rows,
                errors=errors,
                issues=issues,
                format=format,
            )
            try:
                self._ledger.advance(receipt, previous=job.receipt.status)
            except (OSError, sqlite3.OperationalError):
                return self._reconcile_worker(job)
            self._drop(job)
        return receipt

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
            self._advance(job, committing)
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
            receipt, job.batch, job.path, read, mapping_check=job.mapping_check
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


def _new_batch(request: StartImport, mapping: dict[str, Json] | None) -> Batch:
    selection = request.selection
    return Batch(
        source=request.source,
        adapter=ADAPTER,
        mapping=mapping,
        split=request.split,
        origin=request.origin,
        versions=request.versions.model_dump(exclude_none=True) if request.versions else {},
        selection=(
            {**selection.model_dump(exclude_none=True), "verification": "owner_declared"}
            if selection is not None
            else None
        ),
    )
