import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field

from faultbook.ingest.errors import ImportConflict
from faultbook.ingest.jsonl import ADAPTER
from faultbook.ingest.jsonl.mapping import FieldMapping, load_mapping
from faultbook.ingest.jsonl.pointers import is_within
from faultbook.ingest.records import Batch, Json, canonical
from faultbook.ingest.ui_reservations import file_allowed, mapping_allowed

type MappingReuseReason = Literal[
    "mapping_too_large", "template_shape_incomplete", "mapping_not_displayable"
]

_MAX_MAPPING_BYTES = 256 * 1024


@dataclass(frozen=True)
class SavedMapping:
    revision: str
    version: int
    paths: dict[str, str]
    compatible: bool
    new_fields: int
    metadata: Annotated[tuple[str, ...], Field(exclude_if=lambda paths: not paths)] = field(
        default_factory=tuple
    )


@dataclass(frozen=True)
class SourceMapping:
    revision: str
    version: int
    mapping: FieldMapping
    reservation_state: tuple[int, int]


@dataclass(frozen=True)
class MappingCheck:
    revision: str | None
    reused: bool = False
    reservation_state: tuple[int, int] | None = None


class SavedMappingStale(ImportConflict):
    """The staged file is not paired with the current source mapping."""


def lookup(
    db: sqlite3.Connection, batch: Batch, path: Path, previous: MappingCheck | None = None
) -> SourceMapping | None:
    source = batch.source
    row = db.execute(
        """SELECT m.revision,m.version,b.mapping,b.mapping_fingerprint,b.file_fingerprint
           FROM ui_source_mappings m
           JOIN batches b ON b.id=m.batch_id AND b.source=m.source
           WHERE m.source=? AND b.adapter=? AND b.line_delimited=1 AND b.split='development'
             AND length(CAST(b.mapping AS BLOB))<=?""",
        (source, ADAPTER, _MAX_MAPPING_BYTES),
    ).fetchone()
    if row is None:
        return None
    revision, version, encoded, stored, digest = row
    if not file_allowed(db, digest) or not file_allowed(db, batch.file_fingerprint):
        return None
    if (
        type(revision) is not str
        or not re.fullmatch(r"[a-f0-9]{32}", revision)
        or type(version) is not int
        or version < 1
        or type(encoded) is not str
    ):
        return None
    try:
        mapping = load_mapping(json.loads(encoded))
        if not _displayable(mapping):
            return None
    except (ValueError, RecursionError):
        return None
    if mapping.judge or mapping.export or mapping.verdicts or metadata_overlaps(mapping):
        return None
    if Batch(source, ADAPTER, mapping.to_dict()).mapping_fingerprint != stored:
        return None
    # Only new imports or stricter reservations can change the staged rows' eligibility.
    state = db.execute(
        """SELECT coalesce((SELECT max(id) FROM batches),0),coalesce(max(id),0)
           FROM group_events WHERE kind IN ('test','audit')"""
    ).fetchone()
    checked = previous and previous.revision == revision and previous.reservation_state == state
    if not checked and not mapping_allowed(db, path, source, mapping):
        return None
    return SourceMapping(revision, version, mapping, state)


def metadata_restriction(mapping: Json) -> MappingReuseReason | None:
    if len(canonical(mapping).encode("utf-8")) > _MAX_MAPPING_BYTES:
        return "mapping_too_large"
    if not _displayable(load_mapping(mapping)):
        return "mapping_not_displayable"
    return None


def metadata_overlaps(mapping: FieldMapping) -> bool:
    return any(
        is_within(private, shown) or is_within(shown, private)
        for private in mapping.metadata
        for shown in mapping.paths.values()
    )


def _displayable(mapping: FieldMapping) -> bool:
    try:
        for path in mapping.roots:
            path.encode("utf-8")
    except UnicodeError:
        return False
    return True


def revision(db: sqlite3.Connection, source: str) -> str | None:
    row = db.execute("SELECT revision FROM ui_source_mappings WHERE source=?", (source,)).fetchone()
    return row[0] if row is not None else None


def require(db: sqlite3.Connection, batch: Batch, path: Path, check: MappingCheck) -> None:
    if revision(db, batch.source) != check.revision:
        raise SavedMappingStale
    if check.reused:
        current = lookup(db, batch, path, check)
        if current is None or current.mapping.to_dict() != batch.mapping:
            raise SavedMappingStale


def save(db: sqlite3.Connection, batch: Batch, *, replay: bool) -> None:
    row = db.execute(
        """SELECT id FROM batches WHERE source=? AND file_fingerprint=?
           AND mapping_fingerprint=?""",
        (batch.source, batch.file_fingerprint, batch.mapping_fingerprint),
    ).fetchone()
    if row is None:
        raise ValueError("Missing saved source mapping batch")
    prior = db.execute(
        """SELECT b.file_fingerprint,b.mapping_fingerprint FROM ui_source_mappings m
           JOIN batches b ON b.id=m.batch_id WHERE m.source=?""",
        (batch.source,),
    ).fetchone()
    if prior and file_allowed(db, prior[0]) and (replay or prior[1] == batch.mapping_fingerprint):
        return
    db.execute(
        """INSERT INTO ui_source_mappings(source,batch_id,revision,version) VALUES (?,?,?,1)
           ON CONFLICT(source) DO UPDATE SET batch_id=excluded.batch_id,revision=excluded.revision,
             version=ui_source_mappings.version+1""",
        (batch.source, row[0], uuid4().hex),
    )
