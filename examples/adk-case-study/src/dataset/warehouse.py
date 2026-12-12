import json
import os
import stat
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Timer
from time import monotonic
from typing import Any

import duckdb

from _workspace import OTHER_WRITERS, WorkspaceError, check_access_list
from workspace import ensure_directory

QUERY_SECONDS = 5.0
RESULT_BYTES = 256 * 1024
QUERY_MEMORY = "256MB"
TABLES = ("emissions", "indicators")


class InvalidQueryError(Exception):
    pass


@dataclass(frozen=True)
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool


@dataclass(frozen=True)
class Indicator:
    name: str
    title: str
    unit: str | None


def _checked_database(db_path: Path) -> Path:
    db_path = ensure_directory(db_path.parent) / db_path.name
    info = db_path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_uid != os.getuid()
        or info.st_mode & OTHER_WRITERS
    ):
        raise WorkspaceError("Expected an owned database file with no links or other writers")
    check_access_list(db_path)
    return db_path


def _check_tables(connection: duckdb.DuckDBPyConnection) -> None:
    relations = connection.execute(
        "SELECT table_schema, table_name, table_type FROM information_schema.tables"
    ).fetchall()
    if set(relations) != {("main", name, "BASE TABLE") for name in TABLES}:
        raise WorkspaceError("Expected a database containing only emissions and indicators")


def open_read_only(db_path: Path) -> duckdb.DuckDBPyConnection:
    db_path = _checked_database(db_path)
    with ExitStack() as stack:
        connection = duckdb.connect(
            str(db_path),
            read_only=True,
            config={"enable_external_access": False, "memory_limit": QUERY_MEMORY, "threads": 2},
        )
        stack.callback(connection.close)
        _check_tables(connection)
        stack.pop_all()
        return connection


def check_result_size(value: object, remaining: int | None = None) -> int:
    budget = RESULT_BYTES if remaining is None else remaining
    try:
        # ASCII escaping makes each character one byte.
        for chunk in json.JSONEncoder(default=str).iterencode(value):
            budget -= len(chunk)
            if budget < 0:
                raise InvalidQueryError("Result too large")
    except (ValueError, TypeError, RecursionError):
        raise InvalidQueryError("Unsupported result") from None
    return budget


def _select(cursor: duckdb.DuckDBPyConnection, sql: str, max_rows: int) -> QueryResult:
    statements = cursor.extract_statements(sql)
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise InvalidQueryError("Expected a single SELECT query")
    cursor.execute(sql)
    columns = [column[0] for column in cursor.description or []]
    remaining = check_result_size(columns)
    rows: list[list[Any]] = []
    while (row := cursor.fetchone()) is not None:
        if len(rows) == max_rows:
            return QueryResult(columns, rows, True)
        remaining = check_result_size(row, remaining)
        rows.append(list(row))
    return QueryResult(columns, rows, False)


class Warehouse:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def select(self, sql: str, max_rows: int) -> QueryResult:
        with self._connection.cursor() as cursor:
            deadline = monotonic() + QUERY_SECONDS
            timer = Timer(QUERY_SECONDS, cursor.interrupt)
            timer.start()
            try:
                result = _select(cursor, sql, max_rows)
                if monotonic() >= deadline:
                    raise InvalidQueryError("Query timed out")
                return result
            finally:
                timer.cancel()
                timer.join()

    def table_columns(self, table: str) -> list[tuple[str, str]]:
        cursor = self._connection.cursor()
        cursor.execute(
            "SELECT column_name, data_type FROM information_schema.columns"
            " WHERE table_name = ? ORDER BY ordinal_position",
            [table],
        )
        return [(name, data_type) for name, data_type in cursor.fetchall()]

    def row_count(self, table: str) -> int:
        if table not in TABLES:
            raise InvalidQueryError(f"Unknown table '{table}'.")
        row = self._connection.cursor().execute(f"SELECT count(*) FROM {table}").fetchone()
        return int(row[0]) if row else 0

    def search_indicators(self, words: list[str], limit: int) -> list[Indicator]:
        searchable = "concat_ws(' ', name, title, description)"
        conditions = " AND ".join(f"{searchable} ILIKE ?" for _ in words) or "TRUE"
        cursor = self._connection.cursor()
        cursor.execute(
            f"SELECT name, title, unit FROM indicators WHERE {conditions}"
            " ORDER BY length(name) LIMIT ?",
            [f"%{word}%" for word in words] + [limit],
        )
        return [Indicator(name, title, unit) for name, title, unit in cursor.fetchall()]

    def find_indicator(self, name: str) -> Indicator | None:
        cursor = self._connection.cursor()
        cursor.execute("SELECT name, title, unit FROM indicators WHERE name = ?", [name])
        row = cursor.fetchone()
        return Indicator(*row) if row else None

    def country_series(
        self, country: str, indicator: str, start_year: int, end_year: int
    ) -> tuple[Indicator, list[tuple[int, float]]]:
        info = self.find_indicator(indicator)
        if info is None or indicator not in dict(self.table_columns("emissions")):
            raise InvalidQueryError(f"Unknown indicator '{indicator}'.")
        column = indicator.replace('"', '""')
        cursor = self._connection.cursor()
        cursor.execute(
            f'SELECT year, "{column}" FROM emissions'
            f' WHERE country = ? AND year BETWEEN ? AND ? AND "{column}" IS NOT NULL'
            " ORDER BY year",
            [country, start_year, end_year],
        )
        return info, [(int(year), float(value)) for year, value in cursor.fetchall()]
