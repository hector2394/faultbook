import json
import sqlite3
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Literal
from uuid import uuid4

from faultbook.ingest import raw, storage, ui_mappings
from faultbook.ingest.database import UiDatabase
from faultbook.ingest.jsonl import ADAPTER
from faultbook.ingest.jsonl.diagnostics import MappingIssue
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


@dataclass(frozen=True)
class StageStamp:
    name: str
    device: int
    inode: int
    lease_device: int | None
    lease_inode: int | None


class StaleJob(ValueError):
    """The launch no longer owns this import or the job has already moved on."""


class SamplingSelectionConflict(ValueError):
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

    def source_mapping(self, source: str) -> SourceMapping | None:
        with self._database.read_connection() as db:
            return ui_mappings.lookup(db, source)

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
        try:
            with raw.import_source(path) as source, self._database.transaction() as db:
                self._require(db, receipt.id, "committing")
                if batch.split != receipt.split:
                    raise StaleJob
                can_remember = batch.adapter == ADAPTER and batch.split == "development"
                if can_remember:
                    if mapping_check is None:
                        raise SavedMappingStale
                    ui_mappings.require(db, batch, mapping_check)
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
                self._update(db, complete, "committing")
            return complete
        except (SamplingSelectionConflict, SavedMappingStale, StaleJob, storage.ImportRejected):
            raise
        except (TypeError, ValueError, OverflowError, RecursionError, sqlite3.IntegrityError):
            raise storage.ImportRejected("Invalid batch or record") from None
        except OSError:
            raise storage.ImportRejected("Could not read or store the import") from None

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

    def _update(self, db: sqlite3.Connection, receipt: Receipt, previous: JobStatus) -> None:
        self._require(db, receipt.id, previous)
        db.execute(
            """UPDATE ui_import_receipts SET status=?,format=?,rows=?,errors=?,summary=?,
               mapping_reuse_unavailable=?,issues=? WHERE id=?""",
            (*_encode(receipt), receipt.id),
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


def _receipt(db: sqlite3.Connection, key: str) -> Receipt | None:
    row = db.execute(
        """SELECT status,split,format,rows,errors,summary,mapping_reuse_unavailable,issues
           FROM ui_import_receipts WHERE id=?""",
        (key,),
    ).fetchone()
    if row is None:
        return None
    status, split, format, rows, errors, summary, reason, issues = row
    return Receipt(
        key,
        status,
        split,
        format,
        rows,
        json.loads(errors),
        Summary(**json.loads(summary)) if summary is not None else None,
        mapping_reuse_unavailable=reason,
        issues=tuple(MappingIssue(**issue) for issue in json.loads(issues)),
    )


def _encode(receipt: Receipt) -> tuple[str, str | None, int, str, str | None, str | None, str]:
    return (
        receipt.status,
        receipt.format,
        receipt.rows,
        json.dumps(receipt.errors, sort_keys=True),
        json.dumps(asdict(receipt.summary), sort_keys=True)
        if receipt.summary is not None
        else None,
        receipt.mapping_reuse_unavailable,
        json.dumps([asdict(issue) for issue in receipt.issues]),
    )
