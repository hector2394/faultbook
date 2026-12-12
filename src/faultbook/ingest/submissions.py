"""Bound delegated work and finish parsing before acquiring the project writer lock."""

import json
from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from io import BufferedReader
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from typing import BinaryIO

from pydantic import TypeAdapter

from faultbook.ingest import evidence, raw, storage
from faultbook.ingest.database import check_project, transaction
from faultbook.ingest.errors import ImportRejected
from faultbook.ingest.records import Batch, Record, canonical

MAX_SOURCE_BYTES = 125 * 1024 * 1024
MAX_STAGE_BYTES = 256 * 1024 * 1024
MAX_FRAGMENTS = 10_000
MAX_FACTS = 100_000
_RECORD = TypeAdapter(Record)


@dataclass
class _Budget:
    facts: int = MAX_FACTS
    bytes_left: int = MAX_STAGE_BYTES

    def check(self, row: Record, digest: str) -> None:
        evidence.validate(row)
        for path, value in evidence.fields(row, digest):
            self.facts -= 1
            self.bytes_left -= len(canonical(path)) + len(canonical(value))
            if self.facts < 0 or self.bytes_left < 0:
                raise ImportRejected("Submission evidence too large")


def _stage(rows: Iterator[Record], stream: BinaryIO, digest: str) -> None:
    budget = _Budget()
    for number, row in enumerate(rows, 1):
        if number > MAX_FRAGMENTS:
            raise ImportRejected("Too many submission fragments")
        budget.check(row, digest)
        # Keep lone surrogates as JSON escapes, just like the owner's stored evidence.
        data = _RECORD.dump_python(row, exclude_defaults=True, warnings="error")
        encoded = json.dumps(
            data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode("utf-8", errors="backslashreplace")
        if stream.tell() + len(encoded) + 1 > MAX_STAGE_BYTES:
            raise ImportRejected("Submission evidence too large")
        stream.write(encoded + b"\n")
    stream.seek(0)


def _read(stream: BinaryIO) -> Iterator[Record]:
    for line in stream:
        yield _RECORD.validate_python(json.loads(line))


def accept(
    database: Path, source: BufferedReader, filename: str, batch: Batch, read: storage.Reader
) -> storage.Summary:
    batch = storage.validate_batch(batch)
    check_project(database)
    directory = database.parent / "raw"
    with ExitStack() as writer, TemporaryFile(dir=directory) as stream:
        with (
            TemporaryDirectory(dir=directory) as scratch,
            raw.snapshot_file(source, Path(scratch), limit=MAX_SOURCE_BYTES) as (snapshot, digest),
        ):
            if batch.file_fingerprint is not None and batch.file_fingerprint != digest:
                raise ImportRejected("Unexpected file fingerprint")
            _stage(storage.records(read, snapshot), stream, digest)
            db = writer.enter_context(transaction(database))
            pending = writer.enter_context(raw.pending_file(source, directory))
            snapshot.rename(pending)
        result = storage.import_snapshot(
            db, directory, filename, batch, pending, digest, _read(stream), submission=True
        )
        db.execute("INSERT INTO submissions(accepted) VALUES(1)")
        return result
