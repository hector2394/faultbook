import json
import math
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack, closing
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BufferedIOBase, RawIOBase
from itertools import chain
from pathlib import Path
from typing import BinaryIO, Never, cast

from ..otlp.recognition import is_otlp, probe
from ..otlp.stream import MAX_ENVELOPE_BYTES, OtlpError, OtlpReadError, documents
from ..records import Batch, Json, Record
from .diagnostics import Expose, IdentityKeys, MappingIssue, Report
from .duplicates import RowIndex
from .mapping import ADAPTER, MAX_PREVIEW_FIELDS, FieldMapping, describe_fields, load_mapping
from .pointers import Problem
from .selection import build_record, mapped_additions, mapped_identity, new_fields

MAX_PROBE_LINES = 65_536
MAX_ROW_BYTES = 1024 * 1024
MAX_VALUES = 65_536
MAX_DEPTH = 64
MAX_POINTER_LENGTH = 4096


class JsonlError(ValueError):
    def __init__(self, report: dict[str, Json]) -> None:
        super().__init__("Invalid JSONL import")
        self.report = report


def _unique(pairs: list[tuple[str, Json]]) -> dict[str, Json]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Problem("duplicate_key")
    return obj


def _invalid_number(_: str) -> Never:
    raise Problem("invalid_number")


def _number(text: str) -> float:
    value = float(text)
    try:
        # Storage canonicalizes floats through their shortest decimal representation.
        if not math.isfinite(value) or Decimal(text) != Decimal(str(value)):
            raise Problem("invalid_number")
    except InvalidOperation:
        raise Problem("invalid_number") from None
    return value


def _check_shape(value: Json, remaining: int = MAX_VALUES, depth: int = 0, width: int = 0) -> int:
    if remaining <= 0:
        raise Problem("too_many_values")
    if depth > MAX_DEPTH:
        raise Problem("too_deep")
    if width > MAX_POINTER_LENGTH:
        raise Problem("pointer_too_long")
    remaining -= 1
    if isinstance(value, dict):
        for key, child in value.items():
            size = len(key) + key.count("/") + key.count("~") + 1
            remaining = _check_shape(child, remaining, depth + 1, width + size)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            remaining = _check_shape(child, remaining, depth + 1, width + len(str(index)) + 1)
    return remaining


def decode_json(raw: bytes) -> Json:
    if not raw.strip(b" \t\r\n"):
        raise Problem("blank_line")
    try:
        row: Json = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_invalid_number,
            parse_float=_number,
        )
    except Problem:
        raise
    except UnicodeDecodeError:
        raise Problem("invalid_utf8") from None
    except (ValueError, RecursionError):
        raise Problem("invalid_json") from None
    return row


def decode_object(raw: bytes) -> dict[str, Json]:
    row = decode_json(raw)
    if not isinstance(row, dict):
        raise Problem("expected_object")
    _check_shape(row)
    return row


class _PartialLine(bytes):
    """A bounded file read that ended before the newline."""


def _readable(lines: Iterable[bytes], limit: int = MAX_ROW_BYTES) -> Iterator[bytes]:
    try:
        if isinstance(lines, BufferedIOBase | RawIOBase):
            while raw := lines.readline(limit + 1):
                yield _PartialLine(raw) if len(raw) > limit and not raw.endswith(b"\n") else raw
        else:
            yield from lines
    except JsonlError:
        raise
    except (OSError, ValueError):
        report = Report()
        report.errors["read_error"] += 1
    else:
        return
    raise JsonlError(report.counts())


def inspect_stream(lines: Iterable[bytes]) -> tuple[bool, Iterator[bytes]]:
    """Return whether to use the OTLP reader and replay the untouched stream."""
    stream = _readable(lines, MAX_ENVELOPE_BYTES)
    if isinstance(lines, BufferedIOBase | RawIOBase):
        try:
            if lines.seekable():
                return probe(cast(BinaryIO, lines)), stream
        except (OtlpReadError, OSError):
            raise JsonlError({"errors": {"read_error": 1}}) from None
        except OtlpError:
            return False, stream
        except ValueError:
            raise JsonlError({"errors": {"read_error": 1}}) from None

    pending: list[bytes] = []
    failure: JsonlError | None = None

    def prefix() -> Iterator[bytes]:
        nonlocal failure
        remaining = MAX_ENVELOPE_BYTES
        try:
            for raw in stream:
                pending.append(raw)
                remaining -= len(raw)
                if remaining < 0 or len(pending) > MAX_PROBE_LINES:
                    failure = JsonlError({"errors": {"probe_too_large": 1}})
                    return
                yield raw
        except JsonlError as error:
            # The OTLP parser would otherwise translate a read failure to malformed data.
            failure = error

    try:
        document = next(documents(prefix()), None)
    except OtlpError:
        document = None
    if failure is not None:
        raise failure
    return document is not None and is_otlp(document.value), chain(pending, stream)


def _mapping(batch: Batch, preview: bool) -> FieldMapping | None:
    if batch.adapter != ADAPTER:
        raise Problem("invalid_adapter")
    if preview and batch.mapping is None:
        return None
    return load_mapping(batch.mapping)


