import json
import logging
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from typing import Any, cast

import duckdb

from dataset.warehouse import TABLES, InvalidQueryError, Warehouse, check_result_size

logger = logging.getLogger(__name__)

MAX_ROWS = 50
MAX_SQL_RESULT_BYTES = 8192
MAX_INDICATORS = 10
FIRST_YEAR = 1750
LAST_YEAR = 2100


class AnalystTools:
    def __init__(self, warehouse: Warehouse) -> None:
        self._warehouse = warehouse

    def as_list(self) -> list[Callable[..., dict[str, Any]]]:
        return [
            self.search_indicators,
            self.describe_table,
            self.run_sql,
            self.get_country_series,
        ]

    def search_indicators(self, query: str) -> dict[str, Any]:
        """Finds indicator columns of the `emissions` table by keyword.

        Use it when you don't know the exact column name for a measure. Every word of the
        query must appear in the indicator's name, title or description.

        Args:
            query: Words to look for, such as "coal per capita" or "methane".

        Returns:
            {"indicators": [{"name", "title", "unit"}], "count": n}, best matches first, at
            most 10. An empty list means no indicator matched; try fewer or other words.
        """
        words = query.split()
        if not words:
            return {"error": "The query is empty. Give one or more words to look for."}
        found = self._warehouse.search_indicators(words, MAX_INDICATORS)
        indicators = [{"name": i.name, "title": i.title, "unit": i.unit} for i in found]
        return {"indicators": indicators, "count": len(indicators)}

    def describe_table(self, table: str) -> dict[str, Any]:
        """Lists the columns and types of a table, and its row count.

        There are two tables. `emissions` has one row per country or region per year
        (columns `country`, `year`, `iso_code` and one column per indicator). `indicators`
        describes each indicator column (`name`, `title`, `description`, `unit`, `source`).

        Args:
            table: "emissions" or "indicators".

        Returns:
            {"table", "row_count", "columns": [{"name", "type"}]}, or {"error"} for an
            unknown table.
        """
        if table not in TABLES:
            return {"error": f"Unknown table. Choose from {', '.join(TABLES)}."}
        columns = self._warehouse.table_columns(table)
        return {
            "table": table,
            "row_count": self._warehouse.row_count(table),
            "columns": [{"name": name, "type": data_type} for name, data_type in columns],
        }

    def run_sql(self, query: str) -> dict[str, Any]:
        """Runs one read-only DuckDB SELECT query on the `emissions` and `indicators` tables.

        Use it for rankings, comparisons across countries, aggregates and anything
        get_country_series can't answer. Country and region names are full English names
        such as "United States" or "European Union (27)". Rows without data hold NULL.

        Args:
            query: A single SELECT statement in DuckDB SQL.

        Returns:
            {"columns", "rows", "row_count", "truncated"}, with at most 50 rows. `row_count`
            0 means the query matched nothing. {"error"} if the SQL is invalid, is not a
            single SELECT or the result exceeds 8 KiB. Select fewer columns or shorter values.
        """
        try:
            result = self._warehouse.select(query, MAX_ROWS)
            response = {
                "columns": result.columns,
                "rows": [[_json_value(value) for value in row] for row in result.rows],
                "row_count": len(result.rows),
                "truncated": result.truncated,
            }
            check_result_size(response)
        except (InvalidQueryError, duckdb.Error) as error:
            logger.warning("run_sql failed with %s", type(error).__name__)
            return {"error": "SQL error. Check the column names and use one read-only SELECT."}
        if len(json.dumps(response, ensure_ascii=False).encode("utf-8")) > MAX_SQL_RESULT_BYTES:
            return {"error": "SQL result too large. Request a smaller set of columns or values."}
        return response

    def get_country_series(
        self,
        country: str,
        indicator: str,
        start_year: int | None = None,
        end_year: int | None = None,
    ) -> dict[str, Any]:
        """Returns one indicator for one country or region over time.

        Use it for a single country's value in a year or its trend over a period. For
        rankings or several countries at once, use run_sql.

        Args:
            country: Full English name as stored in the data, such as "Germany" or "World".
            indicator: An indicator column name, such as "co2" or "co2_per_capita".
            start_year: First year to include. Omit for the earliest available.
            end_year: Last year to include. Omit for the latest available.

        Returns:
            {"country", "indicator", "unit", "points": [{"year", "value"}], "count"}. An
            empty list means the data has no values for that country, indicator and period.
            {"error"} for an unknown indicator or a start year after the end year.
        """
        first = FIRST_YEAR if start_year is None else start_year
        last = LAST_YEAR if end_year is None else end_year
        if first > last:
            return {"error": "start_year must be at or before end_year."}
        try:
            indicator_info, series = self._warehouse.country_series(country, indicator, first, last)
        except InvalidQueryError as error:
            logger.warning("get_country_series failed with %s", type(error).__name__)
            return {"error": "Unknown indicator. Use search_indicators to find valid names."}
        return {
            "country": country,
            "indicator": indicator,
            "unit": indicator_info.unit,
            "points": [{"year": year, "value": value} for year, value in series],
            "count": len(series),
        }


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
