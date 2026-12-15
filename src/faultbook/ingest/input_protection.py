"""Possible input content can restrict access without establishing identity."""

import json
import sqlite3
from collections.abc import Iterator

from faultbook.ingest.messages import system_text
from faultbook.ingest.policy import share_policy
from faultbook.ingest.records import Json, fingerprint

_INPUTS = """
    SELECT item_id,field,value
    FROM facts WHERE (field='["input"]' OR field GLOB '*"parts","gen_ai.input.messages"]')
"""


def _starts_history(message: dict[str, Json]) -> bool:
    if message.get("role") in ("assistant", "model", "tool", "function"):
        return True
    parts = message.get("parts")
    return isinstance(parts, list) and any(
        isinstance(part, dict) and part.get("type") == "tool_call_response" for part in parts
    )


def _request_keys(value: Json) -> Iterator[str]:
    yield fingerprint(value)
    if isinstance(value, list):
        normalized = [system_text(message) for message in value]
        if normalized != value:
            yield fingerprint(normalized)


def _digests(field: str, content: str) -> Iterator[str]:
    if field == '["input"]':
        messages: Json = json.loads(content)
    else:
        part = json.loads(content)
        if part["kind"] != "messages":
            return
        messages = part["value"]
    yield from input_digests(messages)


def input_digests(messages: Json) -> Iterator[str]:
    yield from _request_keys(messages)
    if not isinstance(messages, list):
        return
    # A later call can repeat the entire initial request before the first tool exchange.
    has_user = False
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            return
        if _starts_history(message):
            if has_user:
                yield from _request_keys(messages[:index])
            return
        if message.get("role") == "user":
            has_user = True


def link_inputs(db: sqlite3.Connection, *, batch: int | None = None, prior: int = 0) -> None:
    rows = (
        db.execute(_INPUTS)
        if batch is None
        else db.execute(_INPUTS + " AND first_batch=?", (batch,))
    )
    for item, field, content in rows:
        for digest in _digests(field, content):
            _link(db, item, digest, prior)


def _link(db: sqlite3.Connection, item: int, digest: str, prior: int) -> None:
    db.execute(
        "INSERT INTO input_reservations VALUES (?,?) ON CONFLICT(digest) DO NOTHING",
        (digest, item),
    )
    groups = {
        group
        for (group,) in db.execute(
            """SELECT group_id FROM items
               WHERE id=? OR id=(SELECT item_id FROM input_reservations WHERE digest=?)""",
            (item, digest),
        )
    }
    if any(group <= prior for group in groups):
        raise ValueError("Existing input requires owner review")
    if len(groups) > 1:
        share_policy(db, groups)