def _process_row(
    raw: bytes,
    mapping: FieldMapping | None,
    report: Report,
    sample_line: int | None,
    *,
    check_reuse: bool,
    index: RowIndex | None,
) -> Record | None:
    row = decode_object(raw)
    report.objects += 1
    if is_otlp(row):
        raise Problem("otlp")
    changes: list[str] = []
    if mapping is not None and check_reuse:
        report.new_fields += mapped_additions(row, mapping)
    elif mapping is not None:
        for pointer in new_fields(row, mapping):
            report.new_fields += 1
            if report.rows == sample_line and len(changes) < MAX_PREVIEW_FIELDS:
                changes.append(pointer)
    if report.rows == sample_line:
        sample = describe_fields(row)
        if mapping is not None:
            changes.sort()
            sample["changes"] = list(changes)
        report.sample = (report.rows, sample)
    if mapping is None:
        return None
    record = build_record(row, mapping, report.rows)
    if index is not None:
        index.add(row, record)
    return record


def _file_lines(
    lines: Iterable[bytes], report: Report, expected: str | None, details: bool
) -> Iterator[bytes]:
    digest = sha256()
    at_start = True
    draining = False
    for raw in _readable(lines):
        if expected is not None:
            digest.update(raw)
            # Never grant clearance to a chunk containing multiple physical lines.
            if not raw or raw.find(b"\n") not in (-1, len(raw) - 1):
                report.errors["invalid_line_boundary"] += 1
        if draining:
            at_start = raw.endswith(b"\n")
            draining = not at_start
            continue
        report.rows += 1
        if expected is not None and not at_start:
            report.errors["invalid_line_boundary"] += 1
        at_start = raw.endswith(b"\n")
        if len(raw) > MAX_ROW_BYTES:
            report.reject(Problem("row_too_large"), details=details)
            # A bounded readline can split one physical row across multiple chunks.
            draining = not at_start and (expected is not None or isinstance(raw, _PartialLine))
            continue
        yield raw
    if not report.rows:
        report.errors["empty_file"] += 1
    if expected is not None:
        if digest.hexdigest() != expected:
            report.errors["file_changed"] += 1
        elif "invalid_line_boundary" not in report.errors:
            report.verified = True


def _scan(
    lines: Iterable[bytes],
    batch: Batch,
    report: Report,
    collect_issues: bool,
    *,
    sample_line: int | None = None,
    preview: bool = False,
    check_reuse: bool = False,
    index: RowIndex | None = None,
) -> Iterator[Record]:
    try:
        mapping = _mapping(batch, preview)
    except Problem as error:
        report.reject(error, details=False)
        return
    details = batch.split == "development" and batch.file_fingerprint is not None and collect_issues
    for raw in _file_lines(lines, report, batch.file_fingerprint, details):
        try:
            record = _process_row(
                raw,
                mapping,
                report,
                sample_line if details else None,
                check_reuse=check_reuse,
                index=index,
            )
        except Problem as error:
            identity = IdentityKeys()
            if details and mapping is not None and report.needs_identity:
                record = _row_identity(raw, mapping, report.rows)
                if record is not None:
                    identity = IdentityKeys.from_record(record, batch.source)
            report.reject(error, details=details, identity=identity)
            continue
        if record is not None:
            yield record


def preview_jsonl(
    lines: Iterable[bytes],
    batch: Batch,
    *,
    sample_line: int | None = None,
    expose: Expose | None = None,
) -> dict[str, Json]:
    """Only expose verified bytes. The owner checks the exact batch and records each view."""
    report = Report()
    for _ in _scan(lines, batch, report, expose is not None, sample_line=sample_line, preview=True):
        pass
    return report.release(batch, expose)


def _row_identity(raw: bytes, mapping: FieldMapping, line: int) -> Record | None:
    try:
        return mapped_identity(decode_object(raw), mapping, line)
    except Problem:
        return None


def upload_identities(lines: Iterable[bytes], mapping: FieldMapping) -> Iterator[Record | None]:
    for line, raw in enumerate(_readable(lines), start=1):
        yield _row_identity(raw, mapping, line)


def inspect_upload(
    lines: Iterable[bytes], batch: Batch, *, check_reuse: bool = False
) -> tuple[Report, tuple[MappingIssue, ...]]:
    report = Report()
    with ExitStack() as stack:
        index = None
        if batch.mapping is not None and batch.split == "development" and batch.file_fingerprint:
            # SQLite spills the private digest index to a temporary file as it grows.
            index = RowIndex(stack.enter_context(closing(sqlite3.connect(""))))
        for _ in _scan(
            lines, batch, report, True, preview=True, check_reuse=check_reuse, index=index
        ):
            pass
        if index is not None and report.verified and not report.errors:
            report.row_summary = index.summary()
    if not report.candidates:
        return report, ()
    mapping = _mapping(batch, preview=True)
    paths = set(mapping.schema).union(mapping.roots) if mapping is not None else set[str]()
    return report, report.mapping_issues(paths)


def preview_saved_mapping(lines: Iterable[bytes], batch: Batch) -> dict[str, Json]:
    report = Report()
    for _ in _scan(lines, batch, report, False, preview=True, check_reuse=True):
        pass
    return report.counts()


def read_jsonl(
    lines: Iterable[bytes], batch: Batch, *, expose: Expose | None = None
) -> Iterator[Record]:
    """Exhaust within private staging. Any errors invalidate the entire batch."""
    report = Report()
    yield from _scan(lines, batch, report, expose is not None)
    if report.errors:
        raise JsonlError(report.release(batch, expose))


def file_reader(batch: Batch) -> Callable[[Path], Iterator[Record]]:
    """Read the exact private snapshot supplied by Project.import_file."""

    def read(snapshot: Path) -> Iterator[Record]:
        with snapshot.open("rb") as stream:
            yield from read_jsonl(stream, batch)

    return read
