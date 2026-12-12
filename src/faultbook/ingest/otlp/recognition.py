from typing import BinaryIO, cast

from faultbook.ingest.otlp.stream import OtlpError, documents

ENVELOPES = (
    ("resourceSpans", "scopeSpans", "spans"),
    ("resourceLogs", "scopeLogs", "logRecords"),
)


def is_otlp(record: object) -> bool:
    """Inspect an already decoded first object. Leave input and iteration to the router."""
    if not isinstance(record, dict):
        return False
    for resources, scopes, _ in ENVELOPES:
        groups = cast(dict[str, object], record).get(resources)
        if isinstance(groups, list) and (
            not groups
            or any(
                isinstance(group, dict) and scopes in group for group in cast(list[object], groups)
            )
        ):
            return True
    return False


def probe(stream: BinaryIO) -> bool:
    """Check a seekable file and rewind it for either reader."""
    try:
        position = stream.tell()
        try:
            head = next(documents(stream), None)
            return head is not None and is_otlp(head[1])
        finally:
            stream.seek(position)
    except OtlpError:
        raise
    except (OSError, ValueError):
        raise OtlpError(1, reason="Could not inspect input") from None
