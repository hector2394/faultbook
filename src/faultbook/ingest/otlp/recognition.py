from collections.abc import Iterator
from typing import BinaryIO, cast

from faultbook.ingest.otlp.stream import OtlpError, OtlpReadError, documents

ENVELOPES = (
    ("resourceSpans", "scopeSpans", "spans"),
    ("resourceLogs", "scopeLogs", "logRecords"),
)


def _array_counts(parent: object, path: str, key: str, *children: str) -> Iterator[tuple[str, int]]:
    if not isinstance(parent, dict):
        return
    values = cast(dict[str, object], parent).get(key)
    if not isinstance(values, list):
        return
    array = cast(list[object], values)
    pointer = f"{path}/{key}"
    if not array or not children:
        yield pointer, len(array)
        return
    for index, child in enumerate(array):
        yield from _array_counts(child, f"{pointer}/{index}", children[0], *children[1:])


def iter_record_counts(record: object) -> Iterator[tuple[str, int]]:
    """Inspect array lengths only. The reader validates individual records in file order."""
    for keys in ENVELOPES:
        yield from _array_counts(record, "", *keys)


def is_otlp(record: object) -> bool:
    """Check all three array levels, accepting empty batches at any level."""
    return next(iter_record_counts(record), None) is not None


def probe(stream: BinaryIO) -> bool:
    """Check a seekable file and rewind it for either reader."""
    try:
        position = stream.tell()
        try:
            head = next(documents(stream), None)
            return head is not None and is_otlp(head.value)
        finally:
            stream.seek(position)
    except OtlpError:
        raise
    except (OSError, ValueError):
        raise OtlpReadError(1, reason="Could not inspect input") from None
