"""Execute one read-only query and serialize its values inside the disposable process."""

import sys
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import duckdb

from dataset.isolation import QueryRequest, QueryResult
from dataset.warehouse import InvalidQueryError, check_result_size, open_read_only


def select_rows(cursor: duckdb.DuckDBPyConnection, sql: str, max_rows: int) -> QueryResult:
    statements = cursor.extract_statements(sql)
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise InvalidQueryError("Expected a single SELECT query")
    cursor.execute(sql)
    columns = [column[0] for column in cursor.description or []]
    remaining = check_result_size(columns)
    rows: list[list[Any]] = []
    while (row := cursor.fetchone()) is not None:
        if len(rows) == max_rows:
            return QueryResult(columns=columns, rows=rows, truncated=True)
        remaining = check_result_size(row, remaining)
        rows.append([_json_value(value) for value in row])
    return QueryResult(columns=columns, rows=rows, truncated=False)


def _json_value(value: Any) -> Any:
    # DuckDB returns Decimal, dates and the like, which ADK cannot serialize into a tool result.
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list | tuple):
        return [_json_value(item) for item in cast("Sequence[object]", value)]
    if isinstance(value, dict):
        items = cast("Mapping[object, object]", value).items()
        return {str(key): _json_value(item) for key, item in items}
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def main() -> None:
    request = QueryRequest.model_validate_json(sys.stdin.buffer.read())
    with open_read_only(Path(request.database)) as db:
        result = select_rows(db, request.sql, request.max_rows)
    check_result_size(result.model_dump())
    sys.stdout.write(result.model_dump_json())


if __name__ == "__main__":
    main()
