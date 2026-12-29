"""Count executions and exact repeats within one JSONL upload."""

import sqlite3
from dataclasses import dataclass

from ..records import Json, Record, fingerprint

_MAX_EXAMPLES = 20


@dataclass(frozen=True)
class DuplicateRow:
    first_line: int
    repeated_line: int


@dataclass(frozen=True)
class RowSummary:
    executions: int
    duplicate_rows: int
    anonymous_rows: int
    examples: tuple[DuplicateRow, ...]


class RowIndex:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db
        self._anonymous = 0
        self._duplicates = 0
        self._examples: list[DuplicateRow] = []
        db.execute(
            """CREATE TABLE seen(execution BLOB, row BLOB, line INTEGER,
               PRIMARY KEY(execution, row)) WITHOUT ROWID"""
        )

    def add(self, row: dict[str, Json], record: Record) -> None:
        if record.execution_id is None:
            self._anonymous += 1
            return
        execution = bytes.fromhex(fingerprint(record.execution_id))
        key = (execution, bytes.fromhex(fingerprint(row)))
        added = self._db.execute(
            "INSERT INTO seen VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            (*key, record.location.line),
        )
        if added.rowcount:
            return
        self._duplicates += 1
        if len(self._examples) < _MAX_EXAMPLES:
            first = self._db.execute(
                "SELECT line FROM seen WHERE execution=? AND row=?", key
            ).fetchone()[0]
            self._examples.append(DuplicateRow(first, record.location.line))

    def summary(self) -> RowSummary:
        known = self._db.execute(
            "SELECT count(*) FROM (SELECT DISTINCT execution FROM seen)"
        ).fetchone()[0]
        return RowSummary(
            known + self._anonymous, self._duplicates, self._anonymous, tuple(self._examples)
        )
