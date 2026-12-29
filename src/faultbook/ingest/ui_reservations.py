"""Check the current reservation of an upload before showing mapping details."""

import sqlite3
from pathlib import Path

from faultbook.ingest.jsonl.diagnostics import IdentityKeys
from faultbook.ingest.jsonl.mapping import FieldMapping
from faultbook.ingest.jsonl.reader import upload_identities
from faultbook.ingest.records import canonical, fingerprint


def file_allowed(db: sqlite3.Connection, digest: str | None) -> bool:
    if not digest:
        return False
    return (
        db.execute(
            """SELECT 1 FROM batches b JOIN fragments f ON f.batch_id=b.id
           JOIN items i ON i.id=f.item_id JOIN input_groups g ON g.id=i.group_id
           WHERE b.file_fingerprint=? AND g.split!='development' LIMIT 1""",
            (digest,),
        ).fetchone()
        is None
    )


def _has_reservations(db: sqlite3.Connection) -> bool:
    return (
        db.execute("SELECT 1 FROM input_groups WHERE split!='development' LIMIT 1").fetchone()
        is not None
    )


def _input_allowed(db: sqlite3.Connection, keys: IdentityKeys) -> bool:
    if not keys.inputs:
        return False
    if (
        keys.input_id
        and db.execute(
            """SELECT 1 FROM input_keys k JOIN input_groups g ON g.id=k.group_id
           WHERE k.kind='id' AND k.digest=? AND g.split!='development'""",
            (keys.input_id,),
        ).fetchone()
    ):
        return False
    return not any(
        db.execute(
            """SELECT 1 FROM input_reservations r JOIN items i ON i.id=r.item_id
           JOIN input_groups g ON g.id=i.group_id
           WHERE r.digest=? AND g.split!='development'""",
            (digest,),
        ).fetchone()
        for digest in keys.inputs
    )


def issues_allowed(db: sqlite3.Connection, identities: tuple[IdentityKeys, ...]) -> bool:
    if not _has_reservations(db):
        return True
    if not all(_input_allowed(db, keys) for keys in identities):
        return False
    # Rejected uploads leave only hashes in the receipt, never producer IDs.
    executions = {keys.execution for keys in identities if keys.execution}
    if not executions:
        return True
    reserved = db.execute(
        """SELECT i.source,i.execution_id FROM items i JOIN input_groups g ON g.id=i.group_id
           WHERE g.split!='development' AND i.execution_id IS NOT NULL"""
    )
    return not any(fingerprint([source, encoded]) in executions for source, encoded in reserved)


def reservation_state(db: sqlite3.Connection) -> tuple[int, int]:
    # Only new imports or stricter reservations can change the staged rows' eligibility.
    return db.execute(
        """SELECT coalesce((SELECT max(id) FROM batches),0),coalesce(max(id),0)
           FROM group_events WHERE kind IN ('test','audit')"""
    ).fetchone()


def mapping_allowed(db: sqlite3.Connection, path: Path, source: str, mapping: FieldMapping) -> bool:
    if not _has_reservations(db):
        return True
    with path.open("rb") as stream:
        for record in upload_identities(stream, mapping):
            if record is None or not _input_allowed(db, IdentityKeys.from_record(record, source)):
                return False
            if (
                record.execution_id is not None
                and db.execute(
                    """SELECT 1 FROM items i JOIN input_groups g ON g.id=i.group_id
                   WHERE i.source=? AND i.execution_id=? AND g.split!='development'""",
                    (source, canonical(record.execution_id)),
                ).fetchone()
            ):
                return False
    return True
