import json
import sqlite3
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import TypeAdapter

from faultbook.ingest import storage, ui_mappings, ui_reservations
from faultbook.ingest.database import UiDatabase
from faultbook.ingest.errors import ImportConflict
from faultbook.ingest.jsonl import ADAPTER
from faultbook.ingest.jsonl.diagnostics import IdentityKeys, MappingIssue
from faultbook.ingest.jsonl.duplicates import RowSummary
from faultbook.ingest.jsonl.mapping import load_mapping
from faultbook.ingest.records import Batch, Split
from faultbook.ingest.summary import Summary
from faultbook.ingest.ui_mappings import (
    MappingCheck,
    MappingReuseReason,
    SavedMapping,
    SavedMappingStale,
    SourceMapping,
)

type ImportFormat = Literal["jsonl", "otlp"]
type JobStatus = Literal[
    "awaiting_file",
    "receiving",
    "needs_mapping",
    "validating_mapping",
    "ready",
    "committing",
    "interrupted",
    "expired",
    "rejected",
    "complete",
    "unconfirmed",
]


@dataclass(frozen=True)
class Receipt:
    id: str
    status: JobStatus
    split: Split
    format: ImportFormat | None = None
    rows: int = 0
    errors: dict[str, int] = field(default_factory=dict[str, int])
    summary: Summary | None = None
    saved_mapping: SavedMapping | None = None
    mapping_reuse_unavailable: MappingReuseReason | None = None
    issues: tuple[MappingIssue, ...] = ()
    row_summary: RowSummary | None = None


@dataclass(frozen=True)
class _IssueReport:
    digest: str
    issues: tuple[MappingIssue, ...]
    identities: tuple[IdentityKeys, ...] | None = None
    row_summary: RowSummary | None = None


_ISSUE_REPORT = TypeAdapter(_IssueReport | list[MappingIssue])


@dataclass(frozen=True)
class StageStamp:
    name: str
    device: int
    inode: int
    lease_device: int | None
    lease_inode: int | None


class StaleJob(ImportConflict):
    """The launch no longer owns this import or the job has already moved on."""


class SamplingSelectionConflict(ImportConflict):
    """The source file already has a hand-picked selection on record."""


