import sqlite3
from collections.abc import Callable, Iterable, Iterator
from io import BufferedReader
from pathlib import Path

from faultbook.ingest import evidence, identity, policy
from faultbook.ingest.errors import ImportRejected as ImportRejected
from faultbook.ingest.raw import publish, snapshot_file, sync_directory
from faultbook.ingest.records import SPLITS, Batch, Record, canonical
from faultbook.ingest.remapping import remap_groups
from faultbook.ingest.summary import Summary, summarize

type Reader = Callable[[Path], Iterable[Record]]


def import_batch(
    db: sqlite3.Connection,
    raw: Path,
    source: BufferedReader,
    filename: str,
    batch: Batch,
    read: Reader,
) -> Summary:
    with snapshot_file(source, raw) as (snapshot, digest):
        if batch.file_fingerprint is not None and batch.file_fingerprint != digest:
            raise ImportRejected("Unexpected file fingerprint")
        batch_id, replay = _batch(db, batch, filename, digest)
        if not replay:
            _ingest(db, batch_id, batch, digest, _records(read, snapshot))
        policy.record_import(db, batch_id, batch)
        summary = summarize(db, batch_id, replay=replay)
        publish(snapshot, raw / digest)
    sync_directory(raw)
    return summary


def _ingest(
    db: sqlite3.Connection, batch_id: int, batch: Batch, digest: str, rows: Iterator[Record]
) -> None:
    _stage(db, batch_id, batch.source, digest, rows)
    for groups in remap_groups(db, batch_id, line_delimited=batch.line_delimited):
        policy.protect_matches(db, groups)
    identity.flag_anonymous_matches(db, batch_id)


def _validate_batch(batch: Batch) -> None:
    if any(type(value) is not str or not value.strip() for value in (batch.source, batch.adapter)):
        raise ImportRejected("Missing source or adapter")
    if type(batch.versions) is not dict or (
        batch.origin is not None and type(batch.origin) is not str
    ):
        raise ImportRejected("Invalid provenance")
    if batch.split not in SPLITS:
        raise ImportRejected("Invalid split")


def _batch(db: sqlite3.Connection, batch: Batch, filename: str, digest: str) -> tuple[int, bool]:
    _validate_batch(batch)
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


def _records(read: Reader, snapshot: Path) -> Iterator[Record]:
    try:
        yield from read(snapshot)
    except Exception:
        # A parser exception can contain protected keys, values or identifiers.
        raise ImportRejected("Reader rejected the import") from None


def _stage(
    db: sqlite3.Connection, batch: int, source: str, digest: str, rows: Iterator[Record]
) -> None:
    count = 0
    for row in rows:
        evidence.validate(row)
        item = identity.identify(db, source, digest, row)
        evidence.stage(db, batch, item, row, digest)
        count += 1
    if not count:
        raise ImportRejected("Empty batch")
    evidence.validate_batch(db, batch)
