import hashlib
import json
import sqlite3
from collections.abc import Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal

from faultbook.api.trace import resolved_trace
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.evidence import ITEM_CONFLICT
from faultbook.ingest.otlp import summary
from faultbook.ingest.otlp.adapter import summarize_stored
from faultbook.ingest.project import check_detail, read_development_item, read_test_item

_MAX_VERIFIED = 32_768
HAS_STEPS = """EXISTS (
    SELECT 1 FROM facts f WHERE f.item_id=i.id AND f.field LIKE '["steps",%'
)"""


@dataclass(frozen=True)
class _Observations:
    source: str
    rows: list[tuple[str, str]]

    def digest(self) -> bytes:
        # A revision alone cannot detect a damaged observation or a change to the reader limits.
        limits = (summary.MAX_TRACE_BYTES, summary.MAX_TRACE_FRAGMENTS)
        digest = hashlib.sha256(repr(limits).encode())
        digest.update(hashlib.sha256(self.source.encode()).digest())
        for path, value in self.rows:
            digest.update(hashlib.sha256(path.encode()).digest())
            digest.update(hashlib.sha256(value.encode()).digest())
        return digest.digest()

    def consistent(self) -> bool:
        raw = ((tuple(json.loads(path)), json.loads(value)) for path, value in self.rows)
        try:
            trace = summarize_stored(raw, source=self.source)
        except (ValueError, RecursionError, OverflowError):
            return False
        return not any(span.conflicts for span in trace.spans)


def _read(
    db: sqlite3.Connection, key: int, split: Literal["development", "test"]
) -> bool | _Observations:
    try:
        if db.execute("SELECT 1 FROM resolutions WHERE item_id=?", (key,)).fetchone():
            item = (
                read_test_item(db, key)
                if split == "test"
                else read_development_item(db, key, bounded=True)
            )
            return item is not None and resolved_trace(item)[2] is False
        if not check_detail(db, key, split):
            return False
    except DetailUnavailable:
        # Keep oversized inputs in the sample. The runner counts them as missing evidence.
        return True
    # Only the original span and log attributes can introduce a derived conflict.
    rows = db.execute(
        """SELECT field,value FROM facts WHERE item_id=? AND field LIKE '["steps",%,"attributes",%'
           ORDER BY field,digest""",
        (key,),
    ).fetchall()
    if not rows:
        return True
    (source,) = db.execute("SELECT source FROM items WHERE id=?", (key,)).fetchone()
    return _Observations(source, rows)


def eligible_items(db: sqlite3.Connection, verified: set[bytes] | None) -> set[int]:
    rows = db.execute(f"""
        SELECT i.id, {HAS_STEPS} FROM reviewed_items i WHERE i.split='development' AND NOT i.retired
        AND NOT i.needs_confirmation AND NOT {ITEM_CONFLICT}
    """)
    return consistent_items(db, rows, "development", verified)


def consistent_items(
    db: sqlite3.Connection,
    rows: Iterable[tuple[int, int]],
    split: Literal["development", "test"],
    verified: set[bytes] | None,
) -> set[int]:
    eligible: set[int] = set()
    pending: tuple[int, bytes | None, Future[bool]] | None = None

    def finish() -> None:
        if pending is None:
            return
        item, token, check = pending
        if check.result():
            eligible.add(item)
            if verified is not None and token is not None and len(verified) < _MAX_VERIFIED:
                verified.add(token)

    # Decode one trace while reading the next. Only this thread touches SQLite.
    with ThreadPoolExecutor(max_workers=1) as decoder:
        for key, has_spans in rows:
            result = _read(db, key, split) if has_spans else True
            if isinstance(result, bool):
                if result:
                    eligible.add(key)
                continue
            token = result.digest() if verified is not None else None
            if verified is not None and token in verified:
                eligible.add(key)
                continue
            finish()
            pending = key, token, decoder.submit(result.consistent)
        finish()
    return eligible
