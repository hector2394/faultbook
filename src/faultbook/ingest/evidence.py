import hashlib
import json
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass

from faultbook.ingest.errors import ImportRejected
from faultbook.ingest.records import (
    ABSENT,
    Identity,
    Json,
    Location,
    Outcome,
    Part,
    Record,
    Step,
    canonical,
    fingerprint,
)

type Field = tuple[list[Json], Json]

# Only repeated fields can conflict. Separate counts let SQLite use both covering indexes.
ITEM_CONFLICT = """CASE WHEN
    (SELECT count(*) FROM facts WHERE item_id=i.id)
    > (SELECT count(DISTINCT field) FROM facts WHERE item_id=i.id)
THEN i.conflicting ELSE 0 END"""


@dataclass(frozen=True)
class Fact:
    field: tuple[Json, ...]
    value: Json
    first_batch: int
    batches: tuple[int, ...]

    @property
    def key(self) -> tuple[str, str]:
        return canonical(list(self.field)), canonical(self.value)


def read_facts(db: sqlite3.Connection, item: int) -> Iterator[Fact]:
    sources: dict[int, list[int]] = {}
    for fact, batch in db.execute(
        """SELECT DISTINCT c.fact_id, f.batch_id FROM facts t
           JOIN contributions c ON c.fact_id = t.id
           JOIN fragments f ON f.id = c.fragment_id
           WHERE t.item_id = ? ORDER BY c.fact_id, f.batch_id""",
        (item,),
    ):
        sources.setdefault(fact, []).append(batch)
    for key, value, first, fact in db.execute(
        "SELECT field, value, first_batch, id FROM facts WHERE item_id = ? ORDER BY field, digest",
        (item,),
    ):
        yield Fact(tuple(json.loads(key)), json.loads(value), first, tuple(sources.pop(fact, [])))


def stage(db: sqlite3.Connection, batch: int, item: int, row: Record, digest: str) -> None:
    fragment = db.execute(
        "INSERT INTO fragments(batch_id, item_id, line, pointer) VALUES (?,?,?,?)",
        (batch, item, row.location.line, row.location.pointer),
    ).lastrowid
    if row.external:
        grade = row.external
        created = db.execute(
            """INSERT INTO external_verdicts(batch,item,passed,error,version)
               VALUES (?,?,?,?,?) ON CONFLICT(batch,item) DO NOTHING""",
            (
                batch,
                item,
                grade.passed,
                canonical(grade.error) if grade.error is not None else None,
                canonical(grade.version) if grade.version is not None else None,
            ),
        )
        if not created.rowcount:
            raise ImportRejected("Supply one external verdict per execution in a batch.")
    for path, value in fields(row, digest):
        key = canonical(path)
        encoded = canonical(value)
        token = hashlib.sha256(encoded.encode()).hexdigest()
        inserted = db.execute(
            """INSERT INTO facts(item_id, field, value, digest, first_batch) VALUES (?,?,?,?,?)
               ON CONFLICT(item_id, field, digest) DO NOTHING""",
            (item, key, encoded, token, batch),
        )
        fact = inserted.lastrowid
        if not inserted.rowcount:
            # A repeated value must link to the original fact.
            fact = db.execute(
                "SELECT id FROM facts WHERE item_id = ? AND field = ? AND digest = ?",
                (item, key, token),
            ).fetchone()[0]
        db.execute(
            """INSERT INTO contributions(fragment_id, fact_id) VALUES (?, ?)
               ON CONFLICT(fragment_id, fact_id) DO NOTHING""",
            (fragment, fact),
        )


def fields(row: Record, digest: str) -> Iterator[Field]:
    if row.input_id is not None:
        yield ["input_id"], row.input_id
    if row.input is not ABSENT:
        yield ["input"], row.input
    if row.reference is not ABSENT:
        yield ["reference"], row.reference
    if row.conversation_id is not None:
        yield ["conversation_id"], row.conversation_id
    yield from _properties(["metadata"], row.metadata)
    yield from _content([], row.outcome, row.parts)
    for index, step in enumerate(row.steps):
        key: Json = step.step_id
        if key is None:
            key = [
                "anonymous",
                fingerprint([digest, row.location.line, row.location.pointer, index]),
            ]
        yield from _step(["steps", key], step)


def _step(path: list[Json], step: Step) -> Iterator[Field]:
    yield path, True
    for key, value in (
        ("parent_id", step.parent_id),
        ("name", step.name),
        ("start_ns", step.start_ns),
        ("end_ns", step.end_ns),
        ("status", step.status),
    ):
        if value is not None:
            yield [*path, key], value
    for group, values in (("signals", step.signals), ("attributes", step.attributes)):
        yield from _properties([*path, group], values)
    yield from _content(path, step.outcome, step.parts)


def _properties(path: list[Json], values: dict[str, Json]) -> Iterator[Field]:
    if type(values) is not dict:
        raise ValueError("Expected an object")
    for name, value in values.items():
        if type(name) is not str:
            raise ValueError("Expected a field name")
        yield [*path, name], value


def _content(path: list[Json], outcome: Outcome | None, parts: tuple[Part, ...]) -> Iterator[Field]:
    if outcome is not None:
        if type(outcome) is not Outcome:
            raise ValueError("Expected an outcome")
        payload: dict[str, Json] = {"state": outcome.state, "truncated": outcome.truncated}
        if outcome.value is not ABSENT:
            payload["value"] = outcome.value
        yield [*path, "outcome"], payload
    for part in parts:
        if type(part) is not Part:
            raise ValueError("Expected a content part")
        yield (
            [*path, "parts", part.key],
            {"kind": part.kind, "value": part.value, "truncated": part.truncated},
        )


def validate(row: Record) -> None:
    if type(row) is not Record or type(row.location) is not Location:
        raise ValueError("Expected a located record")
    _check_ids(row.input_id, row.execution_id, row.conversation_id)
    if row.external and (row.input_id is None or row.execution_id is None):
        raise ValueError("An external grade needs input and execution identities")
    for step in row.steps:
        if type(step) is not Step:
            raise ValueError("Expected a step")
        _check_ids(step.step_id, step.parent_id)
    if row.input is ABSENT and not (
        row.steps
        or row.parts
        or row.outcome
        or row.metadata
        or row.input_id is not None
        or row.reference is not ABSENT
        or row.conversation_id is not None
    ):
        raise ValueError("Empty fragment")


def _check_ids(*values: Identity | None) -> None:
    for value in values:
        if value is not None and not (type(value) is int or (type(value) is str and value.strip())):
            raise ValueError("Invalid identity")


def validate_batch(db: sqlite3.Connection, batch: int) -> None:
    # Input and outcome may arrive in different fragments.
    if db.execute(
        """SELECT 1 FROM fragments f WHERE f.batch_id = ? AND NOT EXISTS (
               SELECT 1 FROM facts WHERE item_id = f.item_id
               AND (field = '["outcome"]' OR field LIKE '["steps",%' OR field LIKE '["parts",%')
           ) LIMIT 1""",
        (batch,),
    ).fetchone():
        raise ValueError("Missing execution evidence")
