"""Possible input content can restrict access without establishing identity."""

import json
import sqlite3
from collections.abc import Iterator

from faultbook.ingest.messages import has_tool_reply, plain_request
from faultbook.ingest.policy import share_policy
from faultbook.ingest.records import Json, fingerprint

_INPUTS = """
    SELECT item_id,field,value
    FROM facts WHERE (field='["input"]' OR field GLOB '*"parts","gen_ai.input.messages"]')
"""


def _starts_history(message: dict[str, Json]) -> bool:
    if message.get("role") in ("assistant", "model", "tool", "function"):
        return True
    return has_tool_reply(message)


def _request_keys(value: Json) -> Iterator[str]:
    yield fingerprint(value)
    if isinstance(value, list):
        normalized = [plain_request(message) for message in value]
        if normalized != value:
            yield fingerprint(normalized)
    elif isinstance(value, dict):
        normalized = [plain_request(value)]
    else:
        return
    match normalized:
        case [{"role": "user", "content": str(text)} as message] if len(message) == 2:
            yield fingerprint(text)
        case _:
            return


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


def refresh_text_links(db: sqlite3.Connection) -> None:
    # Older importers can add batches without indexing equivalent message formats.
    db.execute("""CREATE TABLE IF NOT EXISTS linked_request_batches (
        batch INTEGER PRIMARY KEY REFERENCES batches
    ) STRICT""")
    pending = db.execute("SELECT id FROM batches EXCEPT SELECT batch FROM linked_request_batches")
    for (batch,) in pending:
        link_inputs(db, batch=batch)


def link_inputs(db: sqlite3.Connection, *, batch: int, prior: int = 0) -> None:
    for item, field, content in db.execute(_INPUTS + " AND first_batch=?", (batch,)):
        for digest in _digests(field, content):
            _link(db, item, digest, prior)
    db.execute("INSERT INTO linked_request_batches VALUES (?)", (batch,))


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
