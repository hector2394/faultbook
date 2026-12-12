import os
import stat
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from _workspace import WorkspaceError, check_access_list
from workspace import ensure_directory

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


def open_read_only(db_path: Path) -> duckdb.DuckDBPyConnection:
    db_path = ensure_directory(db_path.parent) / db_path.name
    info = db_path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_uid != os.getuid()
        or info.st_mode & 0o022
    ):
        raise WorkspaceError("Expected an owned database file with no links or other writers")
    check_access_list(db_path)
    with ExitStack() as stack:
        connection = duckdb.connect(
            str(db_path), read_only=True, config={"enable_external_access": False}
        )
        stack.callback(connection.close)
        relations = connection.execute(
            "SELECT table_schema, table_name, table_type FROM information_schema.tables"
        ).fetchall()
        if set(relations) != {("main", name, "BASE TABLE") for name in TABLES}:
            raise WorkspaceError("Expected a database containing only emissions and indicators")
        stack.pop_all()
        return connection


class Warehouse:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def select(self, sql: str, max_rows: int) -> QueryResult:
        cursor = self._connection.cursor()
        statements = cursor.extract_statements(sql)
        if len(statements) != 1:
            raise InvalidQueryError(f"Expected one statement, got {len(statements)}.")
        if statements[0].type != duckdb.StatementType.SELECT:
            raise InvalidQueryError("Only SELECT queries are allowed.")
        cursor.execute(sql)
        columns = [column[0] for column in cursor.description or []]
        rows = cursor.fetchmany(max_rows + 1)
        return QueryResult(
            columns=columns,
            rows=[list(row) for row in rows[:max_rows]],
            truncated=len(rows) > max_rows,
        )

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
        if info is None:
            raise InvalidQueryError(f"Unknown indicator '{indicator}'.")
        cursor = self._connection.cursor()
        cursor.execute(
            f'SELECT year, "{indicator}" FROM emissions'
            f' WHERE country = ? AND year BETWEEN ? AND ? AND "{indicator}" IS NOT NULL'
            " ORDER BY year",
            [country, start_year, end_year],
        )
        return info, [(int(year), float(value)) for year, value in cursor.fetchall()]
