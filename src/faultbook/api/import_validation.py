import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Self

from faultbook.api.formats import Scan, check_saved_mapping, scan_jsonl, scan_upload
from faultbook.api.models import MapImport, Receipt, ReuseMapping, StartImport
from faultbook.ingest.jsonl import ADAPTER
from faultbook.ingest.jsonl.diagnostics import IdentityKeys
from faultbook.ingest.jsonl.duplicates import RowSummary
from faultbook.ingest.jsonl.mapping import confirm_mapping
from faultbook.ingest.jsonl.pointers import Problem
from faultbook.ingest.jsonl.reader import JsonlError
from faultbook.ingest.records import Batch, Json
from faultbook.ingest.ui_jobs import ImportLedger
from faultbook.ingest.ui_mappings import (
    MappingCheck,
    SavedMapping,
    SavedMappingStale,
    SourceMapping,
    metadata_overlaps,
)


class JobBusy(ValueError):
    pass


class JobStateUnavailable(ValueError):
    pass


def _confirmed_mapping(request: MapImport) -> dict[str, Json]:
    mapping = confirm_mapping(request.template, request.mapping.model_dump(exclude_none=True))
    if metadata_overlaps(mapping):
        raise Problem("ambiguous_mapping")
    return mapping.to_dict()


def new_batch(request: StartImport) -> Batch:
    options = request.mapping
    if (request.template is None) != (options is None):
        raise Problem("invalid_mapping")
    selection = request.selection
    return Batch(
        source=request.source,
        adapter=ADAPTER,
        mapping=(
            _confirmed_mapping(MapImport(template=request.template, mapping=options))
            if request.template is not None and options is not None
            else None
        ),
        split=request.split,
        origin=request.origin,
        versions=request.versions.model_dump(exclude_none=True) if request.versions else {},
        selection=(
            {**selection.model_dump(exclude_none=True), "verification": "owner_declared"}
            if selection is not None
            else None
        ),
    )


@dataclass(frozen=True)
class Job:
    path: Path
    batch: Batch
    receipt: Receipt
    updated_at: float
    mapping_check: MappingCheck | None = None
    identities: tuple[IdentityKeys, ...] = ()
    row_summary: RowSummary | None = None

    def mapped(self, request: MapImport) -> Batch:
        mapping = _confirmed_mapping(request)
        if self.receipt.status != "needs_mapping":
            raise JobBusy
        return replace(self.batch, mapping=mapping)

    def scanned(
        self, result: Scan, check: MappingCheck | None, suggestion: SavedMapping | None = None
    ) -> Self:
        needs_mapping = result.format == "jsonl" and (result.batch.mapping is None or result.errors)
        receipt = Receipt(
            id=self.receipt.id,
            status="needs_mapping" if needs_mapping else "ready",
            split=result.batch.split,
            rows=result.rows,
            format=result.format,
            errors=result.errors,
            saved_mapping=suggestion,
            mapping_reuse_unavailable=result.reuse_unavailable,
            issues=result.issues,
        )
        return replace(
            self,
            batch=result.batch,
            receipt=receipt,
            mapping_check=check,
            identities=result.identities,
            row_summary=result.row_summary,
        )


class ImportValidation:
    def __init__(self, ledger: ImportLedger) -> None:
        self._ledger = ledger

    def _source_mapping(self, job: Job) -> SourceMapping | None:
        try:
            return self._ledger.source_mapping(job.batch, job.path, job.mapping_check)
        except (OSError, sqlite3.OperationalError):
            raise JobStateUnavailable from None

    def manual_check(self, batch: Batch) -> MappingCheck | None:
        if batch.mapping is None or batch.split != "development":
            return None
        try:
            return MappingCheck(self._ledger.source_revision(batch.source))
        except (OSError, sqlite3.OperationalError):
            raise JobStateUnavailable from None

    def check_rows(self, job: Job) -> Job:
        if job.receipt.status != "ready" or job.row_summary is None:
            return job
        try:
            check = self._ledger.check_rows(job.batch, job.path, job.mapping_check)
        except (OSError, sqlite3.OperationalError):
            raise JobStateUnavailable from None
        if check is None:
            return replace(job, row_summary=None)
        return replace(job, mapping_check=check)

    def restore_details(self, job: Job, receipt: Receipt) -> Receipt:
        if receipt.status == job.receipt.status == "ready":
            return replace(receipt, row_summary=self.check_rows(job).row_summary)
        suggestion = job.receipt.saved_mapping
        if receipt.status == "needs_mapping" and suggestion is not None:
            current = self._source_mapping(job)
            if current is not None and current.revision == suggestion.revision:
                return replace(receipt, saved_mapping=suggestion)
        return receipt

    def upload(self, job: Job, digest: str) -> Job:
        batch = replace(job.batch, file_fingerprint=digest)
        check = self.manual_check(batch)
        result = scan_upload(job.path, batch)
        if result.errors:
            return rejected(job, result)
        suggestion = None
        if result.format == "jsonl" and batch.mapping is None and batch.split == "development":
            saved = self._source_mapping(replace(job, batch=batch))
            if saved is not None:
                suggestion, rows = check_saved_mapping(job.path, result.batch, saved)
                result = replace(result, row_summary=rows)
                check = MappingCheck(saved.revision, reservation_state=saved.reservation_state)
                current = self._source_mapping(replace(job, batch=batch, mapping_check=check))
                if current is None or current.revision != saved.revision:
                    suggestion = None
        return job.scanned(result, check if result.format == "jsonl" else None, suggestion)

    def reuse(self, job: Job, request: ReuseMapping) -> Job:
        if job.receipt.status != "needs_mapping" or job.batch.split != "development":
            raise JobBusy
        current = self._source_mapping(job)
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
        return replace(
            job,
            receipt=replace(job.receipt, status="ready", saved_mapping=None),
            batch=replace(job.batch, mapping=current.mapping.to_dict()),
            mapping_check=MappingCheck(
                current.revision, reused=True, reservation_state=current.reservation_state
            ),
        )


def validate_mapping(job: Job, batch: Batch, check: MappingCheck | None) -> Job:
    try:
        result = scan_jsonl(job.path, batch)
    except (JsonlError, OSError):
        return rejected(job, Scan(batch, "jsonl", 0, {"file_unavailable": 1}))
    if "file_changed" in result.errors:
        return rejected(job, Scan(batch, "jsonl", 0, {"file_changed": 1}))
    return job.scanned(result, check)


def rejected(job: Job, result: Scan) -> Job:
    receipt = Receipt(
        id=job.receipt.id,
        status="rejected",
        split=job.batch.split,
        rows=result.rows,
        errors=result.errors,
        issues=result.issues,
        format=result.format,
    )
    return replace(job, batch=result.batch, receipt=receipt, identities=result.identities)
