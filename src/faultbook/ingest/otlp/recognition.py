from typing import BinaryIO, cast

from faultbook.ingest.otlp.stream import OtlpError, documents

ENVELOPES = (
    ("resourceSpans", "scopeSpans", "spans"),
    ("resourceLogs", "scopeLogs", "logRecords"),
)


def _has_array(parent: object, key: str, *children: str) -> bool:
    if not isinstance(parent, dict):
        return False
    values = cast(dict[str, object], parent).get(key)
    if not isinstance(values, list):
        return False
    if not values or not children:
        return True
    return any(
        _has_array(child, children[0], *children[1:]) for child in cast(list[object], values)
    )


def is_otlp(record: object) -> bool:
    """Check all three array levels, accepting empty batches at any level."""
    return any(_has_array(record, *keys) for keys in ENVELOPES)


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
        raise OtlpError(1, reason="Could not inspect input") from None
