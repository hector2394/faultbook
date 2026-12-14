import sqlite3
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import contextmanager
from io import BufferedReader
from pathlib import Path

from pydantic import TypeAdapter

from faultbook.ingest import evidence, identity, input_protection, policy, replays
from faultbook.ingest.errors import ImportConflict
from faultbook.ingest.errors import ImportRejected as ImportRejected
from faultbook.ingest.raw import import_source, publish, snapshot_file, sync_directory
from faultbook.ingest.records import Batch, Record, canonical
from faultbook.ingest.remapping import remap_groups
from faultbook.ingest.summary import Summary, summarize

_PROVENANCE = TypeAdapter(Batch)

type Reader = Callable[[Path], Iterable[Record]]


@contextmanager
def open_import(path: Path) -> Generator[BufferedReader]:
    try:
        with import_source(path) as source:
            yield source
    except (ImportConflict, ImportRejected):
        raise
    except (TypeError, ValueError, OverflowError, RecursionError, sqlite3.IntegrityError):
        raise ImportRejected("Invalid batch or record") from None
    except OSError:
        raise ImportRejected("Could not read or store the import") from None


def import_batch(
    db: sqlite3.Connection,
    raw: Path,
    source: BufferedReader,
    filename: str,
    batch: Batch,
    read: Reader,
) -> Summary:
    batch = validate_batch(batch)
    with snapshot_file(source, raw) as (snapshot, digest):
        return import_snapshot(
            db, raw, filename, batch, snapshot, digest, records(read, snapshot), submission=False
        )


def validate_batch(batch: Batch) -> Batch:
    batch = _PROVENANCE.validate_python(batch, strict=True)
    if not batch.source.strip() or not batch.adapter.strip():
        raise ImportRejected("Missing source or adapter")
    return batch


def import_snapshot(
    db: sqlite3.Connection,
    raw: Path,
    filename: str,
    batch: Batch,
    snapshot: Path,
    digest: str,
    rows: Iterator[Record],
    *,
    submission: bool,
) -> Summary:
    if batch.file_fingerprint is not None and batch.file_fingerprint != digest:
        raise ImportRejected("Unexpected file fingerprint")
    if (
        submission
        and db.execute("SELECT 1 FROM batches WHERE file_fingerprint=?", (digest,)).fetchone()
    ):
        raise ImportRejected("Existing file requires owner review")
    batch_id, replay = _batch(db, batch, filename, digest)
    if not replay:
        _ingest(db, batch_id, batch, digest, rows, submission)
    policy.record_import(db, batch_id, batch)
    summary = summarize(db, batch_id, replay=replay)
    publish(snapshot, raw / digest)
    snapshot.unlink()
    sync_directory(raw)
    return summary


def _ingest(
    db: sqlite3.Connection,
    batch_id: int,
    batch: Batch,
    digest: str,
    rows: Iterator[Record],
    submission: bool,
) -> None:
    prior = (
        db.execute("SELECT coalesce(max(id),0) FROM group_ids").fetchone()[0] if submission else 0
    )
    _stage(db, batch_id, batch.source, digest, rows, prior)
    input_protection.link_inputs(db, batch=batch_id, prior=prior)
    for groups in remap_groups(db, batch_id, line_delimited=batch.line_delimited):
        policy.protect_matches(db, groups)
    identity.flag_anonymous_matches(db, batch_id)
    replays.withdraw_invalid(db, batch_id)


def _batch(db: sqlite3.Connection, batch: Batch, filename: str, digest: str) -> tuple[int, bool]:
    existing = db.execute(
        """SELECT id FROM batches WHERE source = ? AND file_fingerprint = ?
           AND mapping_fingerprint = ?""",
        (batch.source, digest, batch.mapping_fingerprint),
    ).fetchone()
    if existing:
        return existing[0], True
    return _insert_batch(db, batch, filename, digest), False


def _insert_batch(db: sqlite3.Connection, batch: Batch, filename: str, digest: str) -> int:
    batch_id: int = db.execute(
        """INSERT INTO batches(source, filename, file_fingerprint, adapter, mapping,
           mapping_fingerprint, origin, versions, selection, split, line_delimited)
           VALUES (?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
        (
            batch.source,
            filename,
            digest,
            batch.adapter,
            canonical(batch.mapping),
            batch.mapping_fingerprint,
            batch.origin,
            canonical(batch.versions),
            canonical(batch.selection),
            batch.split,
            batch.line_delimited,
        ),
    ).fetchone()[0]
    return batch_id


def records(read: Reader, snapshot: Path) -> Iterator[Record]:
    try:
        yield from read(snapshot)
    except Exception:
        # A parser exception can contain protected keys, values or identifiers.
        raise ImportRejected("Reader rejected the import") from None


def _stage(
    db: sqlite3.Connection, batch: int, source: str, digest: str, rows: Iterator[Record], prior: int
) -> None:
    count = 0
    for row in rows:
        evidence.validate(row)
        item = identity.identify(db, source, digest, row, prior)
        evidence.stage(db, batch, item, row, digest)
        count += 1
    if not count:
        raise ImportRejected("Empty batch")
    evidence.validate_batch(db, batch)