class ImportLedger:
    def __init__(self, database: UiDatabase, staging: StageStamp) -> None:
        self._database = database
        self._launch = uuid4().hex
        with database.transaction() as db:
            db.execute(
                """INSERT INTO ui_import_launch VALUES (1, ?)
                   ON CONFLICT(singleton) DO UPDATE SET launch_id = excluded.launch_id""",
                (self._launch,),
            )
            db.execute(
                """INSERT INTO ui_import_staging(name,device,inode,lease_device,lease_inode)
                   VALUES (?,?,?,?,?)""",
                (
                    staging.name,
                    staging.device,
                    staging.inode,
                    staging.lease_device,
                    staging.lease_inode,
                ),
            )
            # A committed batch always has a complete receipt in the same transaction.
            db.execute(
                """UPDATE ui_import_receipts SET status='interrupted' WHERE status IN
                   ('awaiting_file','receiving','needs_mapping','validating_mapping',
                    'ready','committing')"""
            )

    def other_staging(self, own: StageStamp) -> tuple[StageStamp, ...]:
        with self._database.read_connection() as db:
            rows = db.execute(
                """SELECT name,device,inode,lease_device,lease_inode FROM ui_import_staging
                   WHERE name<>? LIMIT 64""",
                (own.name,),
            )
            return tuple(StageStamp(*row) for row in rows)

    def forget_staging(self, stage: StageStamp) -> None:
        with self._database.transaction(timeout=0.1) as db:
            db.execute(
                """DELETE FROM ui_import_staging WHERE name=? AND device=? AND inode=?
                   AND lease_device IS ? AND lease_inode IS ?""",
                (stage.name, stage.device, stage.inode, stage.lease_device, stage.lease_inode),
            )

    def start(self, receipt: Receipt) -> None:
        with self._database.transaction() as db:
            if not self._active(db):
                raise StaleJob
            db.execute(
                """INSERT INTO ui_import_receipts
                   (id,launch_id,status,format,rows,errors,summary,mapping_reuse_unavailable,issues,split)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (receipt.id, self._launch, *_encode(receipt), receipt.split),
            )

    def get(self, key: str) -> Receipt | None:
        with self._database.read_connection() as db:
            return _receipt(db, key)

    def source_mapping(
        self, batch: Batch, path: Path, previous: MappingCheck | None
    ) -> SourceMapping | None:
        with self._database.read_connection() as db:
            return ui_mappings.lookup(db, batch, path, previous)

    def check_rows(
        self, batch: Batch, path: Path, check: MappingCheck | None
    ) -> MappingCheck | None:
        if check is None or batch.split != "development":
            return None
        with self._database.read_connection() as db:
            state = ui_reservations.reservation_state(db)
            if check.reservation_state == state:
                return check
            if not ui_reservations.file_allowed(db, batch.file_fingerprint):
                return None
            if not ui_reservations.mapping_allowed(
                db, path, batch.source, load_mapping(batch.mapping)
            ):
                return None
            return replace(check, reservation_state=state)

    def source_revision(self, source: str) -> str | None:
        with self._database.read_connection() as db:
            return ui_mappings.revision(db, source)

    def interrupt_worker(self, key: str) -> Receipt:
        # The request worker has exited without ever entering the commit phase.
        with self._database.transaction(timeout=0.1) as db:
            current = _receipt(db, key)
            if current is None:
                raise StaleJob
            if current.status in ("receiving", "validating_mapping", "needs_mapping", "ready"):
                interrupted = replace(current, status="interrupted")
                self._update(db, interrupted, current.status)
                return interrupted
            return current

    def advance(self, receipt: Receipt, *, previous: JobStatus) -> None:
        with self._database.transaction() as db:
            self._update(db, receipt, previous)

    def record_issues(
        self,
        receipt: Receipt,
        previous: JobStatus,
        batch: Batch,
        identities: tuple[IdentityKeys, ...],
    ) -> Receipt:
        report = _IssueReport(batch.file_fingerprint or "", receipt.issues, identities)
        with self._database.transaction() as db:
            if receipt.split != "development" or not _can_show_issues(db, report):
                receipt = replace(receipt, issues=())
            self._update(db, receipt, previous, report=report)
            return receipt

    def cancel(self, key: str, *, previous: JobStatus) -> None:
        with self._database.transaction() as db:
            self._require(db, key, previous)
            db.execute("DELETE FROM ui_import_receipts WHERE id=?", (key,))

    def commit(
        self,
        receipt: Receipt,
        batch: Batch,
        path: Path,
        read: storage.Reader,
        *,
        mapping_check: MappingCheck | None = None,
    ) -> Receipt:
        with storage.open_import(path) as source, self._database.transaction() as db:
            self._require(db, receipt.id, "committing")
            if batch.split != receipt.split:
                raise StaleJob
            can_remember = batch.adapter == ADAPTER and batch.split == "development"
            if can_remember:
                if mapping_check is None:
                    raise SavedMappingStale
                ui_mappings.require(db, batch, path, mapping_check)
            _check_random_selection(db, batch)
            summary = storage.import_batch(
                db, self._database.path.parent / "raw", source, path.name, batch, read
            )
            if (
                can_remember
                and not summary.restricted
                and mapping_check is not None
                and not mapping_check.reused
                and receipt.mapping_reuse_unavailable is None
            ):
                ui_mappings.save(db, batch, replay=summary.replay)
            complete = replace(receipt, status="complete", summary=summary)
            report = None
            if complete.row_summary is not None:
                if summary.restricted or not ui_reservations.file_allowed(
                    db, batch.file_fingerprint
                ):
                    complete = replace(complete, row_summary=None)
                else:
                    report = _IssueReport(
                        batch.file_fingerprint or "", (), (), complete.row_summary
                    )
            self._update(db, complete, "committing", report=report)
        return complete

    def _active(self, db: sqlite3.Connection) -> bool:
        return (
            db.execute(
                "SELECT 1 FROM ui_import_launch WHERE singleton=1 AND launch_id=?", (self._launch,)
            ).fetchone()
            is not None
        )

    def _require(self, db: sqlite3.Connection, key: str, previous: JobStatus) -> None:
        if (
            not self._active(db)
            or db.execute(
                "SELECT 1 FROM ui_import_receipts WHERE id=? AND launch_id=? AND status=?",
                (key, self._launch, previous),
            ).fetchone()
            is None
        ):
            raise StaleJob

    def _update(
        self,
        db: sqlite3.Connection,
        receipt: Receipt,
        previous: JobStatus,
        *,
        report: _IssueReport | None = None,
    ) -> None:
        self._require(db, receipt.id, previous)
        db.execute(
            """UPDATE ui_import_receipts SET status=?,format=?,rows=?,errors=?,summary=?,
               mapping_reuse_unavailable=?,issues=? WHERE id=?""",
            (*_encode(receipt, report), receipt.id),
        )


def _check_random_selection(db: sqlite3.Connection, batch: Batch) -> None:
    if not isinstance(batch.selection, dict) or batch.selection.get("method") != "random":
        return
    conflicting = db.execute(
        """SELECT 1 FROM batches b JOIN batch_history h ON h.batch_id=b.id
           WHERE b.source=? AND b.file_fingerprint=?
             AND CASE WHEN json_valid(h.selection)
                      THEN json_extract(h.selection,'$.method')='challenge'
                           OR h.selection='"challenge"'
                      ELSE 1 END
           LIMIT 1""",
        (batch.source, batch.file_fingerprint),
    ).fetchone()
    if conflicting is not None:
        raise SamplingSelectionConflict


def _can_show_issues(db: sqlite3.Connection, report: _IssueReport) -> bool:
    return (
        report.identities is not None
        and len(report.identities) == len(report.issues)
        and ui_reservations.file_allowed(db, report.digest)
        and ui_reservations.issues_allowed(db, report.identities)
    )


def _receipt(db: sqlite3.Connection, key: str) -> Receipt | None:
    row = db.execute(
        """SELECT status,split,format,rows,errors,summary,mapping_reuse_unavailable,issues
           FROM ui_import_receipts WHERE id=?""",
        (key,),
    ).fetchone()
    if row is None:
        return None
    status, split, format, rows, errors, summary, reason, encoded = row
    issues: tuple[MappingIssue, ...] = ()
    row_summary: RowSummary | None = None
    details = _ISSUE_REPORT.validate_json(encoded)
    # Older receipts lack row fingerprints and cannot establish eligibility.
    if (
        split == "development"
        and isinstance(details, _IssueReport)
        and _can_show_issues(db, details)
    ):
        issues = details.issues
        if status == "complete" and format == "jsonl":
            row_summary = details.row_summary
    return Receipt(
        key,
        status,
        split,
        format,
        rows,
        json.loads(errors),
        Summary(**json.loads(summary)) if summary is not None else None,
        mapping_reuse_unavailable=reason,
        issues=issues,
        row_summary=row_summary,
    )


def _encode(
    receipt: Receipt, report: _IssueReport | None = None
) -> tuple[str, str | None, int, str, str | None, str | None, str]:
    return (
        receipt.status,
        receipt.format,
        receipt.rows,
        json.dumps(receipt.errors, sort_keys=True),
        json.dumps(asdict(receipt.summary), sort_keys=True)
        if receipt.summary is not None
        else None,
        receipt.mapping_reuse_unavailable,
        json.dumps(asdict(report)) if report and (receipt.issues or receipt.row_summary) else "[]",
    )
